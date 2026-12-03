"""LangGraph document-analysis pipeline.

    START → classify ─┬─► summarize ───┐
                      ├─► extract ─────┤
                      ├─► assess_risk ─┼─► finalize → END
                      └─► detect_pii ──┘
"""

import logging
import operator
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field, create_model

from app.config import settings
from app.intelligence import prompts, risk_rules
from app.intelligence.learning import format_correction_hints
from app.intelligence.schemas import (
    DOC_TYPES,
    Classification,
    CustomField,
    RiskAssessment,
    SectionSummary,
    Summary,
    schema_for,
)
from app.services import llm

log = logging.getLogger(__name__)

# Claude reads ~4 characters per token and has a 1M-token context, so most documents go in whole.
# Longer ones are summarised map-reduce style and extraction/risk read the first part (with a warning).
CLASSIFY_CHARS = 12_000
SECTION_CHARS = 120_000
MAX_SECTIONS = 12
SINGLE_PASS_CHARS = 300_000
EXTRACT_CHARS = 300_000
RISK_CHARS = 300_000


class AnalysisState(TypedDict, total=False):
    document_id: str
    filename: str
    text: str
    tables: list[dict]
    classification: dict
    doc_type: str
    summary: dict
    extracted: dict
    llm_risks: list[dict]
    pii: list[dict]
    risks: list[dict]
    risk_score: float
    risk_level: str
    custom_types: list[dict]  # user-defined document types [{key, name, description, keywords, fields}]
    hints: dict[str, str]  # doc_type -> guidance built from reviewers' past corrections
    errors: Annotated[list[str], operator.add]


# --------------------------------------------------------------------------- learning context
def load_learning_context(db) -> tuple[list[dict], dict[str, str]]:
    from sqlalchemy import select

    from app.models import Correction, DocumentType

    types = [{"key": t.key, "name": t.name, "description": t.description, "keywords": t.keywords, "fields": t.fields}
             for t in db.scalars(select(DocumentType).where(DocumentType.enabled.is_(True)))]
    rows = db.scalars(select(Correction).order_by(Correction.created_at.desc()).limit(200)).all()
    hints = format_correction_hints([{"doc_type": r.doc_type, "field": r.field, "old_value": r.old_value, "new_value": r.new_value} for r in rows])
    return types, hints


def classification_schema(custom_keys: list[str]) -> type[BaseModel]:
    if not custom_keys:
        return Classification
    allowed = tuple(DOC_TYPES[:-1]) + tuple(custom_keys) + ("other",)
    return create_model("Classification", __base__=Classification, doc_type=(Literal[allowed], ...))  # type: ignore[valid-type]


def _sections(text: str) -> list[str]:
    parts = [text[i : i + SECTION_CHARS] for i in range(0, len(text), SECTION_CHARS)]
    if len(parts) <= MAX_SECTIONS:
        return parts
    # Evenly sample sections across very long documents
    step = len(parts) / MAX_SECTIONS
    return [parts[int(i * step)] for i in range(MAX_SECTIONS)]


# --------------------------------------------------------------------------- nodes
def classify(state: AnalysisState, config: RunnableConfig) -> dict:
    head = state["text"][:CLASSIFY_CHARS]
    custom = state.get("custom_types") or []
    system = prompts.CLASSIFY_SYSTEM
    if custom:
        system += "\nIn addition to the standard types, these organisation-specific types exist; prefer them when they fit:\n" + "\n".join(
            f"- {t['key']}: {t['name']}. {t.get('description', '')} Keywords: {', '.join(t.get('keywords') or [])}" for t in custom
        )
    try:
        c = llm.invoke_structured(
            system, f"Filename: {state['filename']}\n\n<document_start>\n{head}\n</document_start>",
            classification_schema([t["key"] for t in custom]), config, effort=settings.claude_effort_fast, name="classify",
        )
        return {"classification": c.model_dump(), "doc_type": c.doc_type}
    except Exception as exc:  # noqa: BLE001
        log.exception("classify failed")
        return {"classification": {}, "doc_type": "other", "errors": [f"classify: {exc}"]}


def summarize(state: AnalysisState, config: RunnableConfig) -> dict:
    text = state["text"]
    try:
        if len(text) <= SINGLE_PASS_CHARS:
            source = text
        else:  # map-reduce for long documents
            partials = []
            for i, section in enumerate(_sections(text), start=1):
                s = llm.invoke_structured(
                    prompts.SECTION_SUMMARY_SYSTEM, f"<section index=\"{i}\">\n{section}\n</section>", SectionSummary, config,
                    effort=settings.claude_effort_fast, name="section-summary",
                )
                partials.append(f"Section {i}: {s.summary}\n- " + "\n- ".join(s.key_points))
            source = "\n\n".join(partials)
        summary = llm.invoke_structured(
            prompts.SUMMARY_SYSTEM,
            f"Document type: {state.get('doc_type', 'other')}\nFilename: {state['filename']}\n\n<document>\n{source}\n</document>",
            Summary,
            config,
            name="summarize",
        )
        return {"summary": summary.model_dump()}
    except Exception as exc:  # noqa: BLE001
        log.exception("summarize failed")
        return {"summary": {}, "errors": [f"summarize: {exc}"]}


def extract(state: AnalysisState, config: RunnableConfig) -> dict:
    doc_type = state.get("doc_type")
    custom = {t["key"]: t for t in state.get("custom_types") or []}
    if doc_type in custom:
        schema = build_custom_schema([CustomField(**f) for f in custom[doc_type]["fields"]])
        schema_name = custom[doc_type]["name"]
    else:
        schema = schema_for(doc_type)
        schema_name = schema.__name__
    system = prompts.EXTRACT_SYSTEM
    if hint := (state.get("hints") or {}).get(doc_type or ""):
        system += "\n\n" + hint
    tables_md = "\n\n".join(t.get("markdown", "") for t in (state.get("tables") or [])[:5] if t.get("markdown"))
    body = f"<document>\n{state['text'][:EXTRACT_CHARS]}\n</document>"
    if tables_md:
        body += f"\n\n<tables>\n{tables_md[:40000]}\n</tables>"
    notes = [f"extract: read the first {EXTRACT_CHARS:,} of {len(state['text']):,} characters"] if len(state["text"]) > EXTRACT_CHARS else []
    try:
        data = llm.invoke_structured(system, body, schema, config, name="extract")
        return {"extracted": {"schema": schema_name, "data": data.model_dump()}, "errors": notes}
    except Exception as exc:  # noqa: BLE001
        log.exception("extract failed")
        return {"extracted": {}, "errors": [f"extract: {exc}"]}


def assess_risk(state: AnalysisState, config: RunnableConfig) -> dict:
    try:
        r = llm.invoke_structured(
            prompts.RISK_SYSTEM,
            f"Document type: {state.get('doc_type', 'other')}\n\n<document>\n{state['text'][:RISK_CHARS]}\n</document>",
            RiskAssessment,
            config,
            name="assess-risk",
        )
        findings = [{"source": "llm", **f.model_dump()} for f in r.findings]
        return {"llm_risks": findings}
    except Exception as exc:  # noqa: BLE001
        log.exception("risk assessment failed")
        return {"llm_risks": [], "errors": [f"risk: {exc}"]}


def detect_pii(state: AnalysisState) -> dict:
    from app.security.pii import detect_pii as presidio

    return {"pii": presidio(state["text"])}


def finalize(state: AnalysisState) -> dict:
    findings = (
        risk_rules.run_rules(state["text"], state.get("doc_type"))
        + state.get("llm_risks", [])
        + risk_rules.pii_findings(state.get("pii", []))
    )
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda f: order.get(f.get("severity", "low"), 4))
    value, level = risk_rules.score(findings)
    return {"risks": findings, "risk_score": value, "risk_level": level}


def build_graph():
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(AnalysisState)
    g.add_node("classify", classify)
    g.add_node("summarize", summarize)
    g.add_node("extract", extract)
    g.add_node("assess_risk", assess_risk)
    g.add_node("detect_pii", detect_pii)
    g.add_node("finalize", finalize)
    g.add_edge(START, "classify")
    for node in ("summarize", "extract", "assess_risk", "detect_pii"):
        g.add_edge("classify", node)
    g.add_edge(["summarize", "extract", "assess_risk", "detect_pii"], "finalize")
    g.add_edge("finalize", END)
    return g.compile()


_graph = None


def run_analysis(document_id: str, filename: str, text: str, tables: list[dict] | None, user_id: str | None = None,
                 custom_types: list[dict] | None = None, hints: dict[str, str] | None = None) -> AnalysisState:
    global _graph
    if _graph is None:
        _graph = build_graph()
    config: dict[str, Any] = llm.start_trace("document-analysis", user_id=user_id, metadata={"document_id": document_id})
    return _graph.invoke(
        {"document_id": document_id, "filename": filename, "text": text, "tables": tables or [], "errors": [],
         "custom_types": custom_types or [], "hints": hints or {}},
        config=config,
    )


# --------------------------------------------------------------------------- custom extraction
_TYPE_MAP: dict[str, Any] = {"string": str, "number": float, "date": str, "boolean": bool, "list": list[str]}


def build_custom_schema(fields: list[CustomField]) -> type[BaseModel]:
    spec = {
        f.name: (_TYPE_MAP[f.type] | None, Field(default=None, description=f.description or f.name)) for f in fields
    }
    return create_model("CustomExtraction", **spec)  # type: ignore[call-overload]


def extract_custom(text: str, fields: list[CustomField], instructions: str = "", user_id: str | None = None) -> dict:
    schema = build_custom_schema(fields)
    system = prompts.EXTRACT_SYSTEM + (f"\nAdditional instructions: {instructions}" if instructions else "")
    data = llm.invoke_structured(
        system, f"<document>\n{text[:EXTRACT_CHARS]}\n</document>", schema, llm.start_trace("custom-extraction", user_id=user_id),
        name="custom-extraction",
    )
    return data.model_dump()
