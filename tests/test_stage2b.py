import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from contract_flow.api import create_app
from contract_flow.mock_oa import MockOAAdapter


def request_body(**overrides):
    result = {
        "initiator": "authorized", "contract_number": "H123B0001", "site_code": "H123",
        "subcontractor": "vendor", "work_category": "B", "current_amount": "80000",
        "allocations": [{"party": "\u696d\u4e3b", "amount": "50000"}, {"party": "\u5206\u5224\u5546", "amount": "30000"}],
        "particulars_input": {},
    }
    result.update(overrides)
    return result


class Stage2BTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "stage2b.sqlite"
        self.app = create_app(self.db, {"authorized"}, enable_mock_decisions=True)
        self.client = TestClient(self.app)

    def tearDown(self):
        for connection in self.app.state.database_connections:
            connection.close()
        self.temp.cleanup()

    def test_api_create_confirm_approve_and_get_case(self):
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        case_id = created["case_id"]
        self.assertEqual(created["interrupt"]["type"], "confirm_allocations")
        confirmed = self.client.post(f"/api/contract-cases/{case_id}/resume", json={"action": "confirm", "initiator": "authorized"}).json()
        self.assertEqual(confirmed["interrupt"]["type"], "review_draft")
        approved = self.client.post(f"/api/contract-cases/{case_id}/resume", json={"action": "approve", "initiator": "authorized"}).json()
        self.assertEqual(approved["oa_status"], "pending")
        self.assertIsNotNone(approved["oa_case_id"])
        fetched = self.client.get(f"/api/contract-cases/{case_id}?initiator=authorized").json()
        self.assertEqual(fetched["oa_case_id"], approved["oa_case_id"])
        row = self.app.state.oa.get_case(approved["oa_case_id"])
        self.assertEqual(row["current_total"], "80000")
        self.assertIn("HK$80,000.00", row["draft_markdown"])

    def test_mock_oa_idempotency_and_decision_history(self):
        adapter = MockOAAdapter(self.db)
        payload = {
            "contract_number": "H123B0001", "initiator": "authorized", "current_total": "80000",
            "current_internal": "30000", "current_external": "50000", "cumulative_total": "80000",
            "cumulative_internal": "30000", "cumulative_external": "50000", "draft_markdown": "draft", "missing_items": [],
        }
        first = adapter.create_case(payload, "case-x:v1")
        second = adapter.create_case(payload, "case-x:v1")
        self.assertEqual(first, second)
        self.assertEqual(adapter.count_cases(), 1)
        adapter.simulate_decision(first, "approved")
        self.assertEqual(adapter.list_history("H123B0001")[0]["amount"], "80000")

    def test_unauthorized_initiator_gets_403_and_history_is_server_owned(self):
        rejected = self.client.post("/api/contract-cases", json=request_body(initiator="not-authorized"))
        self.assertEqual(rejected.status_code, 403)
        forged_history = self.client.post("/api/contract-cases", json=request_body(history=[{"contract_number": "H123B0001", "amount": "900000", "status": "approved"}]))
        self.assertEqual(forged_history.status_code, 422)
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        self.assertEqual(created["interrupt"]["amount_summary"]["cumulative_total"], "80000")

    def test_decision_returned_and_cancelled_are_excluded_from_history(self):
        adapter = self.app.state.oa
        for index, decision in enumerate(("returned", "cancelled")):
            payload = {
                "contract_number": "H123B0001", "initiator": "authorized", "current_total": "100",
                "current_internal": "40", "current_external": "60", "cumulative_total": "100",
                "cumulative_internal": "40", "cumulative_external": "60", "draft_markdown": "draft", "missing_items": [],
            }
            oa_id = adapter.create_case(payload, f"excluded-{index}")
            adapter.simulate_decision(oa_id, decision)
        self.assertEqual(adapter.list_history("H123B0001"), [])

    def test_cancel_does_not_create_oa_and_service_restart_can_resume(self):
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        case_id = created["case_id"]
        new_app = create_app(self.db, {"authorized"}, enable_mock_decisions=True)
        self.app.state.database_connections.extend(new_app.state.database_connections)
        client = TestClient(new_app)
        resumed = client.post(f"/api/contract-cases/{case_id}/resume", json={"action": "cancel", "initiator": "authorized"}).json()
        self.assertEqual(resumed["case_status"], "cancelled")
        self.assertIsNone(resumed["oa_case_id"])
        self.assertEqual(new_app.state.oa.count_cases(), 0)

    def test_approved_history_applies_to_next_case_including_deduction(self):
        first = self.client.post("/api/contract-cases", json=request_body()).json()
        cid = first["case_id"]
        self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "confirm", "initiator": "authorized"})
        oa_pending = self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "approve", "initiator": "authorized"}).json()
        self.client.post(f"/api/mock-oa/{oa_pending['oa_case_id']}/decision", json={"decision": "approved"})
        second = self.client.post("/api/contract-cases", json=request_body(
            current_amount="-30000",
            allocations=[{"party": "\u696d\u4e3b", "amount": "-20000"}, {"party": "\u5206\u5224\u5546", "amount": "-10000"}],
        )).json()
        summary = second["interrupt"]["amount_summary"]
        self.assertEqual(summary["cumulative_total"], "50000")
        self.assertEqual(summary["cumulative_external"], "30000")
        self.assertEqual(summary["cumulative_internal"], "20000")
        self.assertFalse(summary["exceeds_threshold"])

    def test_extra_fields_forbidden_and_server_generates_case_id(self):
        self.assertEqual(self.client.post("/api/contract-cases", json=request_body(case_id="fake")).status_code, 422)
        self.assertEqual(self.client.post("/api/contract-cases", json=request_body(history=[])).status_code, 422)
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        self.assertNotEqual(created["case_id"], "case-1")

    def test_resume_and_get_authorization_and_terminal_conflicts(self):
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        cid = created["case_id"]
        self.assertEqual(self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "cancel", "initiator": "intruder"}).status_code, 403)
        self.assertEqual(self.client.get(f"/api/contract-cases/{cid}?initiator=intruder").status_code, 403)
        self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "cancel", "initiator": "authorized"})
        self.assertEqual(self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "confirm", "initiator": "authorized"}).status_code, 409)

    def test_decision_endpoint_is_opt_in_and_decided_case_conflicts(self):
        disabled_app = create_app(Path(self.temp.name) / "disabled.sqlite", {"authorized"}, enable_mock_decisions=False)
        self.app.state.database_connections.extend(disabled_app.state.database_connections)
        self.assertFalse(any(route.path == "/api/mock-oa/{oa_case_id}/decision" for route in disabled_app.routes))
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        cid = created["case_id"]
        self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "confirm", "initiator": "authorized"})
        pending = self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "approve", "initiator": "authorized"}).json()
        decision_url = f"/api/mock-oa/{pending['oa_case_id']}/decision"
        self.assertEqual(self.client.post(decision_url, json={"decision": "approved"}).status_code, 200)
        self.assertEqual(self.client.post(decision_url, json={"decision": "returned"}).status_code, 409)

    def test_approve_refreshes_new_history_then_requires_reapproval(self):
        created = self.client.post("/api/contract-cases", json=request_body()).json()
        cid = created["case_id"]
        self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "confirm", "initiator": "authorized"})
        intervening = {
            "contract_number": "H123B0001", "initiator": "authorized", "current_total": "10000",
            "current_internal": "4000", "current_external": "6000", "cumulative_total": "10000",
            "cumulative_internal": "4000", "cumulative_external": "6000", "draft_markdown": "prior", "missing_items": [],
        }
        oa_id = self.app.state.oa.create_case(intervening, "intervening:v1")
        self.app.state.oa.simulate_decision(oa_id, "approved")
        stale_approve = self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "approve", "initiator": "authorized"}).json()
        self.assertEqual(stale_approve["interrupt"]["type"], "review_draft")
        self.assertEqual(stale_approve["amount_summary"]["cumulative_total"], "90000")
        self.assertIn("HK$90,000.00", stale_approve["draft_markdown"])
        self.assertEqual(stale_approve["case_status"], "running")
        final = self.client.post(f"/api/contract-cases/{cid}/resume", json={"action": "approve", "initiator": "authorized"}).json()
        self.assertEqual(final["oa_status"], "pending")
        self.assertEqual(self.app.state.oa.count_cases(), 2)


if __name__ == "__main__":
    unittest.main()

