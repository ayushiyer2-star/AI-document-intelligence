"""ClamAV malware scanning via clamd (INSTREAM)."""

import io
import logging
from dataclasses import dataclass

from app.config import settings

log = logging.getLogger(__name__)


@dataclass
class ScanResult:
    clean: bool
    signature: str | None = None
    skipped: bool = False
    error: str | None = None


def scan_bytes(data: bytes) -> ScanResult:
    if not settings.clamav_enabled:
        return ScanResult(clean=True, skipped=True)
    try:
        import clamd

        cd = clamd.ClamdNetworkSocket(host=settings.clamav_host, port=settings.clamav_port, timeout=120)
        result = cd.instream(io.BytesIO(data))
        status, signature = result.get("stream", ("OK", None))
        if status == "FOUND":
            return ScanResult(clean=False, signature=signature)
        return ScanResult(clean=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("ClamAV scan unavailable: %s", exc)
        if settings.clamav_fail_closed:
            return ScanResult(clean=False, signature="scanner-unavailable", error=str(exc))
        # Fail-open (dev default) but record the error so it is visible on the document.
        return ScanResult(clean=True, skipped=True, error=str(exc))
