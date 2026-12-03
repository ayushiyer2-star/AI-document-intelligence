"""Integrations: Slack/Teams notifications, Slack slash-command bot, public API keys, pull connectors
(S3 / IMAP / folder) and ERP/CRM-friendly exports."""

import csv
import io
import json
from datetime import UTC, datetime
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import record
from app.db import get_db
from app.models import ApiKey, Connector, Document
from app.schemas import ApiKeyCreate, ApiKeyOut, ConnectorIn, ConnectorOut, IntegrationSettingsIn, NotifyTest
from app.security.access import visible_filter
from app.security.auth import require
from app.security.rbac import User

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


# --------------------------------------------------------------------------- notification settings
@router.get("/settings")
def get_settings(_: User = Depends(require("integrations:manage"))):
    from app.config import settings
    from app.services.settings_store import public_view

    return {"values": public_view(), "public_base_url": settings.public_base_url,
            "slack_command_url": "/api/integrations/slack/command", "poll_seconds": settings.connector_poll_seconds}


@router.put("/settings")
def put_settings(body: IntegrationSettingsIn, db: Session = Depends(get_db), user: User = Depends(require("integrations:manage"))):
    from app.services.settings_store import public_view, set_setting

    changed = []
    for key, value in body.model_dump(exclude_none=True).items():
        value = value.strip()
        if value and key.endswith("_url") and not value.startswith("https://"):
            raise HTTPException(422, f"{key} must be an https:// URL")
        set_setting(db, key, value)
        changed.append(key)
    db.commit()
    record(db, user, "integrations.settings", "settings", {"changed": changed})
    return {"values": public_view()}


@router.post("/notify/test")
def notify_test(body: NotifyTest, user: User = Depends(require("integrations:manage"))):
    from app.services.notify import send

    result = send(body.channel, "DocIntel test message", f"Notifications are working. Sent by {user.username}.", None, {"Channel": body.channel})
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or f"{body.channel} returned HTTP {result.get('status_code')}")
    return result


# --------------------------------------------------------------------------- API keys
@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_keys(db: Session = Depends(get_db), _: User = Depends(require("apikeys:manage"))):
    return db.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())).all()


@router.post("/api-keys", status_code=201)
def create_key(body: ApiKeyCreate, db: Session = Depends(get_db), user: User = Depends(require("apikeys:manage"))):
    from app.security.apikeys import generate, grantable_roles

    roles = grantable_roles(body.roles, user.roles)
    if not roles:
        raise HTTPException(422, "Choose at least one role you hold yourself (viewer, analyst, admin)")
    raw, prefix, digest = generate()
    key = ApiKey(name=body.name.strip(), prefix=prefix, key_hash=digest, roles=roles, created_by=user.username)
    db.add(key)
    db.commit()
    record(db, user, "apikey.create", key.id, {"name": key.name, "roles": roles})
    return {"key": raw, "api_key": ApiKeyOut.model_validate(key)}  # raw key is returned exactly once


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: str, db: Session = Depends(get_db), user: User = Depends(require("apikeys:manage"))):
    key = db.get(ApiKey, key_id)
    if key is None:
        raise HTTPException(404, "API key not found")
    key.revoked = True
    db.commit()
    record(db, user, "apikey.revoke", key_id, {"name": key.name})
    return Response(status_code=204)


# --------------------------------------------------------------------------- connectors
def _connector_out(c: Connector) -> ConnectorOut:
    from app.services.connectors import public_config

    return ConnectorOut(id=c.id, name=c.name, kind=c.kind, config=public_config(c.kind, c.config or {}), enabled=c.enabled,
                        last_run_at=c.last_run_at, last_status=c.last_status, last_error=c.last_error,
                        items_ingested=c.items_ingested or 0, created_at=c.created_at)


@router.get("/connectors", response_model=list[ConnectorOut])
def list_connectors(db: Session = Depends(get_db), _: User = Depends(require("integrations:manage"))):
    return [_connector_out(c) for c in db.scalars(select(Connector).order_by(Connector.created_at))]


@router.post("/connectors", response_model=ConnectorOut, status_code=201)
def create_connector(body: ConnectorIn, db: Session = Depends(get_db), user: User = Depends(require("integrations:manage"))):
    from app.services.connectors import ConnectorError, protect, validate_config

    try:
        cfg = protect(body.kind, validate_config(body.kind, body.config))
    except ConnectorError as exc:
        raise HTTPException(422, str(exc)) from exc
    c = Connector(name=body.name.strip(), kind=body.kind, config=cfg, enabled=body.enabled, created_by=user.username)
    db.add(c)
    db.commit()
    record(db, user, "connector.create", c.id, {"name": c.name, "kind": c.kind})
    return _connector_out(c)


@router.put("/connectors/{connector_id}", response_model=ConnectorOut)
def update_connector(connector_id: str, body: ConnectorIn, db: Session = Depends(get_db), user: User = Depends(require("integrations:manage"))):
    from app.services.connectors import ConnectorError, protect, reveal, validate_config

    c = db.get(Connector, connector_id)
    if c is None:
        raise HTTPException(404, "Connector not found")
    previous = c.config or {}
    merged = {**reveal(c.kind, previous), **{k: v for k, v in body.config.items() if v not in ("", "••••••")}}
    try:
        cfg = protect(body.kind, validate_config(body.kind, merged))
    except ConnectorError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.name, c.kind, c.config, c.enabled = body.name.strip(), body.kind, cfg, body.enabled
    db.commit()
    record(db, user, "connector.update", c.id, {"name": c.name})
    return _connector_out(c)


@router.delete("/connectors/{connector_id}", status_code=204)
def delete_connector(connector_id: str, db: Session = Depends(get_db), user: User = Depends(require("integrations:manage"))):
    c = db.get(Connector, connector_id)
    if c is None:
        raise HTTPException(404, "Connector not found")
    db.delete(c)
    db.commit()
    record(db, user, "connector.delete", connector_id, {"name": c.name})
    return Response(status_code=204)


@router.post("/connectors/{connector_id}/test")
def test_connector(connector_id: str, db: Session = Depends(get_db), _: User = Depends(require("integrations:manage"))):
    from app.services.connectors import run

    c = db.get(Connector, connector_id)
    if c is None:
        raise HTTPException(404, "Connector not found")
    result = run(db, c, dry=True)
    db.rollback()  # a test never changes state
    return result


@router.post("/connectors/{connector_id}/run")
def run_connector_now(connector_id: str, db: Session = Depends(get_db), user: User = Depends(require("integrations:manage"))):
    from app.workers.tasks import run_connector

    if db.get(Connector, connector_id) is None:
        raise HTTPException(404, "Connector not found")
    task = run_connector.delay(connector_id)
    record(db, user, "connector.run", connector_id)
    return {"task_id": task.id, "status": "queued"}


# --------------------------------------------------------------------------- exports (ERP / CRM)
SCALARS = (str, int, float, bool)


def export_rows(docs: list[Document]) -> tuple[list[str], list[dict]]:
    """Flatten extracted data for spreadsheets/ERP imports; lists become JSON strings."""
    base = ["document_id", "filename", "doc_type", "risk_level", "review_status", "processed_at"]
    rows, extra = [], []
    for d in docs:
        data = (d.extracted or {}).get("data") or {}
        custom = (d.extracted or {}).get("custom") or {}
        row = {"document_id": d.id, "filename": d.filename, "doc_type": d.doc_type, "risk_level": d.risk_level,
               "review_status": d.review_status, "processed_at": d.processed_at.isoformat() if d.processed_at else ""}
        for k, v in {**data, **{f"custom.{k}": v for k, v in custom.items()}}.items():
            row[k] = v if (v is None or isinstance(v, SCALARS)) else json.dumps(v, ensure_ascii=False)
            if k not in extra:
                extra.append(k)
        rows.append(row)
    return base + extra, rows


@router.get("/exports/extracted.csv")
def export_csv(doc_type: str | None = None, review_status: str | None = None, db: Session = Depends(get_db),
               user: User = Depends(require("exports:read"))):
    stmt = select(Document).where(Document.status == "completed", visible_filter(user)).order_by(Document.created_at.desc())
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if review_status:
        stmt = stmt.where(Document.review_status == review_status)
    columns, rows = export_rows(db.scalars(stmt).all())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    record(db, user, "export.csv", doc_type or "all", {"rows": len(rows)})
    name = f"docintel-{doc_type or 'all'}-{datetime.now(UTC):%Y%m%d}.csv"
    return StreamingResponse(iter(["﻿" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/exports/extracted.json")
def export_json(doc_type: str | None = None, limit: int = Query(500, le=5000), db: Session = Depends(get_db),
                user: User = Depends(require("exports:read"))):
    stmt = select(Document).where(Document.status == "completed", visible_filter(user)).order_by(Document.created_at.desc()).limit(limit)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    return [{"document_id": d.id, "filename": d.filename, "doc_type": d.doc_type, "risk_level": d.risk_level,
             "review_status": d.review_status, "extracted": d.extracted} for d in db.scalars(stmt)]


# --------------------------------------------------------------------------- Slack slash command (/docintel <question>)
@router.post("/slack/command")
async def slack_command(request: Request):
    from app.services.settings_store import get_setting
    from app.services.slack import safe_response_url, verify_signature
    from app.workers.tasks import slack_answer

    body = await request.body()
    secret = get_setting("slack_signing_secret")
    if not verify_signature(secret, request.headers.get("X-Slack-Request-Timestamp"), body, request.headers.get("X-Slack-Signature")):
        raise HTTPException(401, "Invalid Slack signature")
    form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
    question, response_url = form.get("text", "").strip(), form.get("response_url")
    if not question:
        return {"response_type": "ephemeral", "text": "Ask a question, e.g. `/docintel Which contracts auto-renew?`"}
    if not safe_response_url(response_url):
        raise HTTPException(400, "Invalid response_url")
    slack_answer.delay(question, response_url, form.get("user_name", ""))
    return {"response_type": "ephemeral", "text": f"🔎 Searching your documents for: _{question}_ — the answer will appear here shortly."}
