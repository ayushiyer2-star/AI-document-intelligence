"""Intelligent ingestion: file-type detection, validation, hashing, de-duplication. Pure logic."""

import hashlib
import mimetypes
from dataclasses import dataclass
from pathlib import PurePath

# kind -> extensions
SUPPORTED: dict[str, set[str]] = {
    "pdf": {".pdf"},
    "image": {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"},
    "office": {".docx", ".pptx", ".xlsx"},
    "markup": {".html", ".htm", ".md", ".adoc", ".xml"},
    "text": {".txt", ".csv", ".json", ".log"},
}

# Strong signatures only: these override a misleading extension
MAGIC: list[tuple[bytes, str]] = [
    (b"%PDF", "pdf"),
    (b"\x89PNG", "image"),
    (b"\xff\xd8\xff", "image"),
    (b"II*\x00", "image"),
    (b"MM\x00*", "image"),
]

BLOCKED_EXTENSIONS = {".exe", ".dll", ".bat", ".cmd", ".sh", ".ps1", ".js", ".vbs", ".msi", ".scr", ".jar"}


class IngestionError(ValueError):
    pass


@dataclass
class FileInfo:
    filename: str
    extension: str
    kind: str
    content_type: str
    sha256: str
    size: int


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_kind(filename: str, head: bytes) -> str:
    ext = PurePath(filename).suffix.lower()
    if ext in BLOCKED_EXTENSIONS:
        raise IngestionError(f"File type {ext} is not allowed")
    by_ext = next((k for k, exts in SUPPORTED.items() if ext in exts), None)
    by_magic = next((k for sig, k in MAGIC if head.startswith(sig)), None)
    if by_magic:
        # e.g. a ".txt" that is really a PDF: trust the bytes, not the name
        return by_magic
    if by_ext == "office" and not head.startswith(b"PK\x03\x04"):
        raise IngestionError(f"{ext} file is corrupt or not a valid Office document")
    if by_ext:
        return by_ext
    raise IngestionError(f"Unsupported file type: {ext or 'unknown'}")


def assert_public_url(url: str) -> None:
    """Block SSRF: only http(s) URLs resolving to public IP addresses are allowed."""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise IngestionError("Only http(s) URLs are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise IngestionError(f"Cannot resolve host {parsed.hostname}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise IngestionError("URLs pointing to internal networks are not allowed")


def inspect(filename: str, data: bytes, max_bytes: int) -> FileInfo:
    if not data:
        raise IngestionError("Empty file")
    if len(data) > max_bytes:
        raise IngestionError(f"File exceeds {max_bytes // (1024 * 1024)} MB limit")
    safe_name = PurePath(filename.replace("\\", "/")).name or "document"
    kind = detect_kind(safe_name, data[:16])
    content_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    return FileInfo(
        filename=safe_name,
        extension=PurePath(safe_name).suffix.lower(),
        kind=kind,
        content_type=content_type,
        sha256=sha256(data),
        size=len(data),
    )
