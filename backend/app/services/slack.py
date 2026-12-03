"""Slack slash-command support: request signature verification and safe response URLs. Pure logic."""

import hashlib
import hmac
import time
from urllib.parse import urlparse

MAX_SKEW_SECONDS = 300


def verify_signature(secret: str, timestamp: str | None, body: bytes, signature: str | None, now: float | None = None) -> bool:
    """Implements Slack's v0 signing scheme (HMAC-SHA256 of 'v0:{timestamp}:{raw body}')."""
    if not secret or not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs((now if now is not None else time.time()) - ts) > MAX_SKEW_SECONDS:
        return False  # replay protection
    base = f"v0:{timestamp}:".encode() + body
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def safe_response_url(url: str | None) -> bool:
    """Only ever post answers back to Slack itself (prevents using the bot as an open relay)."""
    if not url:
        return False
    p = urlparse(url)
    return p.scheme == "https" and p.hostname == "hooks.slack.com"


def format_answer(question: str, answer: str, sources: list[dict], base_url: str) -> dict:
    lines = [f"*Q:* {question}", answer]
    if sources:
        lines.append("*Sources:*")
        for i, s in enumerate(sources[:4], start=1):
            page = f", p.{s['page']}" if s.get("page") else ""
            lines.append(f"[{i}] <{base_url.rstrip('/')}/documents/{s['document_id']}|{s.get('filename', 'document')}{page}>")
    return {"response_type": "in_channel", "text": "\n".join(lines)}
