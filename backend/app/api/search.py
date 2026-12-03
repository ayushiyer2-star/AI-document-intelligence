from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import SearchRequest
from app.security.access import hidden_ids, scoped_search
from app.security.auth import require
from app.security.rbac import User

router = APIRouter(prefix="/api/search", tags=["search"])


@router.post("")
def search(body: SearchRequest, db: Session = Depends(get_db), user: User = Depends(require("search:use"))):
    """Hybrid semantic (Qdrant) + keyword (Elasticsearch) search fused with RRF, limited to documents the user may see."""
    hits = scoped_search(body.query, body.top_k, body.document_ids or None, hidden_ids(db, user))
    return {
        "query": body.query,
        "results": [
            {
                "document_id": h["document_id"],
                "filename": h.get("filename"),
                "page": h.get("page"),
                "score": h["score"],
                "text": h["text"][:800],
                "highlights": h.get("highlights", []),
            }
            for h in hits
        ],
    }
