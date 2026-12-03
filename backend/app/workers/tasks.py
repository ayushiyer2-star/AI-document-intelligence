"""Background pipeline: scan → parse/OCR → chunk → embed/index → analyze (LangGraph) → workflows."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db import session_scope
from app.models import Document, DocumentStatus, EvalRun
from app.workers.celery_app import celery

log = logging.getLogger(__name__)


def _update(document_id: str, **fields) -> None:
    with session_scope() as db:
        doc = db.get(Document, document_id)
        if doc:
            for k, v in fields.items():
                setattr(doc, k, v)


@celery.task(bind=True, max_retries=2, default_retry_delay=30)
def process_document(self, document_id: str, kind: str, user_id: str = "system", queued_at: str | None = None) -> None:
    from app.security.antivirus import scan_bytes
    from app.services import chunking, keyword_search, parsing, storage, vectorstore

    with session_scope() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        key, filename = doc.storage_key, doc.filename

    try:
        # 1. Malware scan (ClamAV)
        _update(document_id, status=DocumentStatus.SCANNING, progress=5)
        data = storage.get_object(key)
        scan = scan_bytes(data)
        if not scan.clean:
            storage.quarantine(key)
            _update(document_id, status=DocumentStatus.QUARANTINED, progress=100, error=f"Malware detected: {scan.signature}")
            run_document_workflows.delay(document_id, "document.quarantined")
            return

        # 2. Parse + OCR (Docling / PyMuPDF / PaddleOCR)
        def progress(stage: str, pct: int) -> None:
            _update(document_id, status=DocumentStatus.OCR if stage == "ocr" else DocumentStatus.PARSING, progress=pct)

        _update(document_id, status=DocumentStatus.PARSING, progress=10)
        parsed = parsing.parse(data, filename, kind, progress)
        if not parsed.text.strip():
            raise ValueError("No text could be extracted from the document")
        meta = {**parsed.metadata, "kind": kind}
        if scan.skipped:
            meta["virus_scan"] = "skipped" + (f": {scan.error}" if scan.error else "")
        _update(
            document_id,
            text=parsed.text,
            markdown=parsed.markdown,
            pages=parsed.pages,
            tables=parsed.tables,
            page_count=parsed.page_count,
            ocr_used=parsed.ocr_used,
            ocr_confidence=parsed.ocr_confidence,
            file_metadata=meta,
            status=DocumentStatus.INDEXING,
            progress=60,
        )

        # 3. Chunk, embed (Sentence Transformers) and index (Qdrant + Elasticsearch)
        chunks = chunking.chunk_pages(parsed.pages)
        vectorstore.delete_document(document_id)
        keyword_search.delete_document(document_id)
        vectorstore.upsert_chunks(document_id, filename, chunks)
        keyword_search.index_chunks(document_id, filename, chunks)
        _update(document_id, status=DocumentStatus.ANALYZING, progress=70, error=None)
    except Exception as exc:
        log.exception("processing failed for %s", document_id)
        if self.request.retries < self.max_retries and not isinstance(exc, ValueError):
            raise self.retry(exc=exc) from exc
        _update(document_id, status=DocumentStatus.FAILED, error=str(exc)[:2000])
        return

    analyze_document.delay(document_id, user_id, queued_at)


@celery.task(bind=True, max_retries=1, default_retry_delay=60)
def analyze_document(self, document_id: str, user_id: str = "system", queued_at: str | None = None) -> None:
    from app.analytics.overview import processing_ms
    from app.intelligence.analysis_graph import load_learning_context, run_analysis
    from app.services import keyword_search

    with session_scope() as db:
        doc = db.get(Document, document_id)
        if doc is None or not doc.text:
            return
        filename, text, tables = doc.filename, doc.text, doc.tables
        doc.status, doc.progress = DocumentStatus.ANALYZING, 75
        custom_types, hints = load_learning_context(db)

    try:
        result = run_analysis(document_id, filename, text, tables, user_id=user_id, custom_types=custom_types, hints=hints)
    except Exception as exc:
        log.exception("analysis failed for %s", document_id)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc) from exc
        _update(document_id, status=DocumentStatus.FAILED, error=f"Analysis failed: {exc}"[:2000])
        return

    classification = result.get("classification") or {}
    with session_scope() as db:
        doc = db.get(Document, document_id)
        doc.classification = classification
        doc.doc_type = result.get("doc_type")
        doc.summary = result.get("summary")
        doc.extracted = result.get("extracted")
        doc.risks = result.get("risks")
        doc.risk_score = result.get("risk_score")
        doc.risk_level = result.get("risk_level")
        doc.pii = result.get("pii")
        doc.tags = sorted(set((doc.tags or []) + [t.lower() for t in classification.get("tags", [])]))
        doc.status, doc.progress = DocumentStatus.COMPLETED, 100
        doc.processed_at = datetime.now(UTC)
        doc.processing_ms = processing_ms(doc.created_at, doc.processed_at, queued_at)
        errors = result.get("errors") or []
        doc.error = "; ".join(errors)[:2000] if errors else None
    try:
        keyword_search.set_doc_type(document_id, result.get("doc_type") or "other")
    except Exception:  # noqa: BLE001
        log.warning("could not update doc_type in Elasticsearch")
    run_document_workflows.delay(document_id, "document.analyzed")


@celery.task
def run_document_workflows(document_id: str, event: str = "document.analyzed", rule_ids: list[str] | None = None) -> list[dict]:
    from app.workflows.engine import run_workflows

    with session_scope() as db:
        return run_workflows(db, document_id, event, rule_ids)


@celery.task
def run_evaluation(eval_id: str) -> None:
    from app.evaluation.runner import run_eval

    run_eval(eval_id)


@celery.task
def requeue_stuck_documents() -> int:
    """Beat job: re-dispatch documents stuck mid-pipeline (e.g. worker crash)."""
    from app.services.ingestion import detect_kind

    cutoff = datetime.now(UTC) - timedelta(minutes=45)
    stuck_states = [DocumentStatus.UPLOADED, DocumentStatus.SCANNING, DocumentStatus.PARSING, DocumentStatus.OCR, DocumentStatus.INDEXING]
    count = 0
    with session_scope() as db:
        for doc in db.scalars(select(Document).where(Document.status.in_(stuck_states), Document.updated_at < cutoff)):
            try:
                kind = (doc.file_metadata or {}).get("kind") or detect_kind(doc.filename, b"")
            except ValueError:
                continue
            doc.updated_at = datetime.now(UTC)
            process_document.delay(doc.id, kind, doc.uploaded_by)
            count += 1
    with session_scope() as db:
        for ev in db.scalars(select(EvalRun).where(EvalRun.status == "running", EvalRun.created_at < cutoff)):
            ev.status, ev.error = "failed", "timed out"
    return count


# --------------------------------------------------------------------------- integrations
@celery.task
def run_connector(connector_id: str) -> dict:
    from app.models import Connector
    from app.services.connectors import run

    with session_scope() as db:
        c = db.get(Connector, connector_id)
        if c is None:
            return {"status": "missing"}
        return run(db, c)


@celery.task
def poll_connectors() -> int:
    """Beat job: run every enabled connector."""
    from app.models import Connector

    with session_scope() as db:
        ids = list(db.scalars(select(Connector.id).where(Connector.enabled.is_(True))))
    for cid in ids:
        run_connector.delay(cid)
    return len(ids)


@celery.task(bind=True, max_retries=1, default_retry_delay=20)
def slack_answer(self, question: str, response_url: str, user_name: str = "") -> None:
    """Answer a /docintel slash command with the RAG chat graph, then post back to Slack's response_url."""
    import asyncio

    import httpx

    from app.config import settings
    from app.intelligence.chat_graph import answer, public_sources
    from app.services.slack import format_answer, safe_response_url

    if not safe_response_url(response_url):
        return
    from app.security.access import hidden_ids

    try:
        with session_scope() as db:
            private = hidden_ids(db, None)  # Slack users aren't mapped to DocIntel users: org-shared documents only
        result = asyncio.run(answer(question, hidden_ids=private))
        payload = format_answer(question, result["answer"], public_sources(result["contexts"]), settings.public_base_url)
    except Exception as exc:  # noqa: BLE001
        log.exception("slack answer failed")
        payload = {"response_type": "ephemeral", "text": f"Sorry, I couldn't answer that right now ({exc})."}
    httpx.post(response_url, json=payload, timeout=15)


@celery.task
def remind_overdue_approvals() -> int:
    """Beat job: one Slack/Teams reminder per overdue approval."""
    from app.models import Approval
    from app.services.notify import broadcast, doc_url

    now = datetime.now(UTC)
    sent = 0
    with session_scope() as db:
        rows = db.scalars(select(Approval).where(Approval.status == "pending", Approval.reminded.is_(False), Approval.due_at < now)).all()
        for a in rows:
            doc = db.get(Document, a.document_id)
            step = a.steps[a.current_step] if a.steps else {"role": "?"}
            broadcast("Approval overdue", f"{doc.filename if doc else a.document_id} is waiting for a {step['role']} decision.",
                      doc_url(a.document_id), {"Due": a.due_at.strftime("%d %b %H:%M UTC")})
            a.reminded = True
            sent += 1
    return sent
