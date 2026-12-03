"""Outbound notifications to Slack and Microsoft Teams (incoming webhooks / Teams Workflows)."""

import logging

import httpx

from app.config import settings

log = logging.getLogger(__name__)
CHANNELS = ("slack", "teams")


def doc_url(document_id: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/documents/{document_id}"


def slack_payload(title: str, text: str, url: str | None, facts: dict | None) -> dict:
    lines = [f"*{title}*", text] + [f"• *{k}:* {v}" for k, v in (facts or {}).items()]
    if url:
        lines.append(f"<{url}|Open in DocIntel>")
    return {"text": "\n".join(line for line in lines if line)}


def teams_payload(title: str, text: str, url: str | None, facts: dict | None) -> dict:
    body = [
        {"type": "TextBlock", "size": "Medium", "weight": "Bolder", "text": title, "wrap": True},
        {"type": "TextBlock", "text": text, "wrap": True},
    ]
    if facts:
        body.append({"type": "FactSet", "facts": [{"title": str(k), "value": str(v)} for k, v in facts.items()]})
    card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4", "body": body}
    if url:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open in DocIntel", "url": url}]
    return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}


def send(channel: str, title: str, text: str, url: str | None = None, facts: dict | None = None) -> dict:
    from app.services.settings_store import get_setting

    if channel not in CHANNELS:
        return {"ok": False, "error": f"unknown channel {channel}"}
    hook = get_setting(f"{channel}_webhook_url")
    if not hook:
        return {"ok": False, "skipped": True, "error": f"{channel.title()} webhook is not configured"}
    if not hook.startswith("https://"):
        return {"ok": False, "error": "webhook URL must use https"}
    payload = slack_payload(title, text, url, facts) if channel == "slack" else teams_payload(title, text, url, facts)
    try:
        r = httpx.post(hook, json=payload, timeout=10)
        return {"ok": r.is_success, "status_code": r.status_code}
    except httpx.HTTPError as exc:
        log.warning("%s notification failed: %s", channel, exc)
        return {"ok": False, "error": str(exc)}


def broadcast(title: str, text: str, url: str | None = None, facts: dict | None = None) -> list[dict]:
    """Send to every configured channel; unconfigured channels are skipped silently."""
    return [r | {"channel": c} for c in CHANNELS if not (r := send(c, title, text, url, facts)).get("skipped")]
