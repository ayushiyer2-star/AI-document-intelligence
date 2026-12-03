"""Symmetric encryption for secrets stored in the database (connector passwords, webhook URLs)."""

import base64
import hashlib
from functools import lru_cache

from app.config import settings

MARK = "enc:"


@lru_cache
def _fernet():
    from cryptography.fernet import Fernet

    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest()))


def encrypt(value: str) -> str:
    if not value or value.startswith(MARK):
        return value
    return MARK + _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    if not value or not value.startswith(MARK):
        return value
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(value[len(MARK):].encode()).decode()
    except InvalidToken:  # SECRET_KEY changed: treat as unset
        return ""


def mask(value: str) -> str:
    if not value:
        return ""
    return value[:12] + "…" + value[-4:] if len(value) > 20 else "••••"
