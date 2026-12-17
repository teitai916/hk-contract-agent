"""Deterministic human-in-the-loop LangGraph for milestone 2A."""

from decimal import Decimal
from datetime import datetime, timezone
import json
import uuid
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from contract_core import (
    Allocation, ApprovalStatus, CaseInput, HistoricalAmount, PricingContractType, assemble_particulars,
    parse_contract_number, summarize_allocations, summarize_amounts,
)
from .state import ContractState
from .particulars_schema import PARTICULARS_SCHEMA
from .extraction import Extractor, ExtractionCandidate, Evidence, candidate_to_dict, normalize_evidence_text, validate_candidate
from contract_core.responsibility import RESPONSIBILITY_CLASS

DEFAULT_ITEMS = (25, 26, 30, 35)

def _audit(event: str, **details: Any) -> dict[str, Any]:
    return {"event": event, "timestamp": datetime.now(timezone.utc).isoformat(), **details}


def extract_documents(state: ContractState, extractor: Extractor) -> dict[str, Any]:
    warnings: list[str] = []
    for document in state.get("documents", []):
        warnings.extend(document.get("warnings", []))
    try:
        candidates = extractor.extract(state.get("documents", []))
    except Exception as exc:
        warnings.append("Document extraction failed; continue with manual entry")
        return {"documents": [], "extraction_error": str(exc), "extraction_candidates": [], "warnings": warnings, "extraction_warnings": warnings, "audit": [_audit("extraction_failed", error=str(exc))]}
    accepted: list[dict[str, Any]] = []
    discarded: list[dict[str, Any]] = []
    for candidate in candidates:
        valid, warning = validate_candidate(candidate)
        source_text = next((doc.get("text", "") for doc in state.get("documents", []) if doc.get("doc_id", doc.get("name")) == candidate.evidence.document), "")
        if valid and (not source_text or normalize_evidence_text(candidate.evidence.quote) not in normalize_evidence_text(source_text)):
            valid, warning = False, "evidence quote is not a substring of the named source document"
        if not valid:
            discarded_field_key = getattr(candidate, "field_key", "<missing>")
            warnings.append(f"Discarded candidate field_key={discarded_field_key!r}: {warning}")
            discarded.append({"field_key": getattr(candidate, "field_key", None), "reason": warning})
            continue
        if warning:
            warnings.append(warning)
        payload = candidate_to_dict(candidate)
        field = candidate.field_key
        payload["preflight_warning"] = None
        if field.startswith("particulars.item_"):
            current = state.get("particulars_input", {}).get(field.rsplit("_", 1)[1])
        else:
            current = state.get({"subcontractor_name": "subcontractor", "work_category_code": "work_category"}.get(field, field))
        payload["user_conflict"] = current is not None and str(current) != str(candidate.value)
        payload["low_confidence"] = candidate.confidence < 0.6
        payload["unknown_responsibility"] = field == "allocations" and any(row["party"] not in RESPONSIBILITY_CLASS for row in candidate.value)
        if field == "site_code" and candidate.value != state.get("contract_number", "")[:4]:
            payload["preflight_warning"] = "候選地盤代碼與合約編號地盤段不一致"
        if field == "work_category_code" and candidate.value != state.get("contract_number", "")[4:5]:
            payload["preflight_warning"] = "候選工程類別與合約編號類別不一致"
        accepted.append(payload)

    # Merge equal values with multiple citations; retain all distinct values as a conflict group.
    grouped: dict[str, list[dict[str, Any]]] = {}
    for candidate in accepted:
        grouped.setdefault(candidate["field_key"], []).append(candidate)
    normalized: list[dict[str, Any]] = []
    for field_key, items in grouped.items():
        value_groups: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            value_groups.setdefault(json.dumps(item["value"], sort_keys=True, ensure_ascii=False), []).append(item)
        conflict = len(value_groups) > 1
        group_id = str(uuid.uuid4()) if conflict else None
        for equivalents in value_groups.values():
            item = equivalents[0]
            item["evidence"] = [citation for entry in equivalents for citation in entry["evidence"]]
            item["confidence"] = max(entry["confidence"] for entry in equivalents)
            item["conflict"] = conflict or item["user_conflict"]
            item["conflict_group_id"] = group_id
            item["default_selected"] = item["confidence"] >= 0.6 and not item["conflict"] and not item["preflight_warning"] and not item["unknown_responsibility"]
            normalized.append(item)
        if conflict:
            warnings.append(f"Conflicting document candidates for {field_key}; user selection required")
    return {"documents": [], "extraction_candidates": normalized, "warnings": warnings, "extraction_warnings": warnings, "discarded_candidates": discarded, "audit": [_audit("documents_extracted", candidate_count=len(normalized), discarded_count=len(discarded))]}


def confirm_extraction(state: ContractState) -> dict[str, Any]:
    response = interrupt({
        "type": "confirm_extraction", "candidates": state.get("extraction_candidates", []),
        "extraction_error": state.get("extraction_error"), "actions": ["accept", "edit", "reject", "continue", "cancel"],
    })
    action = response.get("action")
    if action == "cancel":
        return {"case_status": "cancelled", "audit": [_audit("extraction_cancelled")]}
    if action == "continue":
        return {"route": "continue", "audit": [_audit("extraction_skipped_or_failed")]}
    decisions = {item["candidate_id"]: item for item in response.get("decisions", [])}
    values = dict(state.get("extraction_confirmed", {}))
    document_fields = list(state.get("document_fields", []))
    manually_edited = list(state.get("manually_edited_fields", []))
    audit = []
    warnings: list[str] = []
    for candidate in state.get("extraction_candidates", []):
        decision = decisions.get(candidate["candidate_id"])
        if decision is None:
            continue
        choice = decision["action"]
        field = candidate["field_key"]
        if choice == "reject":
            audit.append(_audit("extraction_rejected", candidate_id=candidate["candidate_id"], field_key=field, evidence=candidate["evidence"]))
            continue
        value = decision.get("edited_value", candidate["value"]) if choice == "edit" else candidate["value"]
        if choice == "edit":
            evidence = candidate["evidence"][0]
            edited = ExtractionCandidate(
                field, value, Evidence(evidence["doc_id"], evidence["page_or_section"], evidence["quote"]),
                candidate["confidence"], candidate.get("currency"), candidate["candidate_id"],
            )
            valid, message = validate_candidate(edited)
            if not valid:
                raise ValueError(f"Invalid edited candidate: {message}")
            if field == "allocations" and any(row["party"] not in RESPONSIBILITY_CLASS for row in value):
                raise ValueError("Edited allocation contains an unknown responsibility party")
        if field == "current_amount" and (not isinstance(value, str) or not candidate.get("currency")):
            raise ValueError("edited current_amount must be a decimal string with currency")
        if field == "allocations" and any(row["party"] not in RESPONSIBILITY_CLASS for row in value):
            warnings.append("Unknown responsibility party is not allowed; edit the candidate to a mapped party or reject it")
            audit.append(_audit("extraction_rejected", candidate_id=candidate["candidate_id"], field_key=field, reason="unknown responsibility party", evidence=candidate["evidence"]))
            continue
        if field == "site_code" and value != state.get("contract_number", "")[:4]:
            warnings.append("Extracted site_code does not match the contract number; candidate not applied")
            audit.append(_audit("extraction_rejected", candidate_id=candidate["candidate_id"], field_key=field, reason="site code mismatch", evidence=candidate["evidence"]))
            continue
        if field == "work_category_code" and value != state.get("contract_number", "")[4:5]:
            warnings.append("Extracted work_category_code does not match the contract number; candidate not applied")
            audit.append(_audit("extraction_rejected", candidate_id=candidate["candidate_id"], field_key=field, reason="category mismatch", evidence=candidate["evidence"]))
            continue
        values[field] = value
        if field not in document_fields:
            document_fields.append(field)
        if choice == "edit" and field not in manually_edited:
            manually_edited.append(field)
        audit.append(_audit("extraction_edited" if choice == "edit" else "extraction_accepted", candidate_id=candidate["candidate_id"], field_key=field, evidence=candidate["evidence"]))
    selected_amount = values.get("current_amount", state.get("current_amount", "0"))
    if "allocations" in values:
        from decimal import Decimal
        total = sum((Decimal(row["amount"]) for row in values["allocations"]), Decimal("0"))
        if total != Decimal(selected_amount):
            warnings.append("Confirmed allocation candidate total does not equal selected current_amount")
    prior_extraction_warnings = list(state.get("extraction_warnings", []))
    prior_extraction_warnings.extend(warnings)
    return {"extraction_confirmed": values, "document_fields": document_fields, "manually_edited_fields": manually_edited, "route": "continue", "audit": audit, "warnings": prior_extraction_warnings, "extraction_warnings": prior_extraction_warnings}


def apply_extraction(state: ContractState) -> dict[str, Any]:
    confirmed = state.get("extraction_confirmed", {})
    particulars = dict(state.get("particulars_input", {}))
    updates: dict[str, Any] = {}
    for field, value in confirmed.items():
        if field.startswith("particulars.item_"):
            item_number = field.rsplit("_", 1)[1]
            if item_number == "17" and value == "rates_only":
                value = PricingContractType.UNIT_RATE.value
            if item_number == "17":
                updates["pricing_contract_type"] = value
            else:
                particulars[item_number] = value
        elif field == "subcontractor_name":
            updates["subcontractor"] = value
            particulars["13"] = value
        elif field == "work_category_code":
            updates["work_category"] = value
        elif field == "work_description":
            particulars["9"] = value
        elif field == "site_name":
            particulars["1"] = value
        elif field == "allocations":
            updates["allocations"] = value
        else:
            updates[field] = value
    updates["particulars_input"] = particulars
    return updates


def _allocations(rows: list[dict[str, str]]) -> list[Allocation]:
    return [Allocation(row["party"], Decimal(row["amount"])) for row in rows]


def _amounts(state: ContractState, allocations: list[Allocation]) -> dict[str, Any]:
    totals: dict[str, Decimal] = {}
    for row in allocations:
        totals[row.responsibility_party] = totals.get(row.responsibility_party, Decimal("0")) + row.amount
    grouped = summarize_allocations(totals)
    history = [
        HistoricalAmount(
            row["contract_number"], Decimal(row["amount"]), ApprovalStatus(row["status"]),
            Decimal(row["internal_amount"]), Decimal(row["external_amount"]),
        )
        for row in state.get("history", [])
    ]
    has_internal_responsibility = any(
        RESPONSIBILITY_CLASS[item.responsibility_party] == "internal" and item.amount != 0
        for item in allocations
    )
    summary = summarize_amounts(
        state["contract_number"], Decimal(state["current_amount"]), history,
        current_internal_amount=grouped["internal"], current_external_amount=grouped["external"],
        has_internal_responsibility=has_internal_responsibility,
        work_category=state.get("work_category"),
    )
    allocation_breakdown = [
        {
            "party": item.responsibility_party,
            "amount": str(item.amount),
            "responsibility_type": RESPONSIBILITY_CLASS[item.responsibility_party],
        }
        for item in allocations
    ]
    return {
        "current_total": str(summary.current_amount), "current_internal": str(summary.current_internal_amount),
        "current_external": str(summary.current_external_amount), "cumulative_total": str(summary.cumulative_amount),
        "cumulative_internal": str(summary.cumulative_internal_amount), "cumulative_external": str(summary.cumulative_external_amount),
        "history_approved_total": str(summary.approved_historical_amount),
        "history_approved_internal": str(summary.approved_historical_internal_amount),
        "history_approved_external": str(summary.approved_historical_external_amount),
        "exceeds_threshold": summary.exceeds_threshold,
        "has_internal_responsibility": summary.has_internal_responsibility,
        "site_manager_approval_required": summary.site_manager_approval_required,
        "allocation_breakdown": allocation_breakdown,
    }


def _unbalanced_amount_preview(state: ContractState, allocations: list[Allocation], error: str) -> dict[str, Any]:
    totals: dict[str, Decimal] = {}
    for item in allocations:
        if item.responsibility_party not in RESPONSIBILITY_CLASS:
            return {"preview_error": error}
        totals[item.responsibility_party] = totals.get(item.responsibility_party, Decimal("0")) + item.amount
    grouped = summarize_allocations(totals)
    current = Decimal(state["current_amount"])
    approved = [
        row for row in state.get("history", [])
        if row["contract_number"] == state["contract_number"] and row["status"] == "approved"
    ]
    history_total = sum((Decimal(row["amount"]) for row in approved), Decimal("0"))
    history_internal = sum((Decimal(row["internal_amount"]) for row in approved), Decimal("0"))
    history_external = sum((Decimal(row["external_amount"]) for row in approved), Decimal("0"))
    cumulative = history_total + current
    has_internal = any(
        RESPONSIBILITY_CLASS[item.responsibility_party] == "internal" and item.amount != 0
        for item in allocations
    )
    return {
        "preview_error": error,
        "current_total": str(current), "current_internal": str(grouped["internal"]),
        "current_external": str(grouped["external"]),
        "allocation_total": str(sum(totals.values(), Decimal("0"))),
        "allocation_matches_total": sum(totals.values(), Decimal("0")) == current,
        "history_approved_total": str(history_total),
        "history_approved_internal": str(history_internal),
        "history_approved_external": str(history_external),
        "cumulative_total": str(cumulative),
        "cumulative_internal": str(history_internal + grouped["internal"]),
        "cumulative_external": str(history_external + grouped["external"]),
        "exceeds_threshold": cumulative > Decimal("50000"),
        "has_internal_responsibility": has_internal,
        "site_manager_approval_required": state.get("work_category") == "B" and cumulative > Decimal("50000") and has_internal,
        "allocation_breakdown": [
            {"party": party, "amount": str(amount), "responsibility_type": RESPONSIBILITY_CLASS[party]}
            for party, amount in totals.items()
        ],
    }


def validate_case(state: ContractState) -> dict[str, Any]:
    errors: list[str] = []
    try:
        parsed = parse_contract_number(state.get("contract_number", ""), state.get("work_category"))
        if parsed.site_code != state.get("site_code"):
            errors.append("Contract number site code does not match site_code")
    except (ValueError, TypeError) as exc:
        errors.append(str(exc))
    for key in ("initiator", "site_code", "subcontractor"):
        value = state.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"Missing core field: {key}")
    pricing_type = state.get("pricing_contract_type")
    if pricing_type is not None and pricing_type not in {value.value for value in PricingContractType}:
        errors.append("Invalid pricing_contract_type; choose a supported Item 17 option")
    if not state.get("case_id"):
        errors.append("Missing core field: case_id")
    return {"errors": errors, "case_status": "failed" if errors else "running", "audit": [_audit("validated", errors=errors)]}


def _allocation_display(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {**row, "responsibility_type": RESPONSIBILITY_CLASS.get(row.get("party"), "unknown")}
        for row in rows
    ]


def preview_amounts(state: ContractState) -> dict[str, Any]:
    try:
        rows = _allocations(state.get("allocations", []))
        result = _amounts(state, rows)
    except (ValueError, KeyError, ArithmeticError) as exc:
        try:
            rows = _allocations(state.get("allocations", []))
            result = _unbalanced_amount_preview(state, rows, str(exc))
        except (ValueError, KeyError, ArithmeticError):
            result = {"preview_error": str(exc)}
    return {"amount_summary": result}


def confirm_allocations(state: ContractState) -> dict[str, Any]:
    while True:
        state = {**state, **preview_amounts(state)}
        response = interrupt({
            "type": "confirm_allocations", "contract_number": state["contract_number"],
            "work_category": state["work_category"], "current_amount": state["current_amount"],
            "allocations": _allocation_display(state.get("allocations", [])), "amount_summary": state.get("amount_summary"),
            "actions": ["confirm", "edit", "cancel"],
        })
        action = response.get("action")
        if action == "cancel":
            return {"case_status": "cancelled", "audit": [_audit("cancelled", at="confirm_allocations")]}
        if action == "edit":
            return {"allocations": response.get("allocations", state.get("allocations", [])), "current_amount": response.get("current_amount", state["current_amount"]), "route": "edit"}
        rows = _allocations(state.get("allocations", []))
        try:
            result = _amounts(state, rows)
            return {"amount_summary": result, "allocations": state.get("allocations", []), "route": "confirm", "audit": [_audit("allocations_confirmed")]}
        except (ValueError, KeyError, ArithmeticError) as exc:
            response = interrupt({"type": "allocation_mismatch", "error": str(exc), "contract_number": state["contract_number"], "work_category": state["work_category"], "current_amount": state["current_amount"], "allocations": _allocation_display(state.get("allocations", [])), "amount_summary": state.get("amount_summary"), "actions": ["edit", "cancel"]})
            if response.get("action") == "cancel":
                return {"case_status": "cancelled", "audit": [_audit("cancelled", at="allocation_mismatch")]}
            state = {**state, "allocations": response.get("allocations", state.get("allocations", []))}


def calculate_amounts(state: ContractState) -> dict[str, Any]:
    return {"amount_summary": _amounts(state, _allocations(state.get("allocations", []))), "audit": [_audit("amounts_calculated")]}


def assemble(state: ContractState) -> dict[str, Any]:
    case = CaseInput(
        contract_number=state["contract_number"], initiator=state["initiator"], site_code=state["site_code"],
        subcontractor=state["subcontractor"], work_category=state["work_category"],
        particulars={int(k): v for k, v in state.get("particulars_input", {}).items()},
        pricing_contract_type=next((value for value in PricingContractType if value.value == state.get("pricing_contract_type")), None),
    )
    result = assemble_particulars(case)
    warnings = list(state.get("extraction_warnings", []))
    if result.items[18] not in (None, ""):
        try:
            item_18 = Decimal(str(result.items[18]))
            if item_18 != Decimal(state["current_amount"]):
                warnings.append("Item 18 amount does not match current contract amount")
        except Exception:
            warnings.append("Item 18 amount could not be compared with current contract amount")
    user_values = {str(k): v for k, v in state.get("particulars_input", {}).items()}
    sources = {str(k): "user" for k in user_values}
    for field in state.get("document_fields", []):
        item = field.rsplit("_", 1)[1] if field.startswith("particulars.item_") else {
            "site_name": "1", "work_description": "9", "subcontractor_name": "13",
        }.get(field)
        if item:
            sources[item] = "user" if field in state.get("manually_edited_fields", []) else "document"
    if state.get("pricing_contract_type"):
        sources["17"] = "user"
    for k in DEFAULT_ITEMS:
        if str(k) not in user_values:
            sources[str(k)] = "default"
    for k in result.missing_items:
        sources[str(k)] = "blank"
    return {"particulars_values": {str(k): v for k, v in result.items.items()}, "particulars_sources": sources, "missing_items": list(result.missing_items), "warnings": warnings}


def render_markdown(state: ContractState) -> dict[str, Any]:
    summary = state["amount_summary"] or {}
    values = state.get("particulars_values", {})
    sources = state.get("particulars_sources", {})
    fields = {field.item: field for field in PARTICULARS_SCHEMA}
    rows = ["| Item | 項目 | 內容 | 來源 |", "|---:|---|---|---|"]
    missing = set(state.get("missing_items", []))
    source_labels = {"user": "用戶輸入", "default": "預設", "blank": "缺失", "document": "文件抽取"}
    for item in range(1, 38):
        value = values.get(str(item), "")
        source = source_labels.get(sources.get(str(item), "blank"), "缺失")
        rows.append(f"| {item} | {fields[item].name_zh} | {value if value is not None else ''} | {source} |")

    def fmt(value: Any) -> str:
        amount = Decimal(str(value))
        sign = "−" if amount < 0 else ""
        return f"{sign}HK${abs(amount):,.2f}"

    markdown = (
        f"# 分判商合約草稿（覆核稿）\n合約編號：{state['contract_number']}\n"
        f"地盤：{state['site_code']}｜分判商：{state['subcontractor']}｜類別：{state['work_category']}\n"
        f"本筆金額：{fmt(state['current_amount'])}（外部 {fmt(summary.get('current_external', '0'))}／內部 {fmt(summary.get('current_internal', '0'))}）\n"
        f"累計金額：{fmt(summary.get('cumulative_total', '0'))}｜>HK$50,000：{'是' if summary.get('exceeds_threshold') else '否'}\n\n"
        "## Particulars of Agreement\n" + "\n".join(rows) + "\n"
    )
    if missing:
        markdown += "\n## 缺失清單（線下補填）\n" + "\n".join(
            f"- Item {item} {fields[item].name_zh}" for item in sorted(missing)
        ) + "\n"
    version = state.get("draft_version", 0) + 1
    return {
        "draft_markdown": markdown,
        "draft_version": version,
        "audit": [_audit("draft_rendered", version=version)],
    }
def review_draft(state: ContractState) -> dict[str, Any]:
    response = interrupt({"type": "review_draft", "draft_markdown": state.get("draft_markdown"), "missing_items": state.get("missing_items", []), "warnings": state.get("warnings", []), "amount_summary": state.get("amount_summary"), "work_category": state.get("work_category"), "allocations": _allocation_display(state.get("allocations", [])), "actions": ["approve", "edit", "cancel"]})
    action = response.get("action")
    if action == "cancel":
        return {"case_status": "cancelled", "audit": [_audit("cancelled", at="review_draft")]}
    if action == "edit":
        edited_particulars = response.get("particulars_input", {})
        update = {"current_amount": response.get("current_amount", state["current_amount"]), "allocations": response.get("allocations", state.get("allocations", [])), "particulars_input": {**state.get("particulars_input", {}), **edited_particulars}, "route": "edit"}
        if "17" in edited_particulars:
            selected = edited_particulars["17"]
            valid_pricing = {option.value for option in PricingContractType}
            if selected not in valid_pricing and selected not in (None, ""):
                raise ValueError("Particulars Item 17 must be a supported pricing type or blank")
            update["pricing_contract_type"] = selected or None
        return update
    return {"route": "approve", "case_status": "completed", "audit": [_audit("draft_approved")]}


def push_mock_oa(state: ContractState, adapter: Any) -> dict[str, Any]:
    summary = state["amount_summary"] or {}
    payload = {
        "contract_number": state["contract_number"], "initiator": state["initiator"],
        **summary, "draft_markdown": state["draft_markdown"], "missing_items": state.get("missing_items", []),
        "pdf_filename": state.get("pdf_final_filename"), "pdf_sha256": state.get("pdf_sha256"),
    }
    oa_id = adapter.create_case(payload, f"{state['case_id']}:v{state['draft_version']}")
    return {"oa_case_id": oa_id, "oa_status": "pending", "oa_payload": payload, "case_status": "completed", "audit": [_audit("mock_oa_created", oa_case_id=oa_id)]}


def render_pdf(state: ContractState, renderer: Any, watermark: bool) -> dict[str, Any]:
    try:
        filename, digest, path = renderer(state, watermark)
        update = {"pdf_draft_filename" if watermark else "pdf_final_filename": filename}
        if not watermark:
            update["pdf_sha256"] = digest
        update["pdf_error"] = None
        if not watermark:
            update["case_status"] = "completed"
            update["route"] = "push"
        update["audit"] = [_audit("pdf_rendered", filename=filename, sha256=digest, watermark=watermark)]
        return update
    except Exception as exc:
        if watermark:
            return {"pdf_error": str(exc), "warnings": [f"Draft PDF unavailable: {exc}"], "audit": [_audit("pdf_draft_failed", error=str(exc))]}
        return {"pdf_error": str(exc), "case_status": "pdf_failed", "route": "pdf_error", "audit": [_audit("pdf_final_failed", error=str(exc))]}


def refresh_before_push(state: ContractState, adapter: Any) -> dict[str, Any]:
    fresh = adapter.list_history(state["contract_number"])
    current = state.get("history", [])
    if fresh == current:
        return {"route": "push", "refresh_changed": False, "audit": [_audit("history_refreshed", changed=False)]}
    updated = {**state, "history": fresh}
    summary = _amounts(updated, _allocations(state.get("allocations", [])))
    changed = summary != state.get("amount_summary")
    return {
        "history": fresh, "amount_summary": summary, "route": "review" if changed else "push",
        "case_status": "running" if changed else state.get("case_status", "running"),
        "refresh_changed": changed, "audit": [_audit("history_refreshed", changed=changed)],
    }


def route_validation(state: ContractState) -> str:
    return "end" if state.get("errors") else "preview"


def route_interrupt(state: ContractState) -> str:
    if state.get("case_status") == "cancelled": return "end"
    return "edit" if state.get("route") == "edit" else "calculate"


def route_review(state: ContractState) -> str:
    if state.get("case_status") == "cancelled": return "end"
    return "edit" if state.get("route") == "edit" else "approve"


def build_contract_graph(checkpointer=None, oa_adapter=None, extractor: Extractor | None = None, pdf_renderer=None):
    graph = StateGraph(ContractState)
    for name, node in (("validate_case", validate_case), ("preview_amounts", preview_amounts), ("confirm_allocations", confirm_allocations), ("calculate_amounts", calculate_amounts), ("assemble_particulars", assemble), ("render_markdown", render_markdown), ("review_draft", review_draft)):
        graph.add_node(name, node)
    if oa_adapter is not None:
        graph.add_node("push_mock_oa", lambda state: push_mock_oa(state, oa_adapter))
        graph.add_node("refresh_before_push", lambda state: refresh_before_push(state, oa_adapter))
    if pdf_renderer is not None:
        graph.add_node("render_pdf_draft", lambda state: render_pdf(state, pdf_renderer, True))
        graph.add_node("render_pdf_final", lambda state: render_pdf(state, pdf_renderer, False))
    if extractor is not None:
        graph.add_node("extract_documents", lambda state: extract_documents(state, extractor))
        graph.add_node("confirm_extraction", confirm_extraction)
        graph.add_node("apply_extraction", apply_extraction)
        graph.add_conditional_edges(START, lambda state: "extract" if state.get("documents") else "validate", {"extract": "extract_documents", "validate": "validate_case"})
        graph.add_edge("extract_documents", "confirm_extraction")
        graph.add_conditional_edges("confirm_extraction", lambda state: "end" if state.get("case_status") == "cancelled" else "apply", {"end": END, "apply": "apply_extraction"})
        graph.add_edge("apply_extraction", "validate_case")
    else:
        graph.add_edge(START, "validate_case")
    graph.add_conditional_edges("validate_case", route_validation, {"end": END, "preview": "preview_amounts"})
    graph.add_edge("preview_amounts", "confirm_allocations")
    graph.add_conditional_edges("confirm_allocations", route_interrupt, {"end": END, "edit": "preview_amounts", "calculate": "calculate_amounts"})
    graph.add_edge("calculate_amounts", "assemble_particulars")
    graph.add_edge("assemble_particulars", "render_markdown")
    graph.add_edge("render_markdown", "render_pdf_draft" if pdf_renderer is not None else "review_draft")
    if pdf_renderer is not None:
        graph.add_edge("render_pdf_draft", "review_draft")
    review_routes = {"end": END, "edit": "preview_amounts"}
    if oa_adapter is not None:
        review_routes["approve"] = "refresh_before_push"
        graph.add_edge("push_mock_oa", END)
        refresh_routes = {"review": "render_markdown", "push": "render_pdf_final" if pdf_renderer is not None else "push_mock_oa"}
        graph.add_conditional_edges("refresh_before_push", lambda state: "review" if state.get("route") == "review" else "push", refresh_routes)
        if pdf_renderer is not None:
            graph.add_conditional_edges("render_pdf_final", lambda state: "end" if state.get("route") == "pdf_error" else "push", {"end": END, "push": "push_mock_oa"})
    else:
        review_routes["approve"] = END
    graph.add_conditional_edges("review_draft", route_review, review_routes)
    return graph.compile(checkpointer=checkpointer)



