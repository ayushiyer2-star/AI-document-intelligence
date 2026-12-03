"""Keycloak (OIDC) JWT verification + RBAC dependencies for FastAPI."""

import hmac
import logging
from functools import lru_cache

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.security.rbac import User

log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)

DEV_USER = User(id="dev-user", username="developer", email="dev@docintel.local", roles=["admin", "analyst", "viewer"])
SERVICE_USER = User(id="service", username="service", roles=["analyst"])


@lru_cache
def _jwks_client():
    import jwt

    url = f"{settings.keycloak_internal_url}/realms/{settings.keycloak_realm}/protocol/openid-connect/certs"
    return jwt.PyJWKClient(url, cache_keys=True)


def decode_token(token: str) -> dict:
    import jwt

    signing_key = _jwks_client().get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=settings.keycloak_audience,
        issuer=f"{settings.keycloak_url}/realms/{settings.keycloak_realm}",
    )


def user_from_api_key(raw: str) -> User | None:
    """Resolve a public-API key (header X-API-Key or 'Authorization: Bearer dik_…') to a user."""
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import ApiKey
    from app.security.apikeys import hash_key

    with SessionLocal() as db:
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(raw), ApiKey.revoked.is_(False)))
        if key is None:
            return None
        key.last_used_at = datetime.now(UTC)
        db.commit()
        return User(id=f"apikey:{key.id}", username=f"api:{key.name}", roles=list(key.roles))


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_service_key: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> User:
    from app.security.apikeys import looks_like_key

    # Service-to-service (n8n, ingestion webhooks)
    if x_service_key and hmac.compare_digest(x_service_key, settings.service_api_key):
        return SERVICE_USER
    # Public REST API keys
    raw_key = x_api_key or (creds.credentials if creds and looks_like_key(creds.credentials) else None)
    if raw_key:
        user = user_from_api_key(raw_key)
        if user is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or revoked API key")
        return user
    if not settings.auth_enabled:
        return DEV_USER
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    try:
        claims = decode_token(creds.credentials)
    except Exception as exc:  # noqa: BLE001
        log.info("token rejected: %s", exc)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc
    roles = claims.get("realm_access", {}).get("roles", [])
    return User(
        id=claims["sub"],
        username=claims.get("preferred_username", claims["sub"]),
        email=claims.get("email"),
        roles=[r for r in roles if r in {"admin", "analyst", "viewer"}],
    )


def require(permission: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if not user.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}")
        return user

    return checker
