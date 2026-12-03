from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AuditLog
from app.security.auth import require
from app.security.rbac import User

router = APIRouter(prefix="/api/audit", tags=["audit"])


def record(db: Session, user: User, action: str, resource: str = "", details: dict | None = None) -> None:
    db.add(AuditLog(user_id=user.username, action=action, resource=resource, details=details))
    db.commit()


@router.get("")
def list_audit(limit: int = Query(100, le=500), db: Session = Depends(get_db), _: User = Depends(require("audit:read"))):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return [
        {"id": r.id, "user": r.user_id, "action": r.action, "resource": r.resource, "details": r.details, "created_at": r.created_at}
        for r in rows
    ]
