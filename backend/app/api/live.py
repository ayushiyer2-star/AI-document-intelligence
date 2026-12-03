"""Live datasets for the Data analysis page: fetch a link, a JSON API or a read-only SQL query on the server.

Each call returns the data as base64 CSV or XLSX; the page parses, profiles and charts it as it does uploads, and
re-calls on its refresh timer. Links and APIs need `documents:write`; SQL needs `data:query` and may only use the
connections an admin configured in LIVE_SQL_CONNECTIONS (the browser never sees connection strings).
"""

import base64
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.security.auth import require
from app.security.ratelimit import check_rate
from app.security.rbac import User
from app.services import live_data
from app.services.live_data import LiveDataError, Payload

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/live", tags=["live data"])


class LinkSource(BaseModel):
    url: str = Field(min_length=8, max_length=4000, description="CSV/XLSX/JSON link, Google Sheets, OneDrive, SharePoint or Dropbox share link")


class ApiSource(BaseModel):
    url: str = Field(min_length=8, max_length=4000)
    header_name: str | None = Field(default=None, max_length=100, description="Optional auth header, e.g. Authorization or X-API-Key")
    header_value: str | None = Field(default=None, max_length=8000)
    records_path: str | None = Field(default=None, max_length=200, description="Dot path to the list of records, e.g. data.items")


class SqlSource(BaseModel):
    connection: str = Field(min_length=1, max_length=100)
    query: str = Field(min_length=1, max_length=20_000)


class LiveResult(BaseModel):
    ext: str
    data_b64: str
    bytes: int
    rows: int | None
    truncated: bool
    source: str
    note: str
    fetched_at: datetime


def _result(p: Payload) -> LiveResult:
    return LiveResult(ext=p.ext, data_b64=base64.b64encode(p.data).decode(), bytes=len(p.data), rows=p.rows, truncated=p.truncated,
                      source=p.source, note=p.note, fetched_at=datetime.now(UTC))


def _run(user: User, kind: str, fn, *args) -> LiveResult:
    check_rate(user.id, "live", settings.live_requests_per_minute, 60, "live-data refreshes")
    try:
        p = fn(*args)
    except LiveDataError as exc:
        _audit(user, kind, {"ok": False, "error": str(exc)[:300]})
        raise HTTPException(422, str(exc)) from exc
    _audit(user, kind, {"ok": True, "source": p.source, "bytes": len(p.data), "rows": p.rows})
    return _result(p)


@router.post("/link", response_model=LiveResult)
def fetch_link(body: LinkSource, user: User = Depends(require("documents:write"))):
    """Download a CSV/XLSX/JSON link (share links of Google Sheets, OneDrive, SharePoint, Dropbox and GitHub are converted)."""
    return _run(user, "link", live_data.link_payload, body.url)


@router.post("/api", response_model=LiveResult)
def fetch_api(body: ApiSource, user: User = Depends(require("documents:write"))):
    """Call a REST API (GET) and turn its JSON records into rows; nested fields become dotted columns."""
    return _run(user, "api", live_data.api_payload, body.url, body.header_name, body.header_value, body.records_path)


@router.get("/sql/connections")
def sql_connections(_: User = Depends(require("data:query"))):
    """The SQL connections this server offers (names and database types only)."""
    return live_data.sql_connections()


@router.post("/sql", response_model=LiveResult)
def fetch_sql(body: SqlSource, user: User = Depends(require("data:query"))):
    """Run one read-only SELECT/WITH query on a configured connection."""
    return _run(user, "sql", live_data.run_sql, body.connection, body.query)


def _audit(user: User, kind: str, details: dict) -> None:
    try:
        from app.api.audit import record
        from app.db import SessionLocal

        with SessionLocal() as db:
            record(db, user, f"live.{kind}", details.get("source", ""), details)
    except Exception as exc:  # noqa: BLE001
        log.debug("audit failed: %s", exc)
