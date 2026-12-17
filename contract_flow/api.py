"""Minimal development API for contract workflow and Mock OA."""

import os
import sqlite3
import uuid
import json
import re
from decimal import Decimal
from datetime import date
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from .graph import build_contract_graph
from .mock_oa import MockOAAdapter
from .extraction import Extractor, MockExtractor, OpenAIExtractor, extract_text_document, MAX_DOCUMENTS, MAX_FILE_BYTES, MAX_TOTAL_BYTES
from .pdf_renderer import render_contract_pdf
from .synthetic_samples import load_sample_documents, ground_truth
from .chat_intent import ChatIntentParser, IntentValidationError, STEPS, unclear_result, validate_intent_result



class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AllocationInput(StrictModel):
    party: str
    amount: str


class CreateCaseInput(StrictModel):
    initiator: str
    contract_number: str
    site_code: str
    subcontractor: str
    work_category: str
    current_amount: str
    allocations: list[AllocationInput]
    particulars_input: dict[str, Any] = Field(default_factory=dict)
    pricing_contract_type: str | None = None


class ResumeInput(StrictModel):
    initiator: str
    action: Literal["approve", "confirm", "edit", "cancel", "retry_pdf", "accept", "continue"]
    allocations: list[AllocationInput] | None = None
    current_amount: str | None = None
    particulars_input: dict[str, Any] | None = None
    decisions: list["ExtractionDecision"] | None = None


class ExtractionDecision(StrictModel):
    candidate_id: str
    action: Literal["accept", "edit", "reject"]
    edited_value: Any = None

    @model_validator(mode="after")
    def require_edited_value(self):
        if self.action == "edit" and self.edited_value is None:
            raise ValueError("edited_value is required when action=edit")
        return self


class DecisionInput(StrictModel):
    decision: Literal["approved", "returned", "cancelled"]


class ChatIntentInput(StrictModel):
    initiator: str
    case_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)
    current_step: Literal[
        "opening", "confirm_extraction", "confirm_allocations", "allocation_mismatch",
        "review_draft", "result", "pdf_failed", "cancelled", "failed",
    ]
    case_summary: dict[str, Any] = Field(default_factory=dict)


def create_app(database: str | Path | None = None, business_users: set[str] | None = None, enable_mock_decisions: bool | None = None, extractor: Extractor | None = None, pdf_renderer_adapter=None, pdf_output_dir: str | Path | None = None, oa_database: str | Path | None = None, intent_parser: Any | None = None) -> FastAPI:
    checkpoint_path = Path(database or os.getenv("CONTRACT_CHECKPOINT_DB", "data/contract_checkpoint.sqlite"))
    oa_path = Path(oa_database or database or os.getenv("CONTRACT_MOCK_OA_DB", "data/mock_oa.sqlite"))
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    oa_path.parent.mkdir(parents=True, exist_ok=True)
    allowed_users = business_users if business_users is not None else {
        name.strip() for name in os.getenv("CONTRACT_DEPT_INITIATORS", "").split(",") if name.strip()
    }
    decisions_enabled = (os.getenv("ENABLE_MOCK_OA_DECISIONS", "false").lower() == "true") if enable_mock_decisions is None else enable_mock_decisions
    oa = MockOAAdapter(oa_path)
    active_extractor = extractor or (OpenAIExtractor() if os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_MODEL") else MockExtractor())
    connection = sqlite3.connect(str(checkpoint_path), check_same_thread=False)
    checkpointer = SqliteSaver(connection)
    checkpointer.setup()
    template_path = os.getenv("CONTRACT_TEMPLATE_PDF")
    output_dir = Path(pdf_output_dir or os.getenv("CONTRACT_PDF_OUTPUT_DIR", "generated_pdfs"))
    pdf_renderer = pdf_renderer_adapter
    if pdf_renderer is None and template_path:
        pdf_renderer = lambda state, watermark: render_contract_pdf(state, template_path, output_dir, watermark=watermark)
    graph = build_contract_graph(checkpointer=checkpointer, oa_adapter=oa, extractor=active_extractor, pdf_renderer=pdf_renderer)
    app = FastAPI(title="HK Contract Agent Stage 2B")
    app.state.graph = graph
    app.state.oa = oa
    app.state.checkpointer = checkpointer
    app.state.extractor = active_extractor
    app.state.pdf_renderer = pdf_renderer
    app.state.allowed_initiators = allowed_users
    app.state.mock_decisions_enabled = decisions_enabled
    app.state.runtime_mode = "openai" if isinstance(active_extractor, OpenAIExtractor) else "mock"
    app.state.intent_parser = intent_parser or (
        ChatIntentParser(active_extractor.client, active_extractor.model)
        if isinstance(active_extractor, OpenAIExtractor) else None
    )
    app.state.pdf_output_dir = output_dir
    if not hasattr(app.state, "database_connections"):
        app.state.database_connections = []
    app.state.database_connections.append(connection)

    @app.get("/")
    def demo_ui():
        return FileResponse(Path(__file__).with_name("static") / "index.html", media_type="text/html")

    @app.get("/chat")
    def chatbot_ui():
        return FileResponse(Path(__file__).with_name("static") / "chat.html", media_type="text/html")

    @app.post("/api/contract-cases")
    def create_contract_case(body: CreateCaseInput):
        data = body.model_dump()
        initiator = data["initiator"]
        if initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized for business contracts")
        case_id = str(uuid.uuid4())
        contract_number = data["contract_number"]
        state = {
            **data, "allocations": [item.model_dump() for item in body.allocations], "case_id": case_id,
            "history": oa.list_history(contract_number),
            "audit": [], "warnings": [], "errors": [], "draft_version": 0,
            "case_status": "running", "oa_case_id": None, "oa_status": None,
        }
        config = {"configurable": {"thread_id": case_id}}
        result = graph.invoke(state, config)
        return {"case_id": case_id, **_public_result(result)}

    @app.post("/api/contract-cases/documents")
    async def create_case_with_documents(
        initiator: str = Form(...), contract_number: str = Form(...), site_code: str = Form(...),
        subcontractor: str = Form(...), work_category: str = Form(...), current_amount: str = Form(...),
        allocations_json: str = Form(...), particulars_json: str = Form("{}"),
        pricing_contract_type: str | None = Form(None), documents: list[UploadFile] = File(...),
    ):
        import json
        if initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized for business contracts")
        try:
            if len(documents) > MAX_DOCUMENTS:
                raise HTTPException(status_code=413, detail="At most 10 documents may be uploaded")
            allocations = json.loads(allocations_json)
            particulars_input = json.loads(particulars_json)
            parsed_documents = []
            total_bytes = 0
            for upload in documents:
                content = await upload.read(MAX_FILE_BYTES + 1)
                if len(content) > MAX_FILE_BYTES:
                    raise HTTPException(status_code=413, detail="A document exceeds 10 MiB")
                total_bytes += len(content)
                if total_bytes > MAX_TOTAL_BYTES:
                    raise HTTPException(status_code=413, detail="Total document upload exceeds 30 MiB")
                parsed_documents.append(extract_text_document(upload.filename or "document", content, doc_id=str(uuid.uuid4())))
        except HTTPException:
            raise
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        case_id = str(uuid.uuid4())
        state = {
            "case_id": case_id, "initiator": initiator, "contract_number": contract_number,
            "site_code": site_code, "subcontractor": subcontractor, "work_category": work_category,
            "pricing_contract_type": pricing_contract_type, "current_amount": current_amount,
            "allocations": allocations, "particulars_input": particulars_input,
            "history": oa.list_history(contract_number), "documents": parsed_documents,
            "audit": [], "warnings": [], "errors": [], "draft_version": 0,
            "case_status": "running", "oa_case_id": None, "oa_status": None,
        }
        result = graph.invoke(state, {"configurable": {"thread_id": case_id}})
        return {"case_id": case_id, **_public_result(result)}

    @app.get("/api/initiators")
    def list_initiators():
        # Return names only; no configuration, keys, or role metadata.
        return {"initiators": sorted(allowed_users)}

    @app.get("/api/demo-config")
    def demo_config(initiator: str):
        if initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized")
        return {"mock_oa_decisions_enabled": decisions_enabled, "runtime_mode": app.state.runtime_mode}

    @app.post("/api/chat-intent")
    def parse_chat_intent(body: ChatIntentInput):
        if body.initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized")
        if len(json.dumps(body.case_summary, ensure_ascii=False, default=str)) > 12000:
            raise HTTPException(status_code=413, detail="case_summary exceeds 12 KiB")
        if body.case_id:
            snapshot = graph.get_state({"configurable": {"thread_id": body.case_id}})
            if snapshot.values == {}:
                raise HTTPException(status_code=404, detail="contract case not found")
            if snapshot.values.get("initiator") != body.initiator:
                raise HTTPException(status_code=403, detail="initiator is not authorized for this case")
        elif body.current_step != "opening":
            raise HTTPException(status_code=400, detail="case_id is required after the opening step")
        parser = app.state.intent_parser
        if parser is None:
            return unclear_result("目前是 Mock／無模型模式，聊天理解暫不可用；請使用頁面上的結構化按鈕。")
        try:
            parsed = parser.parse(message=body.message, current_step=body.current_step, case_summary=body.case_summary)
        except IntentValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception:
            return unclear_result("我暫時無法理解這句話，請改用頁面上的結構化按鈕。")
        try:
            return validate_intent_result(parsed, body.current_step, body.case_summary)
        except IntentValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/contract-cases/synthetic-sample")
    def load_synthetic_sample(initiator: str = Form(...), scenario: Literal["main", "deduction"] = Form("main")):
        if initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized for business contracts")
        documents = load_sample_documents(scenario)
        sample_extractor = active_extractor if extractor is not None or isinstance(active_extractor, OpenAIExtractor) else MockExtractor(ground_truth(scenario, documents))
        sample_graph = build_contract_graph(checkpointer=checkpointer, oa_adapter=oa, extractor=sample_extractor, pdf_renderer=pdf_renderer)
        number = "H123B0007"
        state = {
            "case_id": str(uuid.uuid4()), "initiator": initiator, "contract_number": number,
            "site_code": "H123", "subcontractor": "明輝勞務有限公司", "work_category": "B",
            "current_amount": "0", "allocations": [], "particulars_input": {},
            "history": oa.list_history(number), "documents": documents, "sample_scenario": scenario,
            "audit": [], "warnings": [], "errors": [], "draft_version": 0,
            "case_status": "running", "oa_case_id": None, "oa_status": None,
        }
        result = sample_graph.invoke(state, {"configurable": {"thread_id": state["case_id"]}})
        return {"case_id": state["case_id"], "scenario": scenario, **_public_result(result)}

    @app.get("/api/contract-cases/{case_id}/extraction-report")
    def extraction_report(case_id: str, initiator: str, scenario: Literal["main", "deduction"] | None = None):
        snapshot = graph.get_state({"configurable": {"thread_id": case_id}})
        if snapshot.values == {}:
            raise HTTPException(status_code=404, detail="contract case not found")
        if initiator not in allowed_users or initiator != snapshot.values.get("initiator"):
            raise HTTPException(status_code=403, detail="initiator is not authorized for this case")
        scenario_name = scenario or snapshot.values.get("sample_scenario")
        if scenario_name not in {"main", "deduction"}:
            raise HTTPException(status_code=422, detail="scenario must be main or deduction")
        expected_candidates = ground_truth(scenario_name)
        expected: dict[str, list[Any]] = {}
        for item in expected_candidates:
            expected.setdefault(item.field_key, []).append(item.value)
        actual: dict[str, list[Any]] = {}
        for item in snapshot.values.get("extraction_candidates", []):
            actual.setdefault(item["field_key"], []).append(item["value"])
        hits, missed, wrong = [], [], []
        for field_key, expected_values in expected.items():
            expected_keys = {_comparison_key(field_key, value) for value in expected_values}
            actual_values = actual.get(field_key, [])
            if not actual_values:
                missed.append({"field_key": field_key, "expected": expected_values})
                continue
            matching = [value for value in actual_values if _comparison_key(field_key, value) in expected_keys]
            if matching:
                hits.append({"field_key": field_key, "values": matching})
            for value in actual_values:
                if _comparison_key(field_key, value) not in expected_keys:
                    wrong.append({"field_key": field_key, "actual": value, "expected": expected_values})
        for field_key, values in actual.items():
            if field_key not in expected:
                wrong.extend({"field_key": field_key, "actual": value, "expected": []} for value in values)
        discarded = snapshot.values.get("discarded_candidates", [])
        return {
            "scenario": scenario_name, "compared_before_confirmation": True,
            "hits": hits, "missed": missed, "wrong_values": wrong,
            "discarded": discarded,
            "fabricated_evidence_discard_count": sum("evidence quote" in str(item.get("reason", "")).lower() for item in discarded),
        }

    @app.post("/api/contract-cases/{case_id}/resume")
    def resume_contract_case(case_id: str, body: ResumeInput):
        config = {"configurable": {"thread_id": case_id}}
        snapshot = graph.get_state(config)
        if snapshot.values == {}:
            raise HTTPException(status_code=404, detail="contract case not found")
        if body.initiator not in allowed_users or body.initiator != snapshot.values.get("initiator"):
            raise HTTPException(status_code=403, detail="initiator is not authorized for this case")
        if snapshot.values.get("case_status") in {"completed", "cancelled", "failed"}:
            raise HTTPException(status_code=409, detail="contract case is no longer resumable")
        if snapshot.values.get("case_status") == "pdf_failed":
            if body.action != "retry_pdf":
                raise HTTPException(status_code=409, detail="PDF render failed; use action retry_pdf")
            result = graph.invoke(Command(goto="render_pdf_final"), config)
            return {"case_id": case_id, **_public_result(result)}
        if body.decisions is not None:
            available_ids = {
                candidate["candidate_id"] for candidate in snapshot.values.get("extraction_candidates", [])
            }
            supplied_ids = [decision.candidate_id for decision in body.decisions]
            if len(supplied_ids) != len(set(supplied_ids)):
                raise HTTPException(status_code=422, detail="duplicate candidate_id in decisions")
            unknown = set(supplied_ids) - available_ids
            if unknown:
                raise HTTPException(status_code=422, detail=f"unknown candidate_id: {sorted(unknown)[0]}")
        resume = body.model_dump(exclude={"initiator"}, exclude_none=True)
        if "allocations" in resume:
            resume["allocations"] = [item.model_dump() for item in body.allocations or []]
        try:
            result = graph.invoke(Command(resume=resume), config)
        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"case_id": case_id, **_public_result(result)}

    @app.get("/api/contract-cases/{case_id}")
    def get_contract_case(case_id: str, initiator: str):
        config = {"configurable": {"thread_id": case_id}}
        snapshot = graph.get_state(config)
        if snapshot.values == {}:
            raise HTTPException(status_code=404, detail="contract case not found")
        if initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized")
        result = _public_result(snapshot.values)
        oa_id = snapshot.values.get("oa_case_id")
        if oa_id:
            result["oa_status"] = oa.get_status(oa_id)
        return {"case_id": case_id, **result}

    @app.get("/api/contract-cases/{case_id}/pdf")
    def download_contract_pdf(case_id: str, initiator: str, version: Literal["draft", "final"] = "final"):
        snapshot = graph.get_state({"configurable": {"thread_id": case_id}})
        if snapshot.values == {}:
            raise HTTPException(status_code=404, detail="contract case not found")
        if initiator not in allowed_users:
            raise HTTPException(status_code=403, detail="initiator is not authorized")
        filename = snapshot.values.get("pdf_draft_filename" if version == "draft" else "pdf_final_filename")
        if not filename:
            raise HTTPException(status_code=404, detail="final PDF is not available")
        path = (output_dir / Path(filename).name).resolve()
        if not path.is_relative_to(output_dir.resolve()) or not path.is_file():
            raise HTTPException(status_code=404, detail="final PDF is not available")
        return FileResponse(path, media_type="application/pdf", filename=path.name)

    if decisions_enabled:
      @app.post("/api/mock-oa/{oa_case_id}/decision")
      def decide_mock_oa(oa_case_id: str, body: DecisionInput):
        try:
            if oa.get_status(oa_case_id) != "pending":
                raise HTTPException(status_code=409, detail="Mock OA decision has already been made")
            oa.simulate_decision(oa_case_id, body.decision)
            return {"oa_case_id": oa_case_id, "status": oa.get_status(oa_case_id)}
        except HTTPException:
            raise
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return app


def _public_result(state: dict[str, Any]) -> dict[str, Any]:
    interrupts = state.get("__interrupt__", [])
    return {
        "interrupt": interrupts[0].value if interrupts else None,
        "case_status": state.get("case_status"), "draft_markdown": state.get("draft_markdown"),
        "missing_items": state.get("missing_items", []), "amount_summary": state.get("amount_summary"),
        "oa_case_id": state.get("oa_case_id"), "oa_status": state.get("oa_status"),
        "errors": state.get("errors", []), "warnings": state.get("warnings", []),
        "allocations": state.get("allocations", []), "current_amount": state.get("current_amount"),
        "particulars_input": state.get("particulars_input", {}),
        "pdf_draft_filename": state.get("pdf_draft_filename"), "pdf_final_filename": state.get("pdf_final_filename"),
        "pdf_sha256": state.get("pdf_sha256"), "pdf_error": state.get("pdf_error"),
    }


def _comparison_key(field_key: str, value: Any) -> str:
    if field_key == "current_amount" or field_key == "allocations" or field_key == "particulars.item_18":
        if field_key == "allocations":
            normalized = sorted((row["party"], format(Decimal(str(row["amount"])).normalize(), "f")) for row in value)
            return json.dumps(normalized, ensure_ascii=False)
        return format(Decimal(str(value)).normalize(), "f")
    if field_key.startswith("particulars.item_") and field_key.rsplit("_", 1)[1] in {"6", "7", "22", "32", "33", "34"}:
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError:
            return re.sub(r"\s+", " ", str(value)).strip()
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    return re.sub(r"\s+", " ", str(value)).strip()


app = create_app()
