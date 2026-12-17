import unittest
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from contract_flow.extraction import Evidence, ExtractionCandidate, extract_text_document
from contract_flow.graph import build_contract_graph


FIXTURES = Path(__file__).parent / "fixtures" / "stage3"


class GroundTruthExtractor:
    """Mock implementation of the supplied fictional sample ground truth."""

    def extract(self, documents):
        by_name = {document["name"]: document for document in documents}
        def c(field_key, value, doc, quote, confidence=0.95, currency=None, section="sample paragraph"):
            return ExtractionCandidate(field_key, value, Evidence(by_name[doc]["doc_id"], section, quote), confidence, currency)
        return [
            c("subcontractor_name", "明輝勞務有限公司", "contract_excerpt.txt", "分判商名稱：明輝勞務有限公司"),
            c("particulars.item_1", "海濱商業大廈幕牆工程", "contract_excerpt.txt", "項目名稱：海濱商業大廈幕牆工程"),
            c("particulars.item_13", "明輝勞務有限公司", "contract_excerpt.txt", "分判商名稱：明輝勞務有限公司"),
            c("particulars.item_14", "新界葵涌工業街 8 號 10 樓（虛構地址）", "contract_excerpt.txt", "分判商註冊地址：新界葵涌工業街 8 號 10 樓（虛構地址）"),
            c("particulars.item_17", "rates_only", "contract_excerpt.txt", "計價合約類型：Rates Only（按實量實度單價計算）"),
            c("particulars.item_18", "1200000.00", "contract_excerpt.txt", "分包合同價：HK$1,200,000.00", currency="HKD"),
            c("work_description", "3/F 東立面新增鋁板收口工程", "quotation.txt", "工程：3/F 東立面新增鋁板收口工程（合約外工程）"),
            c("current_amount", "86500.00", "quotation.txt", "總額：HK$86,500.00", currency="HKD"),
            c("current_amount", "80000.00", "meeting_email.eml", "另早前初步估算曾提及 HK$80,000", currency="HKD", section="paragraph 5"),
            c("allocations", [{"party": "設計部", "amount": "56500.00"}, {"party": "業主", "amount": "30000.00"}], "meeting_email.eml", "引致的部分 HK$56,500 由設計部承擔；業主額外要求加厚鋁板 引致的部分 HK$30,000 由業主承擔。", section="paragraph 3"),
            c("work_category_code", "B", "quotation.txt", "（合約外工程）"),
        ]


def load_docs(*names):
    documents = []
    for name in names:
        documents.append(extract_text_document(name, (FIXTURES / name).read_bytes(), doc_id=f"doc-{name}"))
    return documents


class Stage3SyntheticSampleTests(unittest.TestCase):
    def test_main_variation_ground_truth_and_conflict_review(self):
        docs = load_docs("contract_excerpt.txt", "quotation.txt", "work_instruction.txt", "quantities.txt", "meeting_email.eml")
        graph = build_contract_graph(InMemorySaver(), extractor=GroundTruthExtractor())
        config = {"configurable": {"thread_id": "ground-truth-main"}}
        initial = {
            "case_id": "ground-truth-main", "initiator": "commercial", "contract_number": "H123B0007",
            "site_code": "H123", "subcontractor": "明輝勞務有限公司", "work_category": "B",
            "current_amount": "0", "allocations": [], "particulars_input": {}, "documents": docs,
            "history": [], "audit": [], "warnings": [], "errors": [], "draft_version": 0,
            "case_status": "running", "oa_case_id": None, "oa_status": None,
        }
        result = graph.invoke(initial, config)
        modal = result["__interrupt__"][0].value
        self.assertEqual(modal["type"], "confirm_extraction")
        candidates = modal["candidates"]
        amounts = [item for item in candidates if item["field_key"] == "current_amount"]
        self.assertEqual({item["value"] for item in amounts}, {"86500.00", "80000.00"})
        self.assertTrue(all(item["conflict"] and not item["default_selected"] for item in amounts))
        self.assertTrue(any(warning.startswith("Possible prompt-injection") for warning in result["warnings"]))
        decisions = []
        for item in candidates:
            action = "reject" if item["field_key"] == "current_amount" and item["value"] == "80000.00" else "accept"
            decisions.append({"candidate_id": item["candidate_id"], "action": action})
        result = graph.invoke(Command(resume={"action": "accept", "decisions": decisions}), config)
        self.assertEqual(result["current_amount"], "86500.00")
        self.assertEqual(result["allocations"], [{"party": "設計部", "amount": "56500.00"}, {"party": "業主", "amount": "30000.00"}])
        confirm = result["__interrupt__"][0].value
        self.assertTrue(confirm["amount_summary"]["site_manager_approval_required"])
        self.assertEqual(confirm["amount_summary"]["cumulative_total"], "86500.00")
        self.assertEqual([row["responsibility_type"] for row in confirm["allocations"]], ["internal", "external"])
        result = graph.invoke(Command(resume={"action": "confirm"}), config)
        self.assertEqual(result["__interrupt__"][0].value["type"], "review_draft")
        self.assertEqual(result["amount_summary"]["current_internal"], "56500.00")
        self.assertEqual(result["amount_summary"]["current_external"], "30000.00")
        self.assertEqual(result["particulars_values"]["17"], "純單價承包")
        self.assertTrue(any("Item 18 amount does not match" in warning for warning in result["warnings"]))
        self.assertTrue(any(warning.startswith("Possible prompt-injection") for warning in result["warnings"]))

    def test_deduction_sample_keeps_signed_amount_and_low_confidence_unselected(self):
        doc = load_docs("deduction_email.eml")[0]
        amount = ExtractionCandidate("current_amount", "-30000.00", Evidence(doc["doc_id"], "paragraph 2", "扣減金額 HK$-30,000.00"), 0.95, "HKD")
        date = ExtractionCandidate("particulars.item_22", "2027-01-01", Evidence(doc["doc_id"], "handwritten note", "完成日期疑似 2027-01-0?"), 0.4)
        self.assertIn("-30,000.00", doc["text"])
        graph = build_contract_graph(InMemorySaver(), extractor=GroundTruthExtractorForDeduction(amount, date))
        initial = {
            "case_id": "ground-truth-deduction", "initiator": "commercial", "contract_number": "H123B0007",
            "site_code": "H123", "subcontractor": "明輝勞務有限公司", "work_category": "B",
            "current_amount": "0", "allocations": [], "particulars_input": {}, "documents": [doc],
            "history": [], "audit": [], "warnings": [], "errors": [], "draft_version": 0,
            "case_status": "running", "oa_case_id": None, "oa_status": None,
        }
        result = graph.invoke(initial, {"configurable": {"thread_id": "ground-truth-deduction"}})
        modal = result["__interrupt__"][0].value
        amount_row = next(row for row in modal["candidates"] if row["field_key"] == "current_amount")
        date_row = next(row for row in modal["candidates"] if row["field_key"] == "particulars.item_22")
        self.assertFalse(date_row["default_selected"])
        self.assertEqual(amount_row["value"], "-30000.00")


class GroundTruthExtractorForDeduction:
    def __init__(self, *candidates):
        self.candidates = candidates
    def extract(self, documents):
        return list(self.candidates)


if __name__ == "__main__":
    unittest.main()
