from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import record
from app.db import get_db
from app.models import EvalRun
from app.schemas import EvalOut, EvalRequest
from app.security.auth import require
from app.security.rbac import User

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post("", response_model=EvalOut, status_code=202)
def start(body: EvalRequest, db: Session = Depends(get_db), user: User = Depends(require("eval:run"))):
    from app.workers.tasks import run_evaluation

    samples = [{"question": q["question"], "reference": q.get("reference", ""), "source": "golden"}
               for q in body.questions if q.get("question")]
    ev = EvalRun(document_ids=body.document_ids, samples=samples or None, metrics={"requested": body.num_questions}, created_by=user.username)
    db.add(ev)
    db.commit()
    run_evaluation.delay(ev.id)
    record(db, user, "eval.start", ev.id)
    return ev


@router.get("", response_model=list[EvalOut])
def list_runs(db: Session = Depends(get_db), _: User = Depends(require("eval:run"))):
    return db.scalars(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(50)).all()


def _filled(v) -> bool:
    return v not in (None, "", [], {})


@router.get("/extraction-accuracy")
def extraction_accuracy(db: Session = Depends(get_db), _: User = Depends(require("eval:run"))):
    """Field-level accuracy of Claude's extraction, measured against human review.

    A document counts once a reviewer approved/rejected it or corrected a field. Every field a reviewer
    corrected is an error; every other filled field on a reviewed document was accepted as correct.
    """
    from app.models import Correction, Document

    corrected: dict[str, set[str]] = {}
    for doc_id, field in db.execute(select(Correction.document_id, Correction.field).where(Correction.document_id.is_not(None))):
        corrected.setdefault(doc_id, set()).add(field)
    reviewed = db.scalars(select(Document).where(
        Document.review_status.in_(["approved", "rejected", "escalated"]) | Document.id.in_(list(corrected) or [""])
    )).all()
    by_type: dict[str, dict[str, int]] = {}
    for d in reviewed:
        data = (d.extracted or {}).get("data") or {}
        errors = corrected.get(d.id, set())
        checked = {k for k, v in data.items() if _filled(v)} | errors
        if not checked:
            continue
        t = by_type.setdefault(d.doc_type or "other", {"documents": 0, "fields": 0, "errors": 0})
        t["documents"] += 1
        t["fields"] += len(checked)
        t["errors"] += len(errors)
    rows = [{"doc_type": k, **v, "accuracy": round(1 - v["errors"] / v["fields"], 4)} for k, v in sorted(by_type.items())]
    fields = sum(r["fields"] for r in rows)
    errors = sum(r["errors"] for r in rows)
    return {
        "documents": sum(r["documents"] for r in rows),
        "fields": fields,
        "errors": errors,
        "accuracy": round(1 - errors / fields, 4) if fields else None,
        "by_type": rows,
    }


@router.get("/{eval_id}", response_model=EvalOut)
def get_run(eval_id: str, db: Session = Depends(get_db), _: User = Depends(require("eval:run"))):
    ev = db.get(EvalRun, eval_id)
    if ev is None:
        raise HTTPException(404, "Evaluation not found")
    return ev
