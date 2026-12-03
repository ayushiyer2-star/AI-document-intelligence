"""API keys for the public REST API. Only a SHA-256 hash is stored; the key is shown once. Pure logic."""

import hashlib
import secrets

from app.security.rbac import ROLES

PREFIX = "dik_"


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate() -> tuple[str, str, str]:
    """Returns (raw key, display prefix, hash)."""
    raw = PREFIX + secrets.token_urlsafe(32)
    return raw, raw[:12], hash_key(raw)


def looks_like_key(value: str | None) -> bool:
    return bool(value) and value.startswith(PREFIX) and len(value) > 20


def grantable_roles(requested: list[str], creator_roles: list[str]) -> list[str]:
    """A key can never have more power than the person creating it."""
    return [r for r in ROLES if r in requested and r in creator_roles]
