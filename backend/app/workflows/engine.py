"""Workflow automation engine, orchestrated with LangGraph; external steps delegated to n8n webhooks.

    START → match_rules → execute_actions → END
"""

import logging
from datetime import UTC, datetime
from typing import TypedDict

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document, WorkflowRule, WorkflowRun
from app.workflows.conditions import DEFAULT_RULES, document_context, rule_matches

log = logging.getLogger(__name__)


class WorkflowState(TypedDict, total=False):
    document_id: str
    event: str
    rule_ids: list[str] | None
    context: dict
    matched: list[dict]
    runs: list[dict]


def _event_payload(doc: Document, event: str, rule_name: str) -> dict:
    ctx = document_context(doc)
    return {
        "event": event,
        "rule": rule_name,
        "timestamp": datetime.now(UTC).isoformat(),
        "document": {k: ctx[k] for k in ("id", "filename", "doc_type", "risk_level", "risk_score", "review_status", "tags", "pii_types", "risk_categories")}
        | {"summary": (doc.summary or {}).get("executive_summary"), "extracted": (doc.extracted or {}).get("data")},
    }


def _execute_action(db: Session, doc: Document, action: dict, event: str, rule_name: str) -> dict:
    kind, params = action.get("type"), action.get("params") or {}
    if kind == "add_tag":
        tag = str(params.get("tag", "")).strip()
        if tag and tag not in (doc.tags or []):
            doc.tags = [*(doc.tags or []), tag]
        return {"action": kind, "ok": True, "tag": tag}
    if kind == "set_review_status":
        doc.review_status = params.get("status", "needs_review")
        return {"action": kind, "ok": True, "status": doc.review_status}
    if kind in ("webhook_n8n", "webhook"):
        url = f"{settings.n8n_webhook_base_url.rstrip('/')}/{params.get('path', 'docintel-events').lstrip('/')}" if kind == "webhook_n8n" else params["url"]
        try:
            r = httpx.post(url, json=_event_payload(doc, event, rule_name), timeout=15)
            return {"action": kind, "ok": r.is_success, "url": url, "status_code": r.status_code}
        except httpx.HTTPError as exc:
            return {"action": kind, "ok": False, "url": url, "error": str(exc)}
    if kind == "redact_pii":
        from app.security.pii import redact
        from app.services import storage

        key = f"redacted/{doc.id}.txt"
        storage.put_object(key, redact(doc.text or "").encode("utf-8"), "text/plain")
        doc.file_metadata = {**(doc.file_metadata or {}), "redacted_key": key}
        return {"action": kind, "ok": True, "key": key}
    if kind == "custom_extraction":
        from app.intelligence.analysis_graph import extract_custom
        from app.intelligence.schemas import CustomField

        fields = [CustomField(**f) for f in params.get("fields", [])]
        data = extract_custom(doc.text or "", fields, params.get("instructions", ""))
        doc.extracted = {**(doc.extracted or {}), "custom": data}
        return {"action": kind, "ok": True, "fields": list(data)}
    if kind == "request_approval":
        from app.api.approvals import create_approval
        from app.workflows.approvals import ApprovalError

        try:
            a = create_approval(db, doc, params.get("chain") or "analyst,admin", f"rule:{rule_name}",
                                int(params["due_hours"]) if params.get("due_hours") else 48, note=f"Requested by workflow rule '{rule_name}'")
            return {"action": kind, "ok": True, "approval_id": a.id}
        except ApprovalError as exc:
            return {"action": kind, "ok": "pending" in str(exc), "note": str(exc)}  # an existing pending approval is fine
    if kind == "notify":
        from app.services.notify import doc_url, send

        values = _template_values(doc, rule_name)
        message = str(params.get("message") or "{filename} matched rule '{rule}' (risk: {risk_level}).").format_map(values)
        result = send(params.get("channel", "slack"), f"DocIntel · {rule_name}", message, doc_url(doc.id),
                      {"Type": values["doc_type"], "Risk": values["risk_level"]})
        return {"action": kind, **result}
    if kind == "export_webhook":
        from app.services.ingestion import IngestionError, assert_public_url

        url = str(params.get("url", ""))
        try:
            if not url.startswith("https://"):
                raise IngestionError("export URL must use https")
            assert_public_url(url)
        except IngestionError as exc:
            return {"action": kind, "ok": False, "error": str(exc)}
        payload = _event_payload(doc, event, rule_name) | {"extracted": doc.extracted, "tables": doc.tables}
        headers = {"Authorization": params["auth_header"]} if params.get("auth_header") else {}
        try:
            r = httpx.post(url, json=payload, headers=headers, timeout=20)
            return {"action": kind, "ok": r.is_success, "status_code": r.status_code}
        except httpx.HTTPError as exc:
            return {"action": kind, "ok": False, "error": str(exc)}
    return {"action": kind, "ok": False, "error": "unknown action"}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _template_values(doc: Document, rule_name: str) -> _SafeDict:
    data = (doc.extracted or {}).get("data") or {}
    return _SafeDict(filename=doc.filename, doc_type=doc.doc_type or "document", risk_level=doc.risk_level or "unknown",
                     risk_score=round(doc.risk_score or 0), rule=rule_name, review_status=doc.review_status,
                     vendor=data.get("vendor_name") or "", total=data.get("total") or "")


def build_graph(db: Session):
    from langgraph.graph import END, START, StateGraph

    def match_rules(state: WorkflowState) -> dict:
        doc = db.get(Document, state["document_id"])
        q = select(WorkflowRule).where(WorkflowRule.enabled.is_(True))
        if state.get("rule_ids"):
            q = select(WorkflowRule).where(WorkflowRule.id.in_(state["rule_ids"]))
        else:
            q = q.where(WorkflowRule.trigger == state["event"])
        ctx = document_context(doc)
        matched = []
        for rule in db.scalars(q):
            forced = bool(state.get("rule_ids"))
            if forced or rule_matches(rule.conditions, ctx, rule.match):
                matched.append({"id": rule.id, "name": rule.name, "actions": rule.actions})
        return {"context": ctx, "matched": matched}

    def execute_actions(state: WorkflowState) -> dict:
        doc = db.get(Document, state["document_id"])
        runs = []
        for rule in state["matched"]:
            results = []
            for action in rule["actions"]:
                try:
                    results.append(_execute_action(db, doc, action, state["event"], rule["name"]))
                except Exception as exc:  # noqa: BLE001
                    log.exception("workflow action failed")
                    results.append({"action": action.get("type"), "ok": False, "error": str(exc)})
            status = "success" if all(r["ok"] for r in results) else "failed"
            run = WorkflowRun(rule_id=rule["id"], rule_name=rule["name"], document_id=doc.id, status=status, results=results)
            db.add(run)
            runs.append({"rule": rule["name"], "status": status, "results": results})
        db.commit()
        return {"runs": runs}

    g = StateGraph(WorkflowState)
    g.add_node("match_rules", match_rules)
    g.add_node("execute_actions", execute_actions)
    g.add_edge(START, "match_rules")
    g.add_conditional_edges("match_rules", lambda s: "execute_actions" if s["matched"] else END)
    g.add_edge("execute_actions", END)
    return g.compile()


def run_workflows(db: Session, document_id: str, event: str = "document.analyzed", rule_ids: list[str] | None = None) -> list[dict]:
    result = build_graph(db).invoke({"document_id": document_id, "event": event, "rule_ids": rule_ids})
    return result.get("runs", [])


def seed_default_rules(db: Session) -> None:
    if db.scalar(select(WorkflowRule.id).limit(1)):
        return
    for r in DEFAULT_RULES:
        db.add(WorkflowRule(**r, trigger="document.analyzed", created_by="system"))
    db.commit()
