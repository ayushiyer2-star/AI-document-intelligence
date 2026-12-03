"""Ingestion, document management, summaries, extraction and risk endpoints."""

import uuid
from collections import Counter
from datetime import UTC, datetime
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.audit import record
from app.config import settings
from app.db import get_db
from app.models import Document, DocumentStatus
from app.schemas import (
    CustomExtractRequest,
    DocumentDetail,
    DocumentList,
    DocumentOut,
    ExtractedPatch,
    ReviewUpdate,
    UploadResult,
    UrlIngest,
    VisibilityUpdate,
)
from app.security.access import VISIBILITIES, can_manage, can_see, visible_filter
from app.security.auth import require
from app.security.rbac import User
from app.services.ingestion import IngestionError, assert_public_url, inspect

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _get(db: Session, document_id: str, user: User) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or not can_see(doc, user):  # same 404 either way: don't reveal private documents exist
        raise HTTPException(404, "Document not found")
    return doc


def ingest_bytes(db: Session, user: User, filename: str, data: bytes, source: str, visibility: str = "org") -> UploadResult:
    from app.services import storage
    from app.workers.tasks import process_document

    if visibility not in VISIBILITIES:
        raise HTTPException(422, "visibility must be 'org' or 'private'")
    try:
        info = inspect(filename, data, settings.max_upload_mb * 1024 * 1024)
    except IngestionError as exc:
        raise HTTPException(415, str(exc)) from exc

    existing = db.scalar(select(Document).where(Document.sha256 == info.sha256, Document.status != DocumentStatus.FAILED,
                                                visible_filter(user)))
    if existing:
        return UploadResult(document=DocumentOut.model_validate(existing), duplicate=True)

    doc_id = str(uuid.uuid4())
    key = f"{doc_id}/{info.filename}"
    storage.put_object(key, data, info.content_type)
    doc = Document(
        id=doc_id,
        filename=info.filename,
        content_type=info.content_type,
        size_bytes=info.size,
        sha256=info.sha256,
        storage_key=key,
        source=source,
        uploaded_by=user.username,
        visibility=visibility,
        file_metadata={"kind": info.kind},
    )
    db.add(doc)
    db.commit()
    record(db, user, "document.upload", doc_id, {"filename": info.filename, "source": source, "visibility": visibility})
    process_document.delay(doc_id, info.kind, user.username)
    return UploadResult(document=DocumentOut.model_validate(doc))


# ----------------------------------------------------------------------------- ingestion
@router.post("/upload", response_model=list[UploadResult])
async def upload(
    files: list[UploadFile] = File(...),
    visibility: str = Query("org", pattern="^(org|private)$"),
    db: Session = Depends(get_db),
    user: User = Depends(require("documents:write")),
):
    results = []
    for f in files:
        data = await f.read()
        results.append(ingest_bytes(db, user, f.filename or "document", data, "upload", visibility))
    return results


@router.post("/scan", response_model=UploadResult)
async def scan(
    files: list[UploadFile] = File(...),
    crop: bool = True,
    db: Session = Depends(get_db),
    user: User = Depends(require("documents:write")),
):
    """Mobile scanning: phone photos → auto-cropped, combined into one multi-page PDF → normal pipeline (OCR)."""
    from app.services.scan import images_to_pdf

    if not 1 <= len(files) <= 30:
        raise HTTPException(422, "Send between 1 and 30 page photos")
    images = [await f.read() for f in files]
    try:
        pdf, _cropped = images_to_pdf(images, crop=crop)
    except ValueError as exc:
        raise HTTPException(415, str(exc)) from exc
    name = f"scan-{datetime.now(UTC):%Y%m%d-%H%M%S}.pdf"
    return ingest_bytes(db, user, name, pdf, "scan")


@router.post("/ingest-url", response_model=UploadResult)
def ingest_url(body: UrlIngest, db: Session = Depends(get_db), user: User = Depends(require("documents:write"))):
    url = str(body.url)
    try:
        with httpx.Client(follow_redirects=False, timeout=60) as client:
            for _ in range(4):  # follow redirects manually so every hop is SSRF-checked
                assert_public_url(url)
                r = client.get(url)
                if r.is_redirect:
                    url = str(r.next_request.url) if r.next_request else url
                    continue
                break
            r.raise_for_status()
    except IngestionError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(400, f"Download failed: {exc}") from exc
    name = body.filename or str(body.url).rstrip("/").rsplit("/", 1)[-1].split("?")[0] or "download"
    if "." not in name:
        ctype = r.headers.get("content-type", "")
        name += ".pdf" if "pdf" in ctype else ".html" if "html" in ctype else ".txt"
    return ingest_bytes(db, user, name, r.content, "url", body.visibility)


# ----------------------------------------------------------------------------- listing
@router.get("", response_model=DocumentList)
def list_documents(
    q: str | None = None,
    status: str | None = None,
    doc_type: str | None = None,
    risk_level: str | None = None,
    review_status: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(require("documents:read")),
):
    stmt = select(Document).where(visible_filter(user))
    if q:
        stmt = stmt.where(or_(Document.filename.ilike(f"%{q}%"), Document.doc_type.ilike(f"%{q}%")))
    for col, val in ((Document.status, status), (Document.doc_type, doc_type), (Document.risk_level, risk_level), (Document.review_status, review_status)):
        if val:
            stmt = stmt.where(col == val)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)).all()
    return DocumentList(items=[DocumentOut.model_validate(d) for d in items], total=total)


@router.get("/stats")
def stats(db: Session = Depends(get_db), user: User = Depends(require("documents:read"))):
    seen = visible_filter(user)

    def grouped(col):
        return {k or "unknown": v for k, v in db.execute(select(col, func.count()).where(seen).group_by(col)).all()}

    return {
        "total": db.scalar(select(func.count(Document.id)).where(seen)) or 0,
        "pages": db.scalar(select(func.coalesce(func.sum(Document.page_count), 0)).where(seen)) or 0,
        "ocr_documents": db.scalar(select(func.count(Document.id)).where(seen, Document.ocr_used.is_(True))) or 0,
        "needs_review": db.scalar(select(func.count(Document.id)).where(seen, Document.review_status == "needs_review")) or 0,
        "by_status": grouped(Document.status),
        "by_type": grouped(Document.doc_type),
        "by_risk": grouped(Document.risk_level),
    }


@router.get("/risk-overview")
def risk_overview(db: Session = Depends(get_db), user: User = Depends(require("documents:read"))):
    """Portfolio-level risk & compliance aggregation for the Risk Center."""
    docs = db.scalars(
        select(Document).where(Document.risk_level.is_not(None), visible_filter(user))
        .order_by(Document.risk_score.desc().nulls_last()).limit(500)
    ).all()
    by_category: Counter[str] = Counter()
    by_regulation: Counter[str] = Counter()
    by_severity: Counter[str] = Counter()
    by_source: Counter[str] = Counter()
    pii_entities: Counter[str] = Counter()
    items = []
    for d in docs:
        risks = d.risks or []
        for r in risks:
            by_category[r.get("category") or "other"] += 1
            by_severity[r.get("severity") or "low"] += 1
            by_source[r.get("source") or "rule"] += 1
            if r.get("regulation"):
                by_regulation[r["regulation"]] += 1
        for p in d.pii or []:
            pii_entities[p["entity_type"]] += p.get("count", 0)
        items.append(
            {
                "id": d.id,
                "filename": d.filename,
                "doc_type": d.doc_type,
                "risk_level": d.risk_level,
                "risk_score": d.risk_score,
                "review_status": d.review_status,
                "finding_count": len(risks),
                "pii_count": sum(p.get("count", 0) for p in d.pii or []),
                "top_findings": [{"title": r.get("title"), "severity": r.get("severity"), "category": r.get("category")} for r in risks[:3]],
                "updated_at": d.updated_at,
            }
        )
    return {
        "documents": items,
        "by_category": dict(by_category),
        "by_regulation": dict(by_regulation),
        "by_severity": dict(by_severity),
        "by_source": dict(by_source),
        "pii_entities": dict(pii_entities),
        "total_findings": sum(by_severity.values()),
    }


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, db: Session = Depends(get_db), user: User = Depends(require("documents:read"))):
    return _get(db, document_id, user)


@router.put("/{document_id}/visibility", response_model=DocumentOut)
def set_visibility(document_id: str, body: VisibilityUpdate, db: Session = Depends(get_db),
                   user: User = Depends(require("documents:read"))):
    """Share a document with the whole organisation, or make it private to its uploader (and admins)."""
    doc = _get(db, document_id, user)
    if not can_manage(doc, user):
        raise HTTPException(403, "Only the uploader or an admin can change who sees this document")
    doc.visibility = body.visibility
    db.commit()
    record(db, user, "document.visibility", document_id, {"visibility": body.visibility})
    return doc


@router.get("/{document_id}/file")
def download(document_id: str, db: Session = Depends(get_db), user: User = Depends(require("documents:read"))):
    from app.services import storage

    doc = _get(db, document_id, user)
    if doc.status == DocumentStatus.QUARANTINED:
        raise HTTPException(403, "Document is quarantined")
    record(db, user, "document.download", document_id)
    return Response(
        storage.get_object(doc.storage_key),
        media_type=doc.content_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(doc.filename)}"},
    )


@router.get("/{document_id}/text")
def get_text(document_id: str, redacted: bool = False, db: Session = Depends(get_db), user: User = Depends(require("documents:read"))):
    doc = _get(db, document_id, user)
    text = doc.markdown or doc.text or ""
    if redacted:
        from app.security.pii import redact

        text = redact(text)
    return {"text": text, "redacted": redacted}


@router.patch("/{document_id}", response_model=DocumentOut)
def update_review(document_id: str, body: ReviewUpdate, db: Session = Depends(get_db), user: User = Depends(require("documents:write"))):
    doc = _get(db, document_id, user)
    doc.review_status = body.review_status
    if body.tags is not None:
        doc.tags = sorted({t.strip().lower() for t in body.tags if t.strip()})
    db.commit()
    record(db, user, "document.review", document_id, body.model_dump())
    return doc


@router.post("/{document_id}/reprocess", response_model=DocumentOut)
def reprocess(document_id: str, analysis_only: bool = False, db: Session = Depends(get_db), user: User = Depends(require("documents:write"))):
    from app.workers.tasks import analyze_document, process_document

    doc = _get(db, document_id, user)
    if doc.status == DocumentStatus.QUARANTINED:
        raise HTTPException(409, "Quarantined documents cannot be processed")
    queued_at = datetime.now(UTC).isoformat()  # processing time of a re-run counts from now, not from the upload
    if analysis_only and doc.text:
        doc.status, doc.progress, doc.error = DocumentStatus.ANALYZING, 70, None
        db.commit()
        analyze_document.delay(document_id, user.username, queued_at)
    else:
        doc.status, doc.progress, doc.error = DocumentStatus.UPLOADED, 0, None
        db.commit()
        process_document.delay(document_id, (doc.file_metadata or {}).get("kind", "pdf"), user.username, queued_at)
    record(db, user, "document.reprocess", document_id, {"analysis_only": analysis_only})
    return doc


@router.patch("/{document_id}/extracted")
def correct_extracted(document_id: str, body: ExtractedPatch, db: Session = Depends(get_db), user: User = Depends(require("extract:run"))):
    """Human-in-the-loop: fix extracted fields. Each fix is stored and shown to the LLM on future extractions."""
    from app.models import Correction

    doc = _get(db, document_id, user)
    extracted = dict(doc.extracted or {})
    data = dict(extracted.get("data") or {})
    changed = {}
    for field, value in body.changes.items():
        if field not in data:
            raise HTTPException(422, f"Unknown field: {field}")
        if data[field] == value:
            continue
        db.add(Correction(document_id=doc.id, doc_type=doc.doc_type or "other", field=field, old_value=data[field], new_value=value,
                          user_id=user.username))
        changed[field] = {"from": data[field], "to": value}
        data[field] = value
    if changed:
        corrected = sorted(set(extracted.get("corrected_fields") or []) | set(changed))
        doc.extracted = {**extracted, "data": data, "corrected_fields": corrected, "corrected_by": user.username}
        db.commit()
        record(db, user, "document.correct", document_id, {"fields": list(changed)})
    return {"data": data, "changed": changed}


@router.get("/{document_id}/export.json")
def export_document(document_id: str, db: Session = Depends(get_db), user: User = Depends(require("exports:read"))):
    doc = _get(db, document_id, user)
    return {"document_id": doc.id, "filename": doc.filename, "doc_type": doc.doc_type, "risk_level": doc.risk_level,
            "risk_score": doc.risk_score, "review_status": doc.review_status, "tags": doc.tags, "summary": doc.summary,
            "extracted": doc.extracted, "tables": doc.tables, "risks": doc.risks}


@router.post("/{document_id}/extract")
def custom_extract(document_id: str, body: CustomExtractRequest, db: Session = Depends(get_db), user: User = Depends(require("extract:run"))):
    from app.intelligence.analysis_graph import extract_custom

    doc = _get(db, document_id, user)
    if not doc.text:
        raise HTTPException(409, "Document has no text yet")
    from app.services.llm import LLMError

    try:
        data = extract_custom(doc.text, body.fields, body.instructions, user_id=user.username)
    except (ValueError, LLMError) as exc:
        raise HTTPException(502, str(exc)) from exc
    doc.extracted = {**(doc.extracted or {}), "custom": data}
    db.commit()
    record(db, user, "document.extract", document_id, {"fields": [f.name for f in body.fields]})
    return {"data": data}


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: str, db: Session = Depends(get_db), user: User = Depends(require("documents:delete"))):
    from app.services import keyword_search, storage, vectorstore

    doc = _get(db, document_id, user)
    for fn in (
        lambda: storage.delete_object(doc.storage_key),
        lambda: vectorstore.delete_document(document_id),
        lambda: keyword_search.delete_document(document_id),
    ):
        try:
            fn()
        except Exception:  # noqa: BLE001  (best-effort cleanup)
            pass
    db.delete(doc)
    db.commit()
    record(db, user, "document.delete", document_id, {"filename": doc.filename})
    return Response(status_code=204)
