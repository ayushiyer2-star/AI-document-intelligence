"""Per-user fixed-window rate limiting in Redis, used on the endpoints that spend Claude tokens."""

import logging
import time
from functools import lru_cache

from fastapi import HTTPException, status

from app.config import settings

log = logging.getLogger(__name__)


@lru_cache
def _redis():
    import redis

    return redis.from_url(settings.redis_url, socket_timeout=1.0, socket_connect_timeout=1.0)


def check_ai_rate(user_id: str, limit: int | None = None, window: int = 60) -> None:
    """Raise 429 when a user exceeds `limit` AI requests per `window` seconds. Fails open if Redis is down."""
    check_rate(user_id, "ai", limit or settings.ai_requests_per_minute, window, "AI requests")


def check_rate(user_id: str, bucket: str, limit: int, window: int = 60, what: str = "requests") -> None:
    """Fixed-window limit of `limit` calls per `window` seconds per user and bucket. Fails open if Redis is down."""
    if limit <= 0:
        return
    key = f"rl:{bucket}:{user_id}:{int(time.time() // window)}"
    try:
        r = _redis()
        count = r.incr(key)
        if count == 1:
            r.expire(key, window + 5)
    except Exception as exc:  # noqa: BLE001
        log.warning("rate limiter unavailable (allowing request): %s", exc)
        return
    if count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many {what}: the limit is {limit} per {'minute' if window == 60 else f'{window} seconds'}. Try again shortly.",
            headers={"Retry-After": str(window)},
        )
