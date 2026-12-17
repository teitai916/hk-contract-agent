import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from reportlab.pdfgen import canvas
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from contract_flow.pdf_renderer import render_contract_pdf
from contract_flow.graph import build_contract_graph
from contract_flow.mock_oa import MockOAAdapter


def synthetic_template(path: Path) -> str:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(595, 842), invariant=1)
    for number in range(1, 77):
        pdf.drawString(72, 760, f"LOCKED PAGE {number}")
        pdf.showPage()
    pdf.save()
    data = buffer.getvalue()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class PDFRendererTests(unittest.TestCase):
    def state(self):
        values = {str(i): "" for i in range(1, 38)}
        values.update({"1": "Tower A", "17": "總價承包", "25": "週一至週六 08:00–17:00", "26": "1 年", "30": "5%", "35": "收到糧單後 45 天", "18": "-30000"})
        return {
            "contract_number": "H123B0001", "draft_version": 3, "site_code": "H123", "subcontractor": "分判商",
            "work_category": "B", "current_amount": "-30000", "particulars_values": values,
            "company_name": "Example Company", "appendix_a": {},
        }

    def fonts(self):
        cjk = Path("C:/Windows/Fonts/simsun.ttc")
        italic = Path("C:/Windows/Fonts/STKAITI.TTF")
        if not cjk.exists():
            self.skipTest("A CJK TTF/TTC font is required for embedded-font PDF tests")
        return str(cjk), str(italic if italic.exists() else cjk)

    def test_full_pdf_replaces_variable_pages_and_keeps_locked_terms(self):
        cjk, italic = self.fonts()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = root / "template.pdf"
            template_hash = synthetic_template(template)
            filename, digest, output = render_contract_pdf(
                self.state(), template, root / "out", watermark=False,
                expected_template_sha256=template_hash, cjk_font=cjk, italic_font=italic,
            )
            self.assertEqual(filename, "H123B0001-v3-final.pdf")
            self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(), digest)
            rendered = PdfReader(output)
            self.assertGreater(len(rendered.pages), 62)
            text = "\n".join(page.extract_text() or "" for page in rendered.pages)
            self.assertIn("合約編號：H123B0001", text)
            self.assertIn("LOCKED PAGE 18", text)
            self.assertIn("−HK$30,000.00", text)
            self.assertIn("______________________________", text)
            self.assertNotIn("缺失清單", text)
            self.assertIn("週一至週六 08:00–17:00", text)
            self.assertTrue(any("H123B0001" in (page.extract_text() or "") for page in rendered.pages))
            second_name, second_digest, _ = render_contract_pdf(
                self.state(), template, root / "second", watermark=False,
                expected_template_sha256=template_hash, cjk_font=cjk, italic_font=italic,
            )
            self.assertEqual(filename, second_name)
            self.assertEqual(digest, second_digest)

    def test_hash_mismatch_rejects_output(self):
        with tempfile.TemporaryDirectory() as directory:
            template = Path(directory) / "template.pdf"
            synthetic_template(template)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                render_contract_pdf(self.state(), template, Path(directory) / "out", watermark=False, expected_template_sha256="0" * 64)

    def test_draft_and_final_are_distinct_and_watermarked_draft(self):
        cjk, italic = self.fonts()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = root / "template.pdf"
            digest = synthetic_template(template)
            draft_name, _, draft = render_contract_pdf(self.state(), template, root / "out", watermark=True, expected_template_sha256=digest, cjk_font=cjk, italic_font=italic)
            final_name, _, final = render_contract_pdf(self.state(), template, root / "out", watermark=False, expected_template_sha256=digest, cjk_font=cjk, italic_font=italic)
            self.assertEqual(draft_name, "H123B0001-v3-draft.pdf")
            self.assertEqual(final_name, "H123B0001-v3-final.pdf")
            self.assertIn("DRAFT", PdfReader(draft).pages[17].extract_text())
            self.assertNotIn("DRAFT", PdfReader(final).pages[17].extract_text())

    def test_final_render_failure_does_not_create_oa_and_can_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            oa = MockOAAdapter(Path(directory) / "oa.sqlite")
            final_calls = 0

            def renderer(state, watermark):
                nonlocal final_calls
                if not watermark:
                    final_calls += 1
                    if final_calls == 1:
                        raise RuntimeError("simulated render failure")
                name = f"{state['contract_number']}-v{state['draft_version']}-{'draft' if watermark else 'final'}.pdf"
                output = Path(directory) / name
                output.write_bytes(b"mock PDF")
                return name, hashlib.sha256(output.read_bytes()).hexdigest(), output

            graph = build_contract_graph(InMemorySaver(), oa_adapter=oa, pdf_renderer=renderer)
            config = {"configurable": {"thread_id": "pdf-retry"}}
            initial = {
                "case_id": "pdf-retry", "initiator": "user", "contract_number": "H123B0001", "site_code": "H123",
                "subcontractor": "vendor", "work_category": "B", "current_amount": "10",
                "allocations": [{"party": "業主", "amount": "10"}], "particulars_input": {}, "history": [],
                "audit": [], "warnings": [], "errors": [], "draft_version": 0, "case_status": "running",
            }
            graph.invoke(initial, config)
            graph.invoke(Command(resume={"action": "confirm"}), config)
            failed = graph.invoke(Command(resume={"action": "approve"}), config)
            self.assertEqual(failed["case_status"], "pdf_failed")
            self.assertEqual(oa.count_cases(), 0)
            retried = graph.invoke(Command(goto="render_pdf_final"), config)
            self.assertEqual(retried["case_status"], "completed")
            self.assertEqual(oa.count_cases(), 1)
            case = oa.get_case(retried["oa_case_id"])
            self.assertEqual(case["pdf_filename"], "H123B0001-v1-final.pdf")
            self.assertTrue(case["pdf_sha256"])

    def test_api_pdf_download_checks_allowlist_and_not_found(self):
        from fastapi.testclient import TestClient
        from contract_flow.api import create_app

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def renderer(state, watermark):
                name = f"{state['contract_number']}-v{state['draft_version']}-{'draft' if watermark else 'final'}.pdf"
                path = root / name
                path.write_bytes(b"synthetic pdf payload")
                return name, hashlib.sha256(path.read_bytes()).hexdigest(), path

            app = create_app(root / "case.sqlite", {"allowed"}, pdf_renderer_adapter=renderer, pdf_output_dir=root)
            client = TestClient(app)
            body = {
                "initiator": "allowed", "contract_number": "H123B0001", "site_code": "H123",
                "subcontractor": "vendor", "work_category": "B", "current_amount": "10",
                "allocations": [{"party": "業主", "amount": "10"}], "particulars_input": {},
            }
            created = client.post("/api/contract-cases", json=body).json()
            case_id = created["case_id"]
            client.post(f"/api/contract-cases/{case_id}/resume", json={"initiator": "allowed", "action": "confirm"})
            draft = client.get(f"/api/contract-cases/{case_id}/pdf?initiator=allowed&version=draft")
            self.assertEqual(draft.status_code, 200)
            self.assertEqual(draft.content, b"synthetic pdf payload")
            self.assertEqual(client.get(f"/api/contract-cases/{case_id}/pdf?initiator=allowed&version=final").status_code, 404)
            approved = client.post(f"/api/contract-cases/{case_id}/resume", json={"initiator": "allowed", "action": "approve"}).json()
            download = client.get(f"/api/contract-cases/{case_id}/pdf?initiator=allowed")
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.content, b"synthetic pdf payload")
            self.assertEqual(client.get(f"/api/contract-cases/{case_id}/pdf?initiator=intruder").status_code, 403)
            self.assertEqual(client.get("/api/contract-cases/missing/pdf?initiator=allowed").status_code, 404)
            self.assertEqual(client.get(f"/api/contract-cases/{case_id}/pdf?initiator=allowed&version=../../secret").status_code, 422)
            case = app.state.oa.get_case(approved["oa_case_id"])
            self.assertEqual(case["pdf_filename"], "H123B0001-v1-final.pdf")
            for connection in app.state.database_connections:
                connection.close()


if __name__ == "__main__":
    unittest.main()
