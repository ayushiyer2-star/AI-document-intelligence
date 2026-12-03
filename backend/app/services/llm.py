"""Claude (Anthropic API) for every AI feature — chat, classification, summaries, extraction, risk, evaluation.

All calls go through the official `anthropic` SDK with the key held server-side (ANTHROPIC_API_KEY); browsers
never see it. Structured results use Claude structured outputs (`messages.parse` + Pydantic), so the JSON is
schema-valid by construction. Every call is recorded in Langfuse (model, tokens, latency) when it is configured.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel

from app.config import settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept the server-side `fallbacks: "default"` refusal fallback.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class LLMError(RuntimeError):
    """A Claude call failed in a way the user should see (message is safe to show)."""


# ----------------------------------------------------------------------------- clients
def _api_key() -> str | None:
    key = settings.anthropic_api_key
    return (key.get_secret_value().strip() or None) if key else None  # None → the SDK resolves credentials itself


@lru_cache
def client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=_api_key(), timeout=settings.claude_timeout_s, max_retries=settings.claude_max_retries)


@lru_cache
def async_client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=_api_key(), timeout=settings.claude_timeout_s, max_retries=settings.claude_max_retries)


def configured() -> bool:
    import os

    return bool(_api_key() or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def resolve_model(requested: str | None = None) -> str:
    """The admin-approved model to use; a request may only pick from CLAUDE_MODELS_ALLOWED."""
    if requested and requested in settings.claude_models_allowed:
        return requested
    return settings.claude_model


def request_options(effort: str, model: str | None = None) -> dict[str, Any]:
    """Shared Messages API arguments. Thinking is left adaptive (the model default); effort sets its depth."""
    model = resolve_model(model)
    opts: dict[str, Any] = {"model": model, "output_config": {"effort": effort if effort in EFFORTS else "medium"}}
    if settings.claude_fallbacks and model in FALLBACK_MODELS:
        # If a safety classifier declines, the API re-runs the request on a fallback model in the same call.
        opts["betas"] = [FALLBACK_BETA]
        opts["fallbacks"] = "default"
    return opts


# ----------------------------------------------------------------------------- errors
def friendly_error(exc: Exception) -> LLMError:
    if isinstance(exc, LLMError):
        return exc
    if isinstance(exc, anthropic.AuthenticationError):
        return LLMError("Claude rejected the API key. An admin must set a valid ANTHROPIC_API_KEY.")
    if isinstance(exc, anthropic.PermissionDeniedError):
        return LLMError("This Anthropic API key is not allowed to use the configured model.")
    if isinstance(exc, anthropic.NotFoundError):
        return LLMError(f"The model '{settings.claude_model}' is not available to this API key.")
    if isinstance(exc, anthropic.RateLimitError):
        return LLMError("Claude is rate-limiting this workspace. Try again in a minute.")
    if isinstance(exc, anthropic.BadRequestError):
        return LLMError(f"Claude could not process the request: {exc.message}")
    if isinstance(exc, anthropic.APIStatusError):
        return LLMError(f"Claude returned an error ({exc.status_code}). Try again shortly.")
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMError("Could not reach the Anthropic API. Check the server's internet access or proxy settings.")
    return LLMError(str(exc) or exc.__class__.__name__)


def _require_key() -> None:
    if not configured():
        raise LLMError("Claude is not configured: set ANTHROPIC_API_KEY in the server's .env file and restart the API.")


def _check_stop(resp: Any) -> None:
    if resp.stop_reason == "refusal":
        details = getattr(resp, "stop_details", None)
        why = getattr(details, "explanation", None) or "the request was declined by Claude's safety checks"
        raise LLMError(f"Claude declined this request: {why}")
    if resp.stop_reason == "max_tokens":
        raise LLMError("Claude's answer was cut off at the output limit (CLAUDE_MAX_TOKENS).")


def _text(resp: Any) -> str:
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


# ----------------------------------------------------------------------------- tracing (Langfuse v2)
@lru_cache
def _langfuse():
    if not (settings.langfuse_enabled and settings.langfuse_public_key and settings.langfuse_secret_key):
        return None
    try:
        from langfuse import Langfuse

        return Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key, host=settings.langfuse_host)
    except Exception as exc:  # noqa: BLE001
        log.info("Langfuse disabled: %s", exc)
        return None


def start_trace(name: str, user_id: str | None = None, session_id: str | None = None, metadata: dict | None = None) -> dict:
    """Open a trace and return a LangGraph config whose metadata carries its id to every Claude call."""
    trace_id = str(uuid.uuid4())
    lf = _langfuse()
    if lf is not None:
        try:
            lf.trace(id=trace_id, name=name, user_id=user_id, session_id=session_id, metadata=metadata or {})
        except Exception as exc:  # noqa: BLE001
            log.debug("langfuse trace failed: %s", exc)
    return {"metadata": {"trace_id": trace_id, "trace_name": name}, "run_name": name}


def _record(config: dict | None, name: str, system: str, user: Any, output: str, resp: Any, started: datetime) -> None:
    usage = getattr(resp, "usage", None)
    if usage is not None:
        log.info("claude %s model=%s in=%s out=%s stop=%s", name, getattr(resp, "model", "?"), usage.input_tokens,
                 usage.output_tokens, resp.stop_reason)
    lf = _langfuse()
    if lf is None:
        return
    try:
        meta = (config or {}).get("metadata") or {}
        lf.generation(
            trace_id=meta.get("trace_id"), name=name, model=getattr(resp, "model", settings.claude_model),
            start_time=started, end_time=datetime.now(UTC),
            input=[{"role": "system", "content": system[:4000]}, {"role": "user", "content": str(user)[:20000]}],
            output=output[:20000],
            usage={"input": usage.input_tokens, "output": usage.output_tokens, "unit": "TOKENS"} if usage else None,
            metadata={"stop_reason": resp.stop_reason, "request_id": getattr(resp, "_request_id", None)},
        )
    except Exception as exc:  # noqa: BLE001
        log.debug("langfuse generation failed: %s", exc)


# ----------------------------------------------------------------------------- calls
def invoke_structured(system: str, user: str, schema: type[T], config: dict | None = None, *, effort: str | None = None,
                      max_tokens: int | None = None, name: str | None = None) -> T:
    """Ask Claude for output that validates against a Pydantic schema (structured outputs)."""
    _require_key()
    started = datetime.now(UTC)
    try:
        resp = client().beta.messages.parse(
            max_tokens=max_tokens or settings.claude_max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            **request_options(effort or settings.claude_effort_analysis),
        )
    except Exception as exc:  # noqa: BLE001
        raise friendly_error(exc) from exc
    _check_stop(resp)
    parsed = resp.parsed_output
    if parsed is None:
        raise LLMError(f"Claude returned no {schema.__name__} result.")
    _record(config, name or schema.__name__, system, user, parsed.model_dump_json(), resp, started)
    return parsed


def invoke_text(system: str, user: str, config: dict | None = None, *, effort: str | None = None,
                max_tokens: int | None = None, name: str = "text") -> str:
    _require_key()
    started = datetime.now(UTC)
    try:
        resp = client().beta.messages.create(
            max_tokens=max_tokens or settings.claude_max_tokens, system=system,
            messages=[{"role": "user", "content": user}], **request_options(effort or settings.claude_effort_analysis),
        )
    except Exception as exc:  # noqa: BLE001
        raise friendly_error(exc) from exc
    _check_stop(resp)
    out = _text(resp)
    _record(config, name, system, user, out, resp, started)
    return out


async def ainvoke_text(system: str, messages: list[dict], config: dict | None = None, *, effort: str | None = None,
                       max_tokens: int | None = None, name: str = "text", model: str | None = None) -> str:
    _require_key()
    started = datetime.now(UTC)
    try:
        resp = await async_client().beta.messages.create(
            max_tokens=max_tokens or settings.claude_max_tokens, system=system, messages=messages,
            **request_options(effort or settings.claude_effort_fast, model),
        )
    except Exception as exc:  # noqa: BLE001
        raise friendly_error(exc) from exc
    _check_stop(resp)
    out = _text(resp)
    _record(config, name, system, messages[-1]["content"] if messages else "", out, resp, started)
    return out


async def stream_text(system: str, messages: list[dict], config: dict | None = None, *, effort: str | None = None,
                      max_tokens: int | None = None, name: str = "chat", model: str | None = None) -> AsyncIterator[str]:
    """Stream Claude's reply as text deltas. Raises LLMError (after the partial text) on a refusal."""
    _require_key()
    started = datetime.now(UTC)
    t0 = time.monotonic()
    try:
        async with async_client().beta.messages.stream(
            max_tokens=max_tokens or settings.claude_chat_max_tokens, system=system, messages=messages,
            **request_options(effort or settings.claude_effort_chat, model),
        ) as stream:
            async for text in stream.text_stream:
                yield text
            final = await stream.get_final_message()
    except LLMError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise friendly_error(exc) from exc
    log.debug("claude stream %s took %.1fs", name, time.monotonic() - t0)
    _record(config, name, system, messages[-1]["content"] if messages else "", _text(final), final, started)
    if final.stop_reason == "refusal":
        _check_stop(final)


def to_claude_messages(history: list[dict], question: str, limit: int = 8, max_chars: int = 6000) -> list[dict]:
    """Chat history → Messages API turns: user first, then alternating; trailing question appended."""
    turns = [{"role": "user" if m.get("role") == "user" else "assistant", "content": str(m.get("content") or "")[:max_chars]}
             for m in history[-limit:] if str(m.get("content") or "").strip()]
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    return [*turns, {"role": "user", "content": question}]


# ----------------------------------------------------------------------------- health
_HEALTH: dict[str, Any] = {"at": 0.0, "value": None}


def health(max_age: float = 60.0) -> dict:
    """Cheap readiness probe (Models API, no tokens spent); cached for a minute."""
    base = {"provider": "anthropic", "configured": settings.claude_model, "allowed": settings.claude_models_allowed}
    if not configured():
        return {**base, "ok": False, "error": "ANTHROPIC_API_KEY is not set on the server"}
    if _HEALTH["value"] is not None and time.monotonic() - _HEALTH["at"] < max_age:
        return _HEALTH["value"]
    try:
        m = client().with_options(timeout=8.0, max_retries=0).models.retrieve(settings.claude_model)
        value = {**base, "ok": True, "display_name": getattr(m, "display_name", settings.claude_model)}
    except Exception as exc:  # noqa: BLE001
        value = {**base, "ok": False, "error": str(friendly_error(exc))}
    _HEALTH.update(at=time.monotonic(), value=value)
    return value
