"""Live datasets: tabular data fetched from a link, a JSON API or a read-only SQL query.

The Data analysis page sends the source description; the server fetches it and returns the bytes as CSV or XLSX for
the page's own parser. Fetching on the server means browser CORS rules don't apply and SQL credentials never leave
the server: connections are configured by the admin in LIVE_SQL_CONNECTIONS and the browser only names one.

Safety:
- links and APIs: http(s) only; every redirect hop must resolve to a public IP (no SSRF into the Docker network or
  cloud metadata) unless LIVE_ALLOW_PRIVATE_URLS is set; custom headers are dropped on cross-host redirects; downloads
  are size-capped while streaming.
- SQL: one SELECT/WITH statement, checked with string literals and comments removed; write and admin keywords are
  refused; PostgreSQL and MySQL sessions are read-only at the database level, with a statement timeout. Use a database
  login that can only read, as the last line of defence (SQL Server has no read-only session mode).
"""

from __future__ import annotations

import csv
import datetime as dt
import decimal
import io
import ipaddress
import json
import re
import socket
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.config import settings


class LiveDataError(ValueError):
    """A problem the user can fix (bad link, private sheet, refused query...). The message is shown as is."""


@dataclass
class Payload:
    ext: str  # "csv" or "xlsx": how the page should parse `data`
    data: bytes
    rows: int | None  # known for JSON and SQL; the page counts CSV/XLSX rows itself
    truncated: bool
    source: str  # host name or connection name, for display and audit
    note: str = ""


SQL_DIALECTS = {"postgresql": "PostgreSQL", "mysql": "MySQL", "mariadb": "MariaDB", "mssql": "SQL Server"}
_UA = "DocIntel-live-data/1.0"


# ----------------------------------------------------------------------------- links
def normalize_link(url: str) -> str:
    """Turn share/view links of common services into direct download links."""
    p = urlparse(url.strip())
    host = (p.hostname or "").lower()
    query = dict(parse_qsl(p.query, keep_blank_values=True))
    if host == "docs.google.com":
        m = re.match(r"^/spreadsheets/d/(e/)?([A-Za-z0-9_-]+)", p.path)
        if m and m.group(1):  # "Publish to web" link
            if p.path.endswith("/pub") and "output" in query:
                return url.strip()
            return f"https://docs.google.com/spreadsheets/d/e/{m.group(2)}/pub?output=xlsx"
        if m:  # normal sharing link: the whole workbook, every sheet
            return f"https://docs.google.com/spreadsheets/d/{m.group(2)}/export?format=xlsx"
    if host == "github.com":
        m = re.match(r"^/([^/]+)/([^/]+)/blob/(.+)$", p.path)
        if m:
            return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}"
    if host == "dropbox.com" or host.endswith(".dropbox.com"):
        query["dl"] = "1"
        return urlunparse(p._replace(query=urlencode(query)))
    if host.endswith(".sharepoint.com"):
        query["download"] = "1"
        return urlunparse(p._replace(query=urlencode(query)))
    if host == "onedrive.live.com" and p.path.startswith("/redir"):
        return urlunparse(p._replace(path="/download" + p.path[len("/redir"):]))
    return url.strip()


def check_url(url: str) -> None:
    """Refuse non-http(s) URLs, credentials in URLs and (unless allowed) hosts that resolve to non-public IPs."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise LiveDataError("Only http:// and https:// links are allowed")
    if p.username or p.password:
        raise LiveDataError("Don't put a user name or password in the link; use a header (REST API source) instead")
    if settings.live_allow_private_urls:
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise LiveDataError(f"Can't find the server {p.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise LiveDataError(
                f"{p.hostname} is on a private or internal network, which live datasets can't reach by default "
                "(an admin can allow it with LIVE_ALLOW_PRIVATE_URLS=true)"
            )


def fetch(url: str, headers: dict[str, str] | None = None, *, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str]:
    """GET a URL with SSRF checks on every redirect hop and a streaming size cap. Returns (body, content type)."""
    headers = dict(headers or {})
    origin = urlparse(url).hostname
    max_bytes = settings.live_max_mb * 1024 * 1024
    try:
        with httpx.Client(follow_redirects=False, timeout=settings.live_timeout_s, transport=transport, headers={"User-Agent": _UA}) as client:
            for _ in range(8):
                check_url(url)
                hop = headers if urlparse(url).hostname == origin else {}  # never leak an API key to another host
                with client.stream("GET", url, headers=hop) as r:
                    if r.is_redirect and r.next_request is not None:
                        url = str(r.next_request.url)
                        continue
                    if r.status_code >= 400:
                        raise LiveDataError(_http_hint(r.status_code))
                    if int(r.headers.get("content-length") or 0) > max_bytes:
                        raise LiveDataError(f"The data is larger than the {settings.live_max_mb} MB limit for live datasets")
                    body = bytearray()
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) > max_bytes:
                            raise LiveDataError(f"The data is larger than the {settings.live_max_mb} MB limit for live datasets")
                    return bytes(body), r.headers.get("content-type", "")
    except httpx.TimeoutException as exc:
        raise LiveDataError(f"The source didn't answer within {settings.live_timeout_s:g} seconds") from exc
    except httpx.HTTPError as exc:
        raise LiveDataError(f"Couldn't reach the source: {exc}") from exc
    raise LiveDataError("The link redirected too many times")


def _http_hint(code: int) -> str:
    if code in (401, 403):
        return f"The source refused access (HTTP {code}). Share it so anyone with the link can view it, or add the right key header."
    if code == 404:
        return "Nothing was found at that link (HTTP 404). Check the address."
    return f"The source answered with an error (HTTP {code})"


def sniff(data: bytes, content_type: str) -> str:
    """'xlsx' | 'csv' | 'json' (by content), or raise a LiveDataError explaining what came back instead."""
    head = data[:4096]
    ctype = content_type.lower()
    if not data.strip():
        raise LiveDataError("The source returned no data")
    if head.startswith(b"PK\x03\x04"):
        if b"[Content_Types].xml" in head or b"xl/" in head or "spreadsheet" in ctype:
            return "xlsx"
        raise LiveDataError("The link returned a zip file that isn't an Excel workbook")
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        raise LiveDataError("That's an old .xls workbook. Save it as .xlsx or CSV, or use a Google Sheets/OneDrive link.")
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if "html" in ctype or text.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        raise LiveDataError(
            "The link returned a web page, not data. For Google Sheets, share it as 'Anyone with the link' or use "
            "File → Share → Publish to web; for OneDrive, SharePoint or Dropbox use a direct download link."
        )
    if "json" in ctype or text.startswith((b"{", b"[")):
        return "json"
    if b"\x00" in head:
        raise LiveDataError("The link didn't return CSV, Excel or JSON data")
    return "csv"


def link_payload(url: str) -> Payload:
    target = normalize_link(url)
    data, ctype = fetch(target)
    host = urlparse(target).hostname or ""
    kind = sniff(data, ctype)
    if kind == "json":
        return json_payload(data, None, host)
    return Payload(kind, data, None, False, host)


_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}$")
_RESERVED_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "upgrade", "te", "trailer", "proxy-authorization"}


def api_payload(url: str, header_name: str | None, header_value: str | None, records_path: str | None) -> Payload:
    headers = {"Accept": "application/json, text/csv;q=0.9, */*;q=0.5"}
    if header_name:
        if not _HEADER_NAME.match(header_name) or header_name.lower() in _RESERVED_HEADERS:
            raise LiveDataError(f"'{header_name}' can't be used as a header name")
        if header_value is None or any(ch in header_value for ch in "\r\n\x00"):
            raise LiveDataError("The header value can't contain line breaks")
        headers[header_name] = header_value
    data, ctype = fetch(url.strip(), headers)
    host = urlparse(url.strip()).hostname or ""
    kind = sniff(data, ctype)
    if kind == "json":
        return json_payload(data, records_path, host)
    return Payload(kind, data, None, False, host)  # an API may serve CSV or Excel too


# ----------------------------------------------------------------------------- JSON APIs
_RECORD_KEYS = ("data", "items", "results", "records", "rows", "value", "entries", "list")


def find_records(obj, path: str | None = None) -> list:
    """The list of records in a JSON document: at `path` (dot-separated, numbers index lists) or found automatically."""
    if path:
        for part in [x for x in path.strip().split(".") if x]:
            if isinstance(obj, dict) and part in obj:
                obj = obj[part]
            elif isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
                obj = obj[int(part)]
            else:
                raise LiveDataError(f"'{path}' wasn't found in the JSON")
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        queue = [(obj, 0)]
        while queue:
            node, depth = queue.pop(0)
            keys = sorted(node, key=lambda k: (str(k).lower() not in _RECORD_KEYS, 0))
            for k in keys:
                v = node[k]
                if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:20]):
                    return v
            for k in keys:
                if isinstance(node[k], dict) and depth < 3:
                    queue.append((node[k], depth + 1))
        return [obj]  # a single object becomes one row
    raise LiveDataError("The JSON has no list of records")


def flatten(rec, prefix: str = "", out: dict | None = None, depth: int = 0) -> dict:
    """{'a': {'b': 1}, 'c': [1, 2]} → {'a.b': 1, 'c': '1, 2'}; deeper or mixed structures become JSON text."""
    out = {} if out is None else out
    if not isinstance(rec, dict):
        out[prefix.rstrip(".") or "value"] = rec
        return out
    for k, v in rec.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and depth < 4 and v:
            flatten(v, key + ".", out, depth + 1)
        elif isinstance(v, list) and all(not isinstance(x, (dict, list)) for x in v):
            out[key] = ", ".join("" if x is None else str(x) for x in v)
        else:
            out[key] = v
    return out


def json_payload(data: bytes, path: str | None, source: str) -> Payload:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LiveDataError(f"The response isn't valid JSON ({exc})") from exc
    records = find_records(obj, path)
    flat = (flatten(r) for r in records)
    header: dict[str, None] = {}
    rows: list[dict] = []
    for r in flat:
        if len(rows) >= settings.live_max_rows:
            break
        rows.append(r)
        for k in r:
            if k not in header and len(header) < 500:
                header[k] = None
    cols = list(header)
    body, n, _ = rows_to_csv(cols, ([r.get(c) for c in cols] for r in rows), settings.live_max_rows)
    return Payload("csv", body, n, len(records) > n, source, "" if rows else "The JSON list is empty")


# ----------------------------------------------------------------------------- CSV output
def cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, dt.datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return format(v, "f")
    if isinstance(v, float):
        return repr(v) if v == v else ""
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"<binary, {len(bytes(v))} bytes>"
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, ensure_ascii=False, default=str)[:5000]
    if isinstance(v, uuid.UUID):
        return str(v)
    return str(v)


def rows_to_csv(columns: Sequence[str], rows: Iterable[Sequence], max_rows: int) -> tuple[bytes, int, bool]:
    """Write a header and up to max_rows rows as UTF-8 CSV. Returns (bytes, rows written, more rows existed)."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    names, seen = [], set()
    for i, c in enumerate(columns):  # blank or repeated names would confuse the page's column profiles
        name = str(c or "").strip() or f"column_{i + 1}"
        base, k = name, 2
        while name.lower() in seen:
            name, k = f"{base}_{k}", k + 1
        seen.add(name.lower())
        names.append(name)
    w.writerow(names)
    n, more = 0, False
    for r in rows:
        if n >= max_rows:
            more = True
            break
        w.writerow([cell(v) for v in r])
        n += 1
    return buf.getvalue().encode("utf-8"), n, more


# ----------------------------------------------------------------------------- SQL
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|upsert|drop|alter|create|truncate|grant|revoke|copy|call|exec|execute|lock|vacuum|"
    r"reindex|cluster|refresh|set|reset|attach|detach|pragma|into|load|handler|rename|use|begin|commit|rollback|savepoint|"
    r"prepare|deallocate|listen|notify|unlisten|discard|declare|kill|shutdown|backup|restore|dbcc|bulk|openrowset|"
    r"opendatasource|openquery|openxml|xp_\w+|sp_\w+|pg_sleep\w*|pg_read_file|pg_read_binary_file|pg_ls_dir|pg_terminate_backend|"
    r"pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|pg_switch_wal|pg_promote|pg_create_\w+|pg_drop_\w+|pg_file_write|"
    r"set_config|lo_import|lo_export|lo_\w+|dblink\w*|sleep|benchmark|load_file|outfile|dumpfile|waitfor|"
    r"deny|reconfigure|checkpoint|revert|setuser|dump|readtext|writetext|updatetext|trigger)\b",
    re.IGNORECASE,
)
_LOCKING = re.compile(r"\bfor\s+(update|share|no\s+key\s+update|key\s+share)\b", re.IGNORECASE)


def _strip_sql(q: str, dialect: str | None = None) -> str:
    """Replace comments, string literals and quoted identifiers with blanks so keyword checks only see SQL code.

    Where databases disagree, the rules lean towards showing more of the text to the keyword check (stricter), and the
    quoting styles of one database are only honoured for that database."""
    pg, my, ms = dialect in (None, "postgresql"), dialect in (None, "mysql", "mariadb"), dialect in (None, "mssql")
    if my and "/*!" in q:
        raise LiveDataError("MySQL executable comments (/*! ... */) aren't allowed")
    out, i, n = [], 0, len(q)
    while i < n:
        c, nxt = q[i], q[i + 1] if i + 1 < n else ""
        if c == "-" and nxt == "-" and (i + 2 >= n or q[i + 2].isspace()):  # MySQL needs the space; others accept it
            j = q.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
        elif c == "/" and nxt == "*":
            j = q.find("*/", i + 2)
            if j < 0:
                raise LiveDataError("The query has an unclosed /* comment")
            i = j + 2
            out.append(" ")
        elif c in ("'", '"') or (c == "`" and my):
            j, esc = i + 1, (c == "'" and pg and i > 0 and q[i - 1] in "eE") or (c in "'\"" and my and dialect is not None)
            while j < n:
                if esc and q[j] == "\\":
                    j += 2
                    continue
                if q[j] == c:
                    if j + 1 < n and q[j + 1] == c:  # doubled quote inside the literal
                        j += 2
                        continue
                    break
                j += 1
            if j >= n:
                raise LiveDataError("The query has an unclosed quote")
            out.append(" 'x' " if c == "'" else " ident ")
            i = j + 1
        elif c == "[" and ms:  # SQL Server [identifier]
            j = q.find("]", i)
            if j < 0:
                raise LiveDataError("The query has an unclosed [")
            out.append(" ident ")
            i = j + 1
        elif c == "$" and pg:  # PostgreSQL $tag$ ... $tag$
            m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", q[i:])
            if not m:
                out.append(c)
                i += 1
                continue
            j = q.find(m.group(0), i + len(m.group(0)))
            if j < 0:
                raise LiveDataError("The query has an unclosed $$ string")
            out.append(" 'x' ")
            i = j + len(m.group(0))
        else:
            out.append(c)
            i += 1
    return "".join(out)


def check_select_only(query: str, dialect: str | None = None) -> str:
    """Return the query (without a trailing ';') if it is a single read-only SELECT/WITH statement; else raise."""
    q = query.strip()
    if not q:
        raise LiveDataError("Write a SELECT query")
    if len(q) > 20_000:
        raise LiveDataError("The query is longer than 20,000 characters")
    code = _strip_sql(q, dialect).strip()
    while code.endswith(";"):
        code = code[:-1].rstrip()
        q = q.rstrip().rstrip(";").rstrip()
    if ";" in code:
        raise LiveDataError("Only one statement is allowed (remove the extra ';')")
    first = re.match(r"[\s(]*([A-Za-z]+)", code)
    if not first or first.group(1).lower() not in ("select", "with"):
        raise LiveDataError("Only read-only queries are allowed: start with SELECT or WITH")
    bad = _FORBIDDEN.search(code) or _LOCKING.search(code)
    if bad:
        raise LiveDataError(f"'{bad.group(0).strip()}' isn't allowed in a live-data query, which may only read data")
    return q


def _dialect_of(url: str) -> str:
    return url.split(":", 1)[0].split("+", 1)[0].lower()


def sql_connections() -> list[dict]:
    """Configured connections as {name, dialect, label}; the URLs (with passwords) are never returned."""
    out = []
    for name, url in sorted(settings.live_sql_connections.items()):
        dialect = _dialect_of(url)
        out.append({"name": name, "dialect": dialect, "label": SQL_DIALECTS.get(dialect, dialect), "supported": dialect in SQL_DIALECTS})
    return out


def connection_dialect(name: str) -> str:
    url = settings.live_sql_connections.get(name)
    if not url:
        raise LiveDataError(f"There's no SQL connection named '{name}'")
    dialect = _dialect_of(url)
    if dialect not in SQL_DIALECTS:
        raise LiveDataError(f"Connection '{name}' uses {dialect}; live datasets support {', '.join(SQL_DIALECTS.values())}")
    return dialect


@lru_cache(maxsize=16)
def _engine(name: str):
    from sqlalchemy import create_engine, event

    dialect = connection_dialect(name)
    url = settings.live_sql_connections[name]
    ms, secs = int(settings.live_timeout_s * 1000), max(5, int(settings.live_timeout_s))
    if dialect == "postgresql":
        args = {"options": f"-c default_transaction_read_only=on -c statement_timeout={ms}", "connect_timeout": 15}
    elif dialect in ("mysql", "mariadb"):
        args = {"connect_timeout": 15, "read_timeout": secs, "write_timeout": secs}
    else:
        args = {"login_timeout": 15, "timeout": secs}
    engine = create_engine(url, connect_args=args, pool_size=2, max_overflow=2, pool_pre_ping=True, pool_recycle=1800)
    if dialect in ("mysql", "mariadb"):
        @event.listens_for(engine, "connect")
        def _read_only(dbapi_conn, _record):  # every pooled session is read-only
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            try:
                cur.execute(f"SET SESSION max_execution_time = {ms}")  # MySQL 5.7.8+; MariaDB uses max_statement_time
            except Exception:  # noqa: BLE001
                cur.execute(f"SET SESSION max_statement_time = {secs}")
            cur.close()
    return engine


def run_sql(name: str, query: str) -> Payload:
    q = check_select_only(query, connection_dialect(name))
    engine = _engine(name)
    try:
        raw = engine.raw_connection()
    except LiveDataError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LiveDataError(f"Couldn't connect to '{name}': {_first_line(exc)}") from exc
    try:
        cur = raw.cursor()
        cur.execute(q)  # no parameters: the drivers send the text as is (no % formatting)
        if not cur.description:
            raise LiveDataError("The query returned no result set")
        cols = [d[0] for d in cur.description]

        def batches():
            while True:
                chunk = cur.fetchmany(2000)
                if not chunk:
                    return
                yield from chunk

        body, n, more = rows_to_csv(cols, batches(), settings.live_max_rows)
        return Payload("csv", body, n, more, name, "" if n else "The query returned no rows")
    except LiveDataError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LiveDataError(f"The database refused the query: {_first_line(exc)}") from exc
    finally:
        try:
            raw.rollback()
        except Exception:  # noqa: BLE001
            pass
        raw.close()


def _first_line(exc: Exception) -> str:
    return (str(exc).strip().splitlines() or [type(exc).__name__])[0][:300]
