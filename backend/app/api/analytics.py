"""Analytics dashboard data and the knowledge graph."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.analytics.overview import build_graph, compute_overview
from app.db import get_db
from app.models import Approval, Document
from app.security.access import visible_filter
from app.security.auth import require
from app.security.rbac import User

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

_COLUMNS = (Document.id, Document.filename, Document.doc_type, Document.status, Document.risk_level, Document.risk_score,
            Document.review_status, Document.created_at, Document.processed_at, Document.processing_ms, Document.page_count,
            Document.extracted, Document.risks, Document.summary, Document.ocr_used)


def _docs(db: Session, user: User) -> list[Document]:
    return db.scalars(select(Document).where(visible_filter(user)).options(load_only(*_COLUMNS))).all()


@router.get("/overview")
def overview(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db), user: User = Depends(require("analytics:read"))):
    approvals = [{"status": a.status, "due_at": a.due_at} for a in db.scalars(select(Approval).options(load_only(Approval.status, Approval.due_at)))]
    return compute_overview(_docs(db, user), approvals, datetime.now(UTC), days)


@router.get("/graph")
def graph(max_entities: int = Query(150, ge=10, le=500), db: Session = Depends(get_db), user: User = Depends(require("analytics:read"))):
    return build_graph(_docs(db, user), max_entities)
