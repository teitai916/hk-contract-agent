import unittest
from decimal import Decimal
from decimal import Decimal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from contract_flow import build_contract_graph


def initial_state(**overrides):
    state = {
        "case_id": "case-1", "initiator": "business-user", "contract_number": "H123B0001",
        "site_code": "H123", "subcontractor": "vendor", "work_category": "B",
        "current_amount": "80000", "allocations": [
            {"party": "業主", "amount": "50000"}, {"party": "分判商", "amount": "30000"}
        ], "particulars_input": {}, "amount_summary": None, "draft_markdown": None,
        "missing_items": [], "errors": [], "oa_case_id": None, "oa_status": None,
        "case_status": "running", "draft_version": 0,
        "history": [], "audit": [], "warnings": [],
    }
    state.update(overrides)
    return state


class ContractFlowTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_contract_graph(InMemorySaver())
        self.config = {"configurable": {"thread_id": "case-1"}}

    def test_complete_2a_human_review_flow(self):
        result = self.graph.invoke(initial_state(), self.config)
        self.assertIn("confirm_allocations", result["__interrupt__"][0].value["type"])
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "review_draft")
        result = self.graph.invoke(Command(resume={"action": "approve"}), self.config)
        self.assertEqual(result["case_status"], "completed")
        self.assertEqual(result["amount_summary"]["current_total"], "80000")
        self.assertIn("Item 17", result["draft_markdown"])
        self.assertEqual(result["draft_version"], 1)

    def test_invalid_contract_fails_without_interrupt(self):
        result = self.graph.invoke(initial_state(contract_number="invalid"), self.config)
        self.assertTrue(result["errors"])
        self.assertEqual(result["case_status"], "failed")
        self.assertNotIn("__interrupt__", result)

    def test_cancel_at_review_ends_without_oa(self):
        self.graph.invoke(initial_state(), self.config)
        self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        result = self.graph.invoke(Command(resume={"action": "cancel"}), self.config)
        self.assertEqual(result["case_status"], "cancelled")
        self.assertIsNone(result["oa_case_id"])

    def test_confirm_interrupt_has_history_summary_and_manager_approval_flag(self):
        result = self.graph.invoke(initial_state(
            current_amount="86500",
            allocations=[{"party": "設計部", "amount": "56500"}, {"party": "業主", "amount": "30000"}],
        ), self.config)
        interrupt = result["__interrupt__"][0].value
        summary = interrupt["amount_summary"]
        self.assertEqual(summary["current_total"], "86500")
        self.assertEqual(summary["current_internal"], "56500")
        self.assertEqual(summary["current_external"], "30000")
        self.assertEqual(summary["history_approved_total"], "0")
        self.assertEqual(summary["cumulative_total"], "86500")
        self.assertEqual(summary["cumulative_internal"], "56500")
        self.assertEqual(summary["cumulative_external"], "30000")
        self.assertTrue(summary["site_manager_approval_required"])
        self.assertEqual([row["responsibility_type"] for row in interrupt["allocations"]], ["internal", "external"])

    def test_manager_approval_flag_boundary_and_external_only(self):
        history = [{
            "contract_number": "H123B0001", "amount": "20000", "internal_amount": "10000",
            "external_amount": "10000", "status": "approved",
        }]
        exact = self.graph.invoke(initial_state(
            current_amount="30000", history=history,
            allocations=[{"party": "設計部", "amount": "10000"}, {"party": "業主", "amount": "20000"}],
        ), self.config)["__interrupt__"][0].value["amount_summary"]
        self.assertEqual(exact["cumulative_total"], "50000")
        self.assertEqual(exact["history_approved_total"], "20000")
        self.assertEqual(exact["history_approved_internal"], "10000")
        self.assertEqual(exact["history_approved_external"], "10000")
        self.assertFalse(exact["site_manager_approval_required"])

        external = self.graph.invoke(initial_state(
            current_amount="60000", allocations=[{"party": "業主", "amount": "60000"}],
        ), {"configurable": {"thread_id": "external-only"}})["__interrupt__"][0].value["amount_summary"]
        self.assertGreater(Decimal(external["cumulative_total"]), Decimal("50000"))
        self.assertFalse(external["site_manager_approval_required"])

    def test_bad_allocation_then_corrected(self):
        self.graph.invoke(initial_state(allocations=[{"party": "業主", "amount": "1"}]), self.config)
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "allocation_mismatch")
        result = self.graph.invoke(Command(resume={"action": "edit", "allocations": [{"party": "業主", "amount": "80000"}]}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "confirm_allocations")
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "review_draft")

    def test_review_edit_reconfirms_and_renders_version_two(self):
        self.graph.invoke(initial_state(), self.config)
        self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        result = self.graph.invoke(Command(resume={"action": "edit", "current_amount": "90000", "allocations": [
            {"party": "業主", "amount": "50000"}, {"party": "分判商", "amount": "40000"}
        ]}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "confirm_allocations")
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "review_draft")
        self.assertEqual(result["draft_version"], 2)
        self.assertIn("HK$90,000.00", result["draft_markdown"])
        self.assertEqual(sum(event["event"] == "draft_rendered" for event in result["audit"]), 2)

    def test_confirm_edit_repreviews_and_requires_confirmation_again(self):
        result = self.graph.invoke(initial_state(), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "confirm_allocations")
        result = self.graph.invoke(Command(resume={"action": "edit", "current_amount": "90000", "allocations": [
            {"party": "業主", "amount": "60000"}, {"party": "分判商", "amount": "30000"}
        ]}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "confirm_allocations")
        self.assertEqual(result["__interrupt__"][0].value["amount_summary"]["current_total"], "90000")
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "review_draft")

    def test_negative_variation_threshold_and_item18_warning(self):
        state = initial_state(
            current_amount="-30000",
            allocations=[{"party": "業主", "amount": "-10000"}, {"party": "分判商", "amount": "-20000"}],
            history=[{"contract_number": "H123B0001", "amount": "80000", "internal_amount": "30000", "external_amount": "50000", "status": "approved"}],
            particulars_input={"18": "123"},
        )
        self.graph.invoke(state, self.config)
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "review_draft")
        self.assertEqual(result["amount_summary"]["cumulative_total"], "50000")
        self.assertFalse(result["amount_summary"]["exceeds_threshold"])
        self.assertTrue(any(warning.startswith("Item 18 amount does not match") for warning in result["warnings"]))
        self.assertIn("- Item 17 計價合約類型", result["draft_markdown"])
        self.assertNotIn("| 25 | 正常每天工作時間 | 週一至週六 08:00–17:00 | 缺失 |", result["draft_markdown"])

    def test_user_override_default_is_marked_as_user_input_and_warnings_replace(self):
        state = initial_state(particulars_input={"25": "自訂時間", "18": "1"})
        self.graph.invoke(state, self.config)
        result = self.graph.invoke(Command(resume={"action": "confirm"}), self.config)
        self.assertIn("| 25 | 正常每天工作時間 | 自訂時間 | 用戶輸入 |", result["draft_markdown"])
        self.assertEqual(result["warnings"], ["Item 18 amount does not match current contract amount"])
        self.assertTrue(all("timestamp" in event for event in result["audit"]))


if __name__ == "__main__":
    unittest.main()
