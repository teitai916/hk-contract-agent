import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from contract_flow.api import create_app
from contract_flow.chat_intent import ChatIntentParser, INTENTS, empty_params


class FakeOpenAIClient:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.result, ensure_ascii=False)))])


class StubParser:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def parse(self, **_kwargs):
        if self.error:
            raise self.error
        return self.result


def intent_payload(intent):
    params = empty_params()
    steps = {
        "answer_question": "confirm_allocations",
        "confirm_current_step": "confirm_allocations",
        "cancel_case": "confirm_allocations",
        "edit_allocations": "confirm_allocations",
        "edit_current_amount": "confirm_allocations",
        "select_candidates": "confirm_extraction",
        "approve_draft": "review_draft",
        "back_to_allocations": "review_draft",
        "simulate_approve": "result",
        "simulate_return": "result",
        "load_synthetic": "opening",
        "unclear": "opening",
    }
    if intent == "edit_allocations":
        params["rows"] = [{"party": "設計部", "amount": "50000"}]
    elif intent == "edit_current_amount":
        params["amount"] = "50000"
    elif intent == "select_candidates":
        params["candidate_ids"] = ["candidate-1"]
    elif intent == "load_synthetic":
        params["scenario"] = "main"
    return {"intent": intent, "params": params, "reply_text": "Parsed", "confidence": 0.9}, steps[intent]


class ChatIntentTests(unittest.TestCase):
    def test_fake_client_parses_every_fixed_intent_with_structured_outputs(self):
        for intent in INTENTS:
            with self.subTest(intent=intent):
                result, step = intent_payload(intent)
                candidates = [{"candidate_id": "candidate-1", "field_key": "current_amount", "value": "50000", "conflict": False}] if intent == "select_candidates" else []
                client = FakeOpenAIClient(result)
                parser = ChatIntentParser(client, "fake-model")

                summary = {"candidates": candidates, "oa_status": "pending" if intent.startswith("simulate_") else None}
                parsed = parser.parse(message="user request", current_step=step, case_summary=summary)

                self.assertEqual(parsed["intent"], intent)
                self.assertEqual(client.calls[0]["model"], "fake-model")
                self.assertEqual(client.calls[0]["response_format"]["json_schema"]["strict"], True)
                self.assertEqual(client.calls[0]["temperature"], 0)

    def test_result_step_simulate_approve_requires_pending_oa_and_null_scenario(self):
        result, _ = intent_payload("simulate_approve")
        parser = ChatIntentParser(FakeOpenAIClient(result), "fake-model")

        parsed = parser.parse(message="模擬批核", current_step="result", case_summary={"oa_status": "pending"})

        self.assertEqual(parsed["intent"], "simulate_approve")
        self.assertIsNone(parsed["params"]["scenario"])

    def test_simulate_with_scenario_is_unclear_with_chinese_guidance(self):
        result, _ = intent_payload("simulate_approve")
        result["params"]["scenario"] = "main"
        parser = ChatIntentParser(FakeOpenAIClient(result), "fake-model")

        parsed = parser.parse(message="模擬批核 main", current_step="result", case_summary={"oa_status": "pending"})

        self.assertEqual(parsed["intent"], "unclear")
        self.assertIn("不需要選擇情境", parsed["reply_text"])
        self.assertNotIn("params.scenario", parsed["reply_text"])

    def test_simulate_outside_result_step_is_rejected_in_chinese(self):
        result, _ = intent_payload("simulate_approve")
        parser = ChatIntentParser(FakeOpenAIClient(result), "fake-model")

        parsed = parser.parse(message="模擬批核", current_step="review_draft", case_summary={"oa_status": "pending"})

        self.assertEqual(parsed["intent"], "unclear")
        self.assertIn("草稿覆核步驟", parsed["reply_text"])

    def test_select_all_with_conflict_candidates_asks_user_to_choose(self):
        result, _ = intent_payload("select_candidates")
        result["params"]["candidate_ids"] = None
        result["params"]["all"] = True
        candidates = [
            {"candidate_id": "amount-86500", "field_key": "current_amount", "value": "86500.00", "conflict": True},
            {"candidate_id": "amount-80000", "field_key": "current_amount", "value": "80000.00", "conflict": True},
        ]
        parser = ChatIntentParser(FakeOpenAIClient(result), "fake-model")

        parsed = parser.parse(message="全部採用", current_step="confirm_extraction", case_summary={"candidates": candidates})

        self.assertEqual(parsed["intent"], "unclear")
        self.assertIn("amount-86500", parsed["reply_text"])
        self.assertIn("86500.00", parsed["reply_text"])
        self.assertIn("amount-80000", parsed["reply_text"])
        self.assertIn("80000.00", parsed["reply_text"])

    def test_select_candidate_id_is_allowed_and_invalid_id_is_rejected(self):
        result, _ = intent_payload("select_candidates")
        candidate = {"candidate_id": "amount-86500", "field_key": "current_amount", "value": "86500.00", "conflict": True}
        result["params"]["candidate_ids"] = [candidate["candidate_id"]]
        parser = ChatIntentParser(FakeOpenAIClient(result), "fake-model")

        parsed = parser.parse(message="採用 86500", current_step="confirm_extraction", case_summary={"candidates": [candidate]})
        self.assertEqual(parsed["intent"], "select_candidates")
        self.assertEqual(parsed["params"]["candidate_ids"], ["amount-86500"])

        result["params"]["candidate_ids"] = ["not-in-list"]
        invalid_parser = ChatIntentParser(FakeOpenAIClient(result), "fake-model")
        with self.assertRaisesRegex(ValueError, "invalid candidate_id"):
            invalid_parser.parse(message="採用未知候選", current_step="confirm_extraction", case_summary={"candidates": [candidate]})

    def test_model_failure_is_downgraded_to_unclear_by_api(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(Path(temp_dir) / "chat-intent.sqlite", {"authorized"}, intent_parser=StubParser(error=RuntimeError("model offline")))
            try:
                with TestClient(app) as client:
                    response = client.post("/api/chat-intent", json={
                        "initiator": "authorized", "case_id": None, "message": "確認", "current_step": "opening", "case_summary": {},
                    })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["intent"], "unclear")
                self.assertIn("結構化按鈕", response.json()["reply_text"])
            finally:
                for connection in app.state.database_connections:
                    connection.close()

    def test_simulate_scenario_is_downgraded_to_chinese_unclear_by_api(self):
        result, _ = intent_payload("simulate_approve")
        result["params"]["scenario"] = "main"
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(Path(temp_dir) / "chat-simulate.sqlite", {"authorized"}, intent_parser=StubParser(result))
            try:
                with TestClient(app) as client:
                    created = client.post("/api/contract-cases", json={
                        "initiator": "authorized", "contract_number": "H123B0001", "site_code": "H123",
                        "subcontractor": "Vendor", "work_category": "B", "current_amount": "100",
                        "allocations": [{"party": "業主", "amount": "100"}], "particulars_input": {},
                    }).json()
                    response = client.post("/api/chat-intent", json={
                        "initiator": "authorized", "case_id": created["case_id"], "message": "模擬批核 main",
                        "current_step": "result", "case_summary": {"oa_status": "pending"},
                    })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["intent"], "unclear")
                self.assertIn("不需要選擇情境", response.json()["reply_text"])
                self.assertNotIn("params.scenario", response.json()["reply_text"])
            finally:
                for connection in app.state.database_connections:
                    connection.close()

    def test_mock_mode_returns_unclear_without_model(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(Path(temp_dir) / "chat-mock.sqlite", {"authorized"})
            try:
                with TestClient(app) as client:
                    response = client.post("/api/chat-intent", json={
                        "initiator": "authorized", "message": "全部採用", "current_step": "opening", "case_summary": {},
                    })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["intent"], "unclear")
            finally:
                for connection in app.state.database_connections:
                    connection.close()

    def test_invalid_model_params_are_rejected(self):
        result, _ = intent_payload("edit_allocations")
        result["params"]["rows"][0]["party"] = "未列責任方"
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(Path(temp_dir) / "chat-invalid.sqlite", {"authorized"}, intent_parser=StubParser(result))
            try:
                with TestClient(app) as client:
                    created = client.post("/api/contract-cases", json={
                        "initiator": "authorized", "contract_number": "H123B0001", "site_code": "H123",
                        "subcontractor": "Vendor", "work_category": "B", "current_amount": "100",
                        "allocations": [{"party": "業主", "amount": "100"}], "particulars_input": {},
                    }).json()
                    response = client.post("/api/chat-intent", json={
                        "initiator": "authorized", "case_id": created["case_id"], "message": "改責任拆分",
                        "current_step": "confirm_allocations", "case_summary": {},
                    })
                self.assertEqual(response.status_code, 422)
                self.assertIn("invalid party", response.json()["detail"])
            finally:
                for connection in app.state.database_connections:
                    connection.close()

    def test_step_mismatch_downgrades_without_advancing_graph(self):
        result, _ = intent_payload("approve_draft")
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(Path(temp_dir) / "chat-step.sqlite", {"authorized"}, intent_parser=StubParser(result))
            try:
                with TestClient(app) as client:
                    created = client.post("/api/contract-cases", json={
                        "initiator": "authorized", "contract_number": "H123B0001", "site_code": "H123",
                        "subcontractor": "Vendor", "work_category": "B", "current_amount": "100",
                        "allocations": [{"party": "業主", "amount": "100"}], "particulars_input": {},
                    }).json()
                    config = {"configurable": {"thread_id": created["case_id"]}}
                    before = app.state.graph.get_state(config).next
                    parsed = client.post("/api/chat-intent", json={
                        "initiator": "authorized", "case_id": created["case_id"], "message": "批准草稿",
                        "current_step": "confirm_allocations", "case_summary": {},
                    })
                    after = app.state.graph.get_state(config).next
                self.assertEqual(parsed.status_code, 200)
                self.assertEqual(parsed.json()["intent"], "unclear")
                self.assertIn("責任拆分確認步驟", parsed.json()["reply_text"])
                self.assertEqual(after, before)
            finally:
                for connection in app.state.database_connections:
                    connection.close()


if __name__ == "__main__":
    unittest.main()
