"""Server-side AI gateway: Claude chat + local embeddings for trusted clients (the DocIntel web apps).

The Anthropic key never leaves the server. Every call is authenticated (RBAC `chat:use`), rate-limited per user,
size-capped and audit-logged, and the model must be on the admin allow-list (CLAUDE_MODELS_ALLOWED).
"""

import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.security.auth import require
from app.security.ratelimit import check_ai_rate
from app.security.rbac import User
from app.services import llm

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ai", tags=["ai"])


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=200_000)


class AIChatRequest(BaseModel):
    system: str = Field(default="", max_length=20_000)
    messages: list[Turn] = Field(min_length=1, max_length=40)
    model: str | None = None
    max_tokens: int = Field(default=4000, ge=16, le=32_000)
    effort: Literal["low", "medium", "high"] | None = None
    json_schema: dict | None = Field(default=None, description="Optional JSON schema for structured output")


class EmbedRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=64)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


@router.get("/status")
def status(_: User = Depends(require("chat:use"))):
    """Which Claude models this deployment allows, and whether the API key works."""
    h = llm.health()
    return {**h, "default_model": settings.claude_model, "embedding_model": settings.embedding_model}


@router.post("/chat")
async def chat(body: AIChatRequest, user: User = Depends(require("chat:use"))):
    """Stream a Claude reply as SSE: {type: token|done|error}."""
    size = len(body.system) + sum(len(m.content) for m in body.messages)
    if size > settings.ai_max_input_chars:
        raise HTTPException(413, f"Request too large ({size:,} characters; the limit is {settings.ai_max_input_chars:,})")
    if body.messages[0].role != "user":
        raise HTTPException(422, "The first message must come from the user")
    if body.model and body.model not in settings.claude_models_allowed:
        raise HTTPException(422, f"Model not allowed. Choose one of: {', '.join(settings.claude_models_allowed)}")
    check_ai_rate(user.id)
    model = llm.resolve_model(body.model)
    messages = [m.model_dump() for m in body.messages]
    config = llm.start_trace("ai-gateway-chat", user_id=user.username, metadata={"chars": size})

    async def events():
        try:
            if body.json_schema:
                text = await _structured(body, messages, config)
                yield _sse({"type": "token", "content": text})
            else:
                async for token in llm.stream_text(body.system or "You are a helpful assistant.", messages, config,
                                                   max_tokens=body.max_tokens, effort=body.effort, model=model, name="ai-gateway"):
                    yield _sse({"type": "token", "content": token})
            yield _sse({"type": "done", "model": model})
        except llm.LLMError as exc:
            yield _sse({"type": "error", "message": str(exc)})
        except Exception as exc:  # noqa: BLE001
            log.exception("AI gateway failed")
            yield _sse({"type": "error", "message": str(llm.friendly_error(exc))})

    _audit(user, "ai.chat", model, size)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def _structured(body: AIChatRequest, messages: list[dict], config: dict) -> str:
    """JSON-schema constrained reply (structured outputs), returned as one JSON string."""
    import asyncio

    def call() -> str:
        llm._require_key()
        try:
            resp = llm.client().beta.messages.create(
                max_tokens=body.max_tokens, system=body.system or "Reply with JSON only.", messages=messages,
                **_with_format(llm.request_options(body.effort or settings.claude_effort_analysis, body.model), body.json_schema),
            )
        except Exception as exc:  # noqa: BLE001
            raise llm.friendly_error(exc) from exc
        llm._check_stop(resp)
        return llm._text(resp)

    return await asyncio.to_thread(call)


def _with_format(opts: dict, schema: dict) -> dict:
    from anthropic.lib._parse._transform import transform_schema

    opts = dict(opts)
    opts["output_config"] = {**opts.get("output_config", {}), "format": {"type": "json_schema", "schema": transform_schema(schema)}}
    return opts


@router.post("/embed")
def embed(body: EmbedRequest, user: User = Depends(require("chat:use"))):
    """Local Sentence-Transformers embeddings (no external call; Claude has no embeddings endpoint)."""
    if any(len(t) > 8000 for t in body.texts):
        raise HTTPException(413, "Each text must be at most 8,000 characters")
    from app.services.embeddings import embed as st_embed

    return {"model": settings.embedding_model, "embeddings": st_embed(body.texts)}


def _audit(user: User, action: str, target: str, size: int) -> None:
    try:
        from app.api.audit import record
        from app.db import SessionLocal

        with SessionLocal() as db:
            record(db, user, action, target, {"chars": size})
    except Exception as exc:  # noqa: BLE001
        log.debug("audit failed: %s", exc)
