"""Pull-based ingestion connectors: S3-compatible buckets, IMAP mailboxes, watched folders, Google Drive
(service account) and Microsoft 365 — SharePoint document libraries and OneDrive (Microsoft Graph, app-only).

Each run ingests new or changed files (tracked by id + content hash/etag), at most MAX_PER_RUN per run.
Secrets (keys, passwords, service-account JSON, client secrets) are encrypted at rest.
"""

import email
import email.policy
import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from app.config import settings
from app.security.crypto import decrypt, encrypt
from app.security.rbac import User

log = logging.getLogger(__name__)

KINDS = ("s3", "imap", "folder", "gdrive", "m365")
REQUIRED = {
    "s3": ["endpoint", "access_key", "secret_key", "bucket"],
    "imap": ["host", "username", "password"],
    "folder": ["path"],
    "gdrive": ["folder_id", "service_account_json"],
    "m365": ["tenant_id", "client_id", "client_secret"],
}
SECRETS = {"s3": ["secret_key"], "imap": ["password"], "folder": [], "gdrive": ["service_account_json"], "m365": ["client_secret"]}
MAX_SEEN = 5000
MAX_PER_RUN = 50
MAX_FILE_BYTES = 100 * 1024 * 1024

GOOGLE_EXPORTS = {  # native Google formats → exported as PDF
    "application/vnd.google-apps.document": ".pdf",
    "application/vnd.google-apps.spreadsheet": ".pdf",
    "application/vnd.google-apps.presentation": ".pdf",
}
_ID = re.compile(r"^[A-Za-z0-9_\-.!]+$")
_SITE = re.compile(r"^[A-Za-z0-9.-]+\.sharepoint\.com(/[A-Za-z0-9_\-./ %]+)?$")
_UPN = re.compile(r"^[^@\s/]+@[A-Za-z0-9.-]+$")


class ConnectorError(ValueError):
    pass


# ----------------------------------------------------------------------------- config helpers (pure)
def validate_config(kind: str, config: dict) -> dict:
    if kind not in KINDS:
        raise ConnectorError(f"kind must be one of {', '.join(KINDS)}")
    missing = [k for k in REQUIRED[kind] if not str(config.get(k, "")).strip()]
    if missing:
        raise ConnectorError(f"missing settings: {', '.join(missing)}")
    if kind == "folder":
        resolve_folder(config["path"])  # raises if outside the inbox root
    if kind == "gdrive":
        if not _ID.match(str(config["folder_id"]).strip()):
            raise ConnectorError("folder_id must be the ID from the Drive folder URL (…/folders/<id>)")
        sa = str(config["service_account_json"]).strip()
        if sa and sa != "••••••":
            try:
                info = json.loads(sa)
                assert info.get("client_email") and info.get("private_key")
            except Exception as exc:  # noqa: BLE001
                raise ConnectorError("service_account_json must be the JSON key file of a Google service account") from exc
    if kind == "m365":
        if not _ID.match(str(config["tenant_id"]).strip()) or not _ID.match(str(config["client_id"]).strip()):
            raise ConnectorError("tenant_id and client_id must be the IDs from the Entra ID app registration")
        site, user, drive = (str(config.get(k, "")).strip() for k in ("site", "user", "drive_id"))
        if not (site or user or drive):
            raise ConnectorError("set one of: site (SharePoint), user (OneDrive owner) or drive_id")
        if site and not _SITE.match(site.removeprefix("https://")):
            raise ConnectorError("site must look like contoso.sharepoint.com/sites/Finance")
        if user and not _UPN.match(user):
            raise ConnectorError("user must be the OneDrive owner's sign-in name, e.g. ana@contoso.com")
        if drive and not _ID.match(drive):
            raise ConnectorError("drive_id contains invalid characters")
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in config.items()}


def protect(kind: str, config: dict, previous: dict | None = None) -> dict:
    """Encrypt secret fields; an empty secret on update keeps the previous value."""
    out = dict(config)
    for k in SECRETS[kind]:
        if not out.get(k) and previous and previous.get(k):
            out[k] = previous[k]
        elif out.get(k):
            out[k] = encrypt(str(out[k]))
    return out


def reveal(kind: str, config: dict) -> dict:
    return {k: (decrypt(v) if k in SECRETS.get(kind, []) and isinstance(v, str) else v) for k, v in config.items()}


def public_config(kind: str, config: dict) -> dict:
    return {k: ("••••••" if k in SECRETS.get(kind, []) and v else v) for k, v in config.items()}


def resolve_folder(path: str) -> Path:
    root = Path(settings.inbox_dir).resolve()
    target = (root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if target != root and root not in target.parents:
        raise ConnectorError(f"folder must be inside {root}")
    return target


def extract_attachments(raw_email: bytes) -> list[tuple[str, bytes]]:
    """Return (filename, bytes) for every attachment in an RFC 822 message."""
    msg = email.message_from_bytes(raw_email, policy=email.policy.default)
    out = []
    for part in msg.iter_attachments():
        name = part.get_filename()
        data = part.get_payload(decode=True)
        if name and data:
            out.append((name, data))
    return out


def remember(state: dict, key: str) -> None:
    seen = state.setdefault("seen", [])
    seen.append(key)
    if len(seen) > MAX_SEEN:
        del seen[: len(seen) - MAX_SEEN]


# ----------------------------------------------------------------------------- runners
def _ingest(db, connector, filename: str, data: bytes, result: dict) -> None:
    from fastapi import HTTPException

    from app.api.documents import ingest_bytes

    user = User(id=f"connector:{connector.id}", username=f"connector:{connector.name}", roles=["analyst"])
    try:
        r = ingest_bytes(db, user, filename, data, connector.kind)
        result["duplicates" if r.duplicate else "ingested"] += 1
    except HTTPException as exc:  # unsupported type, too large…
        result["skipped"] += 1
        result["errors"].append(f"{filename}: {exc.detail}")


def _s3_client(cfg: dict):
    from minio import Minio

    endpoint = cfg["endpoint"].replace("https://", "").replace("http://", "").rstrip("/")
    secure = str(cfg.get("secure", cfg["endpoint"].startswith("https"))).lower() in ("true", "1", "yes")
    return Minio(endpoint, access_key=cfg["access_key"], secret_key=cfg["secret_key"], secure=secure, region=cfg.get("region") or None)


def _run_s3(db, c, cfg: dict, result: dict, dry: bool) -> None:
    client = _s3_client(cfg)
    seen = set(c.state.get("seen", []))
    for obj in client.list_objects(cfg["bucket"], prefix=cfg.get("prefix") or None, recursive=True):
        if obj.is_dir:
            continue
        key = f"{obj.object_name}:{obj.etag}"
        if key in seen:
            continue
        result["found"] += 1
        if dry or result["ingested"] + result["skipped"] >= MAX_PER_RUN:
            continue
        resp = client.get_object(cfg["bucket"], obj.object_name)
        try:
            data = resp.read()
        finally:
            resp.close()
            resp.release_conn()
        _ingest(db, c, Path(obj.object_name).name, data, result)
        remember(c.state, key)


def _run_imap(db, c, cfg: dict, result: dict, dry: bool) -> None:
    import imaplib

    use_ssl = str(cfg.get("ssl", "true")).lower() not in ("false", "0", "no")
    port = int(cfg.get("port") or (993 if use_ssl else 143))
    conn = imaplib.IMAP4_SSL(cfg["host"], port, timeout=30) if use_ssl else imaplib.IMAP4(cfg["host"], port, timeout=30)
    try:
        conn.login(cfg["username"], cfg["password"])
        conn.select(cfg.get("folder") or "INBOX")
        _typ, ids = conn.search(None, "UNSEEN")
        ids = ids[0].split() if ids and ids[0] else []
        result["found"] = len(ids)
        if dry:
            return
        for msg_id in ids[:MAX_PER_RUN]:
            _typ, parts = conn.fetch(msg_id, "(RFC822)")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
            for name, data in extract_attachments(raw):
                _ingest(db, c, name, data, result)
            conn.store(msg_id, "+FLAGS", "\\Seen")
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


def _run_folder(db, c, cfg: dict, result: dict, dry: bool) -> None:
    folder = resolve_folder(cfg["path"])
    folder.mkdir(parents=True, exist_ok=True)
    done = folder / "processed"
    files = [p for p in sorted(folder.iterdir()) if p.is_file() and not p.name.startswith(".")]
    result["found"] = len(files)
    if dry:
        return
    done.mkdir(exist_ok=True)
    for p in files[:MAX_PER_RUN]:
        _ingest(db, c, p.name, p.read_bytes(), result)
        p.replace(done / p.name)


# ----------------------------------------------------------------------------- cloud drives (REST over httpx)
def _http():
    import httpx

    return httpx.Client(timeout=60, follow_redirects=True)  # httpx drops Authorization on cross-host redirects


def _ingest_listing(db, c, items: list[dict], fetch, result: dict, dry: bool) -> None:
    """items: [{key, name, size}] — ingest the ones not seen before using fetch(item) -> bytes."""
    seen = set(c.state.get("seen", []))
    for item in items:
        if item["key"] in seen:
            continue
        result["found"] += 1
        if dry or result["ingested"] + result["skipped"] + result["duplicates"] >= MAX_PER_RUN:
            continue
        if (item.get("size") or 0) > MAX_FILE_BYTES:
            result["skipped"] += 1
            result["errors"].append(f"{item['name']}: larger than {MAX_FILE_BYTES // 2**20} MB")
            remember(c.state, item["key"])
            continue
        _ingest(db, c, item["name"], fetch(item), result)
        remember(c.state, item["key"])


def google_token(sa: dict, http) -> str:
    import jwt

    now = int(time.time())
    token_uri = sa.get("token_uri") or "https://oauth2.googleapis.com/token"
    if not token_uri.startswith("https://oauth2.googleapis.com/"):
        raise ConnectorError("unexpected token_uri in the service-account key")
    assertion = jwt.encode(
        {"iss": sa["client_email"], "scope": "https://www.googleapis.com/auth/drive.readonly", "aud": token_uri,
         "iat": now, "exp": now + 3600},
        sa["private_key"], algorithm="RS256",
    )
    r = http.post(token_uri, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
    if r.status_code != 200:
        raise ConnectorError(f"Google rejected the service account ({r.status_code}): {r.text[:200]}")
    return r.json()["access_token"]


def _run_gdrive(db, c, cfg: dict, result: dict, dry: bool) -> None:
    api = "https://www.googleapis.com/drive/v3/files"
    with _http() as http:
        headers = {"Authorization": f"Bearer {google_token(json.loads(cfg['service_account_json']), http)}"}
        items, page = [], None
        while True:
            params = {"q": f"'{cfg['folder_id']}' in parents and trashed = false", "pageSize": 200,
                      "fields": "nextPageToken, files(id, name, mimeType, md5Checksum, modifiedTime, size)",
                      "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if page:
                params["pageToken"] = page
            r = http.get(api, params=params, headers=headers)
            if r.status_code != 200:
                raise ConnectorError(f"Drive listing failed ({r.status_code}): {r.text[:200]}")
            body = r.json()
            for f in body.get("files", []):
                mime = f.get("mimeType", "")
                if mime == "application/vnd.google-apps.folder" or (mime.startswith("application/vnd.google-apps.") and mime not in GOOGLE_EXPORTS):
                    continue
                name = f["name"] + GOOGLE_EXPORTS.get(mime, "") if mime in GOOGLE_EXPORTS and not f["name"].endswith(".pdf") else f["name"]
                items.append({"key": f"{f['id']}:{f.get('md5Checksum') or f.get('modifiedTime')}", "id": f["id"], "name": name,
                              "mime": mime, "size": int(f.get("size") or 0)})
            page = body.get("nextPageToken")
            if not page:
                break

        def fetch(item: dict) -> bytes:
            if item["mime"] in GOOGLE_EXPORTS:
                r = http.get(f"{api}/{item['id']}/export", params={"mimeType": "application/pdf"}, headers=headers)
            else:
                r = http.get(f"{api}/{item['id']}", params={"alt": "media", "supportsAllDrives": "true"}, headers=headers)
            r.raise_for_status()
            return r.content

        _ingest_listing(db, c, items, fetch, result, dry)


def graph_token(cfg: dict, http) -> str:
    r = http.post(
        f"https://login.microsoftonline.com/{quote(cfg['tenant_id'], safe='')}/oauth2/v2.0/token",
        data={"client_id": cfg["client_id"], "client_secret": cfg["client_secret"], "grant_type": "client_credentials",
              "scope": "https://graph.microsoft.com/.default"},
    )
    if r.status_code != 200:
        raise ConnectorError(f"Microsoft Entra ID rejected the app credentials ({r.status_code}): {r.text[:200]}")
    return r.json()["access_token"]


def _graph_drive(cfg: dict, http, headers: dict) -> str:
    g = "https://graph.microsoft.com/v1.0"
    if cfg.get("drive_id"):
        return cfg["drive_id"]
    if cfg.get("user"):
        r = http.get(f"{g}/users/{quote(cfg['user'], safe='@')}/drive", headers=headers)
    else:
        host, _, path = cfg["site"].removeprefix("https://").partition("/")
        site = http.get(f"{g}/sites/{host}:/{quote(path)}" if path else f"{g}/sites/{host}", headers=headers)
        if site.status_code != 200:
            raise ConnectorError(f"SharePoint site not found or not permitted ({site.status_code})")
        r = http.get(f"{g}/sites/{site.json()['id']}/drive", headers=headers)
    if r.status_code != 200:
        raise ConnectorError(f"Could not open the document library ({r.status_code}): {r.text[:200]}")
    return r.json()["id"]


def _run_m365(db, c, cfg: dict, result: dict, dry: bool) -> None:
    g = "https://graph.microsoft.com/v1.0"
    with _http() as http:
        headers = {"Authorization": f"Bearer {graph_token(cfg, http)}"}
        drive = _graph_drive(cfg, http, headers)
        folder = cfg.get("folder_path", "").strip("/")
        url = f"{g}/drives/{drive}/root:/{quote(folder)}:/children" if folder else f"{g}/drives/{drive}/root/children"
        items = []
        while url:
            r = http.get(url, headers=headers, params=None if "$skiptoken" in url else {"$top": 200})
            if r.status_code != 200:
                raise ConnectorError(f"Listing failed ({r.status_code}): {r.text[:200]}")
            body = r.json()
            for f in body.get("value", []):
                if "file" in f:
                    items.append({"key": f"{f['id']}:{f.get('cTag') or f.get('eTag')}", "id": f["id"], "name": f["name"], "size": f.get("size", 0)})
            url = body.get("@odata.nextLink")
            if url and not url.startswith(g + "/"):
                raise ConnectorError("unexpected paging link from Microsoft Graph")

        def fetch(item: dict) -> bytes:
            r = http.get(f"{g}/drives/{drive}/items/{item['id']}/content", headers=headers)
            r.raise_for_status()
            return r.content

        _ingest_listing(db, c, items, fetch, result, dry)


RUNNERS = {"s3": _run_s3, "imap": _run_imap, "folder": _run_folder, "gdrive": _run_gdrive, "m365": _run_m365}


def run(db, connector, dry: bool = False) -> dict:
    """Run (or with dry=True, just test) a connector. Updates its status fields."""
    result = {"found": 0, "ingested": 0, "duplicates": 0, "skipped": 0, "errors": []}
    cfg = reveal(connector.kind, connector.config or {})
    connector.state = dict(connector.state or {})
    try:
        RUNNERS[connector.kind](db, connector, cfg, result, dry)
        status, error = "ok", None
    except Exception as exc:  # noqa: BLE001
        log.warning("connector %s failed: %s", connector.name, exc)
        status, error = "error", str(exc)[:500]
        result["errors"].append(error)
    if not dry:
        connector.last_run_at = datetime.now(UTC)
        connector.last_status, connector.last_error = status, error
        connector.items_ingested = (connector.items_ingested or 0) + result["ingested"]
    result["status"] = status
    return result
