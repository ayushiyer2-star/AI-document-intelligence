"""Approval workflows (multi-step chains with SLA) and document comments."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import record
from app.db import get_db
from app.models import Approval, Comment, Document
from app.schemas import ApprovalCreate, ApprovalDecision, ApprovalOut, CommentIn, CommentOut
from app.security.auth import require
from app.security.rbac import User
from app.workflows.approvals import ApprovalError, apply_decision, can_decide, is_overdue, new_steps, parse_chain

router = APIRouter(tags=["review"])


def _out(a: Approval, user: User, filename: str | None = None) -> ApprovalOut:
    now = datetime.now(UTC)
    o = ApprovalOut.model_validate(a)
    o.filename = filename
    o.overdue = is_overdue(a.status, a.due_at, now)
    o.can_decide = can_decide(a.status, a.steps, a.current_step, user.roles)
    return o


def _notify(title: str, text: str, doc: Document, facts: dict) -> None:
    from app.services.notify import broadcast, doc_url

    try:
        broadcast(title, text, doc_url(doc.id), facts)
    except Exception:  # noqa: BLE001  notifications must never break the workflow
        pass


def create_approval(db: Session, doc: Document, chain: list[str], requested_by: str, due_hours: int | None,
                    title: str = "", note: str = "") -> Approval:
    """Shared by the API and the workflow engine's request_approval action."""
    if db.scalar(select(Approval.id).where(Approval.document_id == doc.id, Approval.status == "pending")):
        raise ApprovalError("This document already has a pending approval")
    roles = parse_chain(chain)
    a = Approval(
        document_id=doc.id,
        title=title or f"Approve {doc.filename}",
        note=note,
        steps=new_steps(roles),
        requested_by=requested_by,
        due_at=datetime.now(UTC) + timedelta(hours=due_hours) if due_hours else None,
    )
    db.add(a)
    doc.review_status = "needs_review"
    db.commit()
    _notify("Approval requested", f"{doc.filename} needs approval ({' → '.join(roles)}).", doc,
            {"Requested by": requested_by, "Risk": doc.risk_level or "—", "Due": a.due_at.strftime("%d %b %H:%M UTC") if a.due_at else "—"})
    return a


@router.post("/api/approvals", response_model=ApprovalOut, status_code=201)
def request_approval(body: ApprovalCreate, db: Session = Depends(get_db), user: User = Depends(require("approvals:request"))):
    doc = db.get(Document, body.document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    try:
        a = create_approval(db, doc, body.chain, user.username, body.due_hours, body.title, body.note)
    except ApprovalError as exc:
        raise HTTPException(409 if "pending" in str(exc) else 422, str(exc)) from exc
    record(db, user, "approval.request", doc.id, {"chain": body.chain, "due_hours": body.due_hours})
    return _out(a, user, doc.filename)


@router.get("/api/approvals", response_model=list[ApprovalOut])
def list_approvals(
    scope: str = Query("inbox", pattern="^(inbox|mine|all)$"),
    status: str | None = Query(None, pattern="^(pending|approved|rejected|cancelled)$"),
    db: Session = Depends(get_db),
    user: User = Depends(require("documents:read")),
):
    stmt = select(Approval, Document.filename).join(Document, Document.id == Approval.document_id).order_by(Approval.created_at.desc()).limit(300)
    if status:
        stmt = stmt.where(Approval.status == status)
    if scope == "mine":
        stmt = stmt.where(Approval.requested_by == user.username)
    rows = [_out(a, user, fn) for a, fn in db.execute(stmt).all()]
    if scope == "inbox":
        rows = [r for r in rows if r.can_decide]
    return rows


@router.get("/api/documents/{document_id}/approvals", response_model=list[ApprovalOut])
def document_approvals(document_id: str, db: Session = Depends(get_db), user: User = Depends(require("documents:read"))):
    rows = db.scalars(select(Approval).where(Approval.document_id == document_id).order_by(Approval.created_at.desc())).all()
    return [_out(a, user) for a in rows]


@router.post("/api/approvals/{approval_id}/decide", response_model=ApprovalOut)
def decide(approval_id: str, body: ApprovalDecision, db: Session = Depends(get_db), user: User = Depends(require("approvals:decide"))):
    a = db.get(Approval, approval_id)
    if a is None:
        raise HTTPException(404, "Approval not found")
    if not can_decide(a.status, a.steps, a.current_step, user.roles):
        raise HTTPException(403, "This step is waiting for a different role, or the approval is closed")
    now = datetime.now(UTC)
    a.steps, a.current_step, a.status = apply_decision(a.steps, a.current_step, body.decision, user.username, body.comment, now)
    doc = db.get(Document, a.document_id)
    if a.status in ("approved", "rejected"):
        a.completed_at = now
        doc.review_status = a.status
    if body.comment:
        db.add(Comment(document_id=doc.id, user_id=user.username, body=f"[{body.decision}] {body.comment}"))
    db.commit()
    record(db, user, f"approval.{body.decision}", doc.id, {"approval": a.id, "status": a.status})
    if a.status != "pending":
        _notify(f"Approval {a.status}", f"{doc.filename} was {a.status} by {user.username}.", doc, {"Comment": body.comment or "—"})
    return _out(a, user, doc.filename)


@router.post("/api/approvals/{approval_id}/cancel", response_model=ApprovalOut)
def cancel(approval_id: str, db: Session = Depends(get_db), user: User = Depends(require("approvals:request"))):
    a = db.get(Approval, approval_id)
    if a is None or a.status != "pending":
        raise HTTPException(404, "No pending approval with that id")
    if a.requested_by != user.username and "admin" not in user.roles:
        raise HTTPException(403, "Only the requester or an admin can cancel")
    a.status, a.completed_at = "cancelled", datetime.now(UTC)
    doc = db.get(Document, a.document_id)
    if doc.review_status == "needs_review":
        doc.review_status = "none"
    db.commit()
    record(db, user, "approval.cancel", a.document_id, {"approval": a.id})
    return _out(a, user, doc.filename)


# --------------------------------------------------------------------------- comments
@router.get("/api/documents/{document_id}/comments", response_model=list[CommentOut])
def list_comments(document_id: str, db: Session = Depends(get_db), _: User = Depends(require("documents:read"))):
    return db.scalars(select(Comment).where(Comment.document_id == document_id).order_by(Comment.created_at)).all()


@router.post("/api/documents/{document_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(document_id: str, body: CommentIn, db: Session = Depends(get_db), user: User = Depends(require("comments:write"))):
    if db.get(Document, document_id) is None:
        raise HTTPException(404, "Document not found")
    c = Comment(document_id=document_id, user_id=user.username, body=body.body.strip())
    db.add(c)
    db.commit()
    return c


@router.delete("/api/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: str, db: Session = Depends(get_db), user: User = Depends(require("comments:write"))):
    c = db.get(Comment, comment_id)
    if c is None:
        raise HTTPException(404, "Comment not found")
    if c.user_id != user.username and "admin" not in user.roles:
        raise HTTPException(403, "You can only delete your own comments")
    db.delete(c)
    db.commit()
    return Response(status_code=204)
