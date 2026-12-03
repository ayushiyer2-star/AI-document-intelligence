"""Admin-editable integration settings, stored in PostgreSQL (secrets encrypted), with .env fallbacks."""

from app.config import settings
from app.security.crypto import decrypt, encrypt, mask

EDITABLE = {
    "slack_webhook_url": True,  # key -> is secret
    "teams_webhook_url": True,
    "slack_signing_secret": True,
}


def get_setting(key: str) -> str:
    from app.db import SessionLocal
    from app.models import AppSetting

    with SessionLocal() as db:
        row = db.get(AppSetting, key)
        if row is not None and row.value:
            return decrypt(row.value) if row.secret else row.value
    return str(getattr(settings, key, "") or "")


def set_setting(db, key: str, value: str) -> None:
    from app.models import AppSetting

    if key not in EDITABLE:
        raise KeyError(key)
    row = db.get(AppSetting, key) or AppSetting(key=key)
    row.secret = EDITABLE[key]
    row.value = encrypt(value) if (value and row.secret) else value
    db.merge(row)


def public_view() -> dict:
    """What the UI may see: whether each setting is configured, plus a masked preview."""
    out = {}
    for key in EDITABLE:
        value = get_setting(key)
        out[key] = {"configured": bool(value), "preview": mask(value)}
    return out
