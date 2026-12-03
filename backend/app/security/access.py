"""Document-level access control, layered on top of role permissions (RBAC).

    visibility = "org"      → every user whose role grants documents:read
    visibility = "private"  → only the user who uploaded it, and admins

Every endpoint that returns document content, search hits, chat passages, exports or analytics applies these
rules, so a private document never reaches another user through any path (including Slack and the AI chat).
"""

from sqlalchemy import or_, select, true
from sqlalchemy.orm import Session

from app.models import Document
from app.security.rbac import User

VISIBILITIES = ("org", "private")


def is_admin(user: User) -> bool:
    return "admin" in user.roles


def visible_filter(user: User):
    """SQLAlchemy WHERE clause selecting the documents `user` may see."""
    if is_admin(user):
        return true()
    return or_(Document.visibility != "private", Document.uploaded_by == user.username)


def can_see(doc: Document, user: User) -> bool:
    return is_admin(user) or (doc.visibility or "org") != "private" or doc.uploaded_by == user.username


def can_manage(doc: Document, user: User) -> bool:
    """Change sharing: the uploader or an admin."""
    return is_admin(user) or doc.uploaded_by == user.username


def hidden_ids(db: Session, user: User | None) -> set[str]:
    """IDs of private documents `user` must not see (user=None → every private document, e.g. Slack)."""
    if user is not None and is_admin(user):
        return set()
    stmt = select(Document.id).where(Document.visibility == "private")
    if user is not None:
        stmt = stmt.where(Document.uploaded_by != user.username)
    return set(db.scalars(stmt))


def scoped_search(query: str, top_k: int, document_ids: list[str] | None, hidden: set[str]) -> list[dict]:
    """Hybrid search that never returns passages from hidden documents."""
    from app.services.hybrid import hybrid_search

    if document_ids:
        allowed = [d for d in document_ids if d not in hidden]
        return hybrid_search(query, top_k=top_k, document_ids=allowed) if allowed else []
    if not hidden:
        return hybrid_search(query, top_k=top_k, document_ids=None)
    # Over-fetch, then drop passages from hidden documents.
    hits = hybrid_search(query, top_k=top_k * 4, document_ids=None)
    return [h for h in hits if h.get("document_id") not in hidden][:top_k]
