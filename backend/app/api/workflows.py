"""Workflow automation: rule CRUD, manual runs, run history, n8n callbacks."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import record
from app.db import get_db
from app.models import Document, WorkflowRule, WorkflowRun
from app.schemas import N8nCallback, RunWorkflowRequest, WorkflowRuleIn, WorkflowRuleOut, WorkflowRunOut
from app.security.auth import SERVICE_USER, get_current_user, require
from app.security.rbac import User
from app.workflows.conditions import ACTION_TYPES, OPERATORS

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


@router.get("/meta")
def meta(_: User = Depends(require("workflows:read"))):
    return {
        "operators": OPERATORS,
        "actions": ACTION_TYPES,
        "triggers": ["document.analyzed", "document.quarantined", "manual"],
        "fields": [
            "doc_type", "risk_level", "risk_score", "risk_count", "risk_categories", "pii_types", "tags",
            "ocr_used", "ocr_confidence", "page_count", "filename", "review_status",
            "classification.confidence", "extracted.data.total", "extracted.data.vendor_name",
        ],
    }


@router.get("/rules", response_model=list[WorkflowRuleOut])
def list_rules(db: Session = Depends(get_db), _: User = Depends(require("workflows:read"))):
    return db.scalars(select(WorkflowRule).order_by(WorkflowRule.created_at)).all()


@router.post("/rules", response_model=WorkflowRuleOut, status_code=201)
def create_rule(body: WorkflowRuleIn, db: Session = Depends(get_db), user: User = Depends(require("workflows:manage"))):
    rule = WorkflowRule(**body.model_dump(), created_by=user.username)
    db.add(rule)
    db.commit()
    record(db, user, "workflow.create", rule.id, {"name": rule.name})
    return rule


@router.put("/rules/{rule_id}", response_model=WorkflowRuleOut)
def update_rule(rule_id: str, body: WorkflowRuleIn, db: Session = Depends(get_db), user: User = Depends(require("workflows:manage"))):
    rule = db.get(WorkflowRule, rule_id)
    if rule is None:
        raise HTTPException(404, "Rule not found")
    for k, v in body.model_dump().items():
        setattr(rule, k, v)
    db.commit()
    record(db, user, "workflow.update", rule.id, {"name": rule.name})
    return rule


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: str, db: Session = Depends(get_db), user: User = Depends(require("workflows:manage"))):
    rule = db.get(WorkflowRule, rule_id)
    if rule is None:
        raise HTTPException(404, "Rule not found")
    db.delete(rule)
    db.commit()
    record(db, user, "workflow.delete", rule_id)


@router.post("/run")
def run(body: RunWorkflowRequest, db: Session = Depends(get_db), user: User = Depends(require("workflows:run"))):
    from app.workers.tasks import run_document_workflows

    if db.get(Document, body.document_id) is None:
        raise HTTPException(404, "Document not found")
    task = run_document_workflows.delay(body.document_id, "manual", body.rule_ids)
    record(db, user, "workflow.run", body.document_id, {"rule_ids": body.rule_ids})
    return {"task_id": task.id, "status": "queued"}


@router.get("/runs", response_model=list[WorkflowRunOut])
def runs(document_id: str | None = None, limit: int = Query(100, le=500), db: Session = Depends(get_db), _: User = Depends(require("workflows:read"))):
    stmt = select(WorkflowRun).order_by(WorkflowRun.created_at.desc()).limit(limit)
    if document_id:
        stmt = stmt.where(WorkflowRun.document_id == document_id)
    return db.scalars(stmt).all()


@router.post("/callbacks/n8n")
def n8n_callback(body: N8nCallback, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """n8n calls back here (X-Service-Key auth) to update document state after external steps."""
    if user is not SERVICE_USER and not user.can("workflows:manage"):
        raise HTTPException(403, "Service key required")
    doc = db.get(Document, body.document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    if body.action == "tag" and body.tag:
        doc.tags = sorted(set((doc.tags or []) + [body.tag.lower()]))
    elif body.action != "tag":
        doc.review_status = body.action
    db.add(WorkflowRun(rule_name="n8n callback", document_id=doc.id, status="success", results=[body.model_dump()]))
    db.commit()
    record(db, user, "workflow.callback", doc.id, body.model_dump())
    return {"ok": True}
