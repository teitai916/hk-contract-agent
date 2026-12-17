import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from contract_flow.api import create_app


class Stage5AddendumTests(unittest.TestCase):
    def test_ui_initiator_names_sample_loader_and_ground_truth_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = create_app(root / "checkpoint.sqlite", {"authorized", "second"}, pdf_output_dir=root / "pdfs", oa_database=root / "oa.sqlite")
            client = TestClient(app)
            ui = client.get("/")
            self.assertEqual(ui.status_code, 200)
            self.assertIn("不是登入或身份驗證", ui.text)
            self.assertIn("history_approved_total", ui.text)
            self.assertIn("累計金額超過HK$50,000且含內部責任，OA內需送地盤經理審批", ui.text)
            self.assertIn("button.disabled=true", ui.text)
            names = client.get("/api/initiators").json()
            self.assertEqual(names, {"initiators": ["authorized", "second"]})
            self.assertNotIn("OPENAI_API_KEY", str(names))
            self.assertEqual(client.get("/api/demo-config?initiator=intruder").status_code, 403)
            self.assertEqual(client.get("/api/demo-config?initiator=authorized").status_code, 200)
            denied = client.post("/api/contract-cases/synthetic-sample", data={"initiator": "intruder", "scenario": "main"})
            self.assertEqual(denied.status_code, 403)
            created = client.post("/api/contract-cases/synthetic-sample", data={"initiator": "authorized", "scenario": "main"})
            self.assertEqual(created.status_code, 200)
            payload = created.json()
            self.assertEqual(payload["interrupt"]["type"], "confirm_extraction")
            report = client.get(f"/api/contract-cases/{payload['case_id']}/extraction-report?initiator=authorized")
            self.assertEqual(report.status_code, 200)
            result = report.json()
            self.assertTrue(result["compared_before_confirmation"])
            self.assertIn("hits", result)
            self.assertIn("missed", result)
            self.assertIn("wrong_values", result)
            self.assertIn("discarded", result)
            self.assertEqual(result["fabricated_evidence_discard_count"], 0)
            for connection in app.state.database_connections:
                connection.close()

    def test_ground_truth_report_requires_case_owner_and_unknown_case_is_404(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = create_app(root / "checkpoint.sqlite", {"authorized", "other"}, oa_database=root / "oa.sqlite")
            client = TestClient(app)
            created = client.post("/api/contract-cases/synthetic-sample", data={"initiator": "authorized", "scenario": "deduction"}).json()
            self.assertEqual(client.get(f"/api/contract-cases/{created['case_id']}/extraction-report?initiator=other").status_code, 403)
            self.assertEqual(client.get("/api/contract-cases/no-such-case/extraction-report?initiator=authorized").status_code, 404)
            for connection in app.state.database_connections:
                connection.close()

    def test_env_database_paths_are_separate_and_persistent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkpoint = root / "state" / "checkpoints.sqlite"
            oa_db = root / "state" / "oa.sqlite"
            with patch.dict("os.environ", {
                "CONTRACT_CHECKPOINT_DB": str(checkpoint),
                "CONTRACT_MOCK_OA_DB": str(oa_db),
                "CONTRACT_PDF_OUTPUT_DIR": str(root / "pdfs"),
                "CONTRACT_DEPT_INITIATORS": "authorized",
            }):
                first = create_app()
                payload = {"contract_number":"H123B0001","initiator":"authorized","current_total":"1","current_internal":"1","current_external":"0","cumulative_total":"1","cumulative_internal":"1","cumulative_external":"0","draft_markdown":"sample","missing_items":[]}
                first.state.oa.create_case(payload, "persist:v1")
                self.assertTrue(checkpoint.is_file())
                self.assertTrue(oa_db.is_file())
                second = create_app()
                self.assertEqual(second.state.oa.count_cases(), 1)
                for app in (first, second):
                    for connection in app.state.database_connections:
                        connection.close()


if __name__ == "__main__":
    unittest.main()
