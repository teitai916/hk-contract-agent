"""Serializable LangGraph state for the stage-two 2A workflow."""

from operator import add
from typing import Annotated, Any, TypedDict


class ContractState(TypedDict, total=False):
    case_id: str
    initiator: str
    contract_number: str
    site_code: str
    subcontractor: str
    work_category: str
    pricing_contract_type: str | None
    current_amount: str
    allocations: list[dict[str, str]]
    particulars_input: dict[str, Any]
    particulars_values: dict[str, Any]
    particulars_sources: dict[str, str]
    amount_summary: dict[str, str | bool] | None
    draft_markdown: str | None
    missing_items: list[int]
    errors: list[str]
    oa_case_id: str | None
    oa_status: str | None
    case_status: str
    draft_version: int
    history: list[dict[str, str]]
    audit: Annotated[list[dict[str, Any]], add]
    warnings: list[str]
    route: str
    oa_payload: dict[str, Any]
    refresh_changed: bool
    documents: list[dict[str, Any]]
    extraction_candidates: list[dict[str, Any]]
    extraction_error: str | None
    extraction_warnings: list[str]
    discarded_candidates: list[dict[str, Any]]
    sample_scenario: str
    extraction_confirmed: dict[str, Any]
    document_fields: list[str]
    manually_edited_fields: list[str]
    pdf_draft_filename: str | None
    pdf_final_filename: str | None
    pdf_sha256: str | None
    pdf_error: str | None

