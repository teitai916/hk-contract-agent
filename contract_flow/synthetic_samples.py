"""Fictional stage-three test pack and its extraction ground truth."""

from pathlib import Path
from typing import Any

from .extraction import Evidence, ExtractionCandidate, extract_text_document


SAMPLE_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "stage3"


def load_sample_documents(scenario: str) -> list[dict[str, Any]]:
    names = (
        ["contract_excerpt.txt", "quotation.txt", "work_instruction.txt", "quantities.txt", "meeting_email.eml"]
        if scenario == "main" else ["deduction_email.eml"] if scenario == "deduction" else None
    )
    if names is None:
        raise ValueError("scenario must be main or deduction")
    return [extract_text_document(name, (SAMPLE_DIR / name).read_bytes()) for name in names]


def _candidate(documents, field: str, value: Any, doc: str, quote: str, *, confidence: float = .95, currency: str | None = None, location="sample text"):
    doc_id = next(item["doc_id"] for item in documents if item["name"] == doc)
    return ExtractionCandidate(field, value, Evidence(doc_id, location, quote), confidence, currency)


def main_ground_truth(documents) -> list[ExtractionCandidate]:
    return [
        _candidate(documents, "subcontractor_name", "明輝勞務有限公司", "contract_excerpt.txt", "分判商名稱：明輝勞務有限公司"),
        _candidate(documents, "particulars.item_1", "海濱商業大廈幕牆工程", "contract_excerpt.txt", "項目名稱：海濱商業大廈幕牆工程"),
        _candidate(documents, "particulars.item_13", "明輝勞務有限公司", "contract_excerpt.txt", "分判商名稱：明輝勞務有限公司"),
        _candidate(documents, "particulars.item_14", "新界葵涌工業街 8 號 10 樓（虛構地址）", "contract_excerpt.txt", "分判商註冊地址：新界葵涌工業街 8 號 10 樓（虛構地址）"),
        _candidate(documents, "particulars.item_17", "rates_only", "contract_excerpt.txt", "計價合約類型：Rates Only（按實量實度單價計算）"),
        _candidate(documents, "particulars.item_18", "1200000.00", "contract_excerpt.txt", "分包合同價：HK$1,200,000.00", currency="HKD"),
        _candidate(documents, "work_description", "3/F 東立面新增鋁板收口工程", "quotation.txt", "工程：3/F 東立面新增鋁板收口工程（合約外工程）"),
        _candidate(documents, "current_amount", "86500.00", "quotation.txt", "總額：HK$86,500.00", currency="HKD"),
        _candidate(documents, "current_amount", "80000.00", "meeting_email.eml", "另早前初步估算曾提及 HK$80,000", currency="HKD", location="email body"),
        _candidate(documents, "allocations", [{"party": "設計部", "amount": "56500.00"}, {"party": "業主", "amount": "30000.00"}], "meeting_email.eml", "引致的部分 HK$56,500 由設計部承擔；業主額外要求加厚鋁板 引致的部分 HK$30,000 由業主承擔。", location="email body"),
        _candidate(documents, "work_category_code", "B", "quotation.txt", "（合約外工程）"),
    ]


def deduction_ground_truth(documents) -> list[ExtractionCandidate]:
    return [
        _candidate(documents, "current_amount", "-30000.00", "deduction_email.eml", "扣減金額 HK$-30,000.00", currency="HKD", location="email body"),
        _candidate(documents, "allocations", [{"party": "分判商", "amount": "-30000.00"}], "deduction_email.eml", "由分判商承擔。", location="email body"),
        _candidate(documents, "particulars.item_22", "2027-01-01", "deduction_email.eml", "完成日期疑似 2027-01-0?", confidence=.4, location="handwritten note"),
    ]


def ground_truth(scenario: str, documents: list[dict[str, Any]] | None = None) -> list[ExtractionCandidate]:
    documents = documents or load_sample_documents(scenario)
    return main_ground_truth(documents) if scenario == "main" else deduction_ground_truth(documents)
