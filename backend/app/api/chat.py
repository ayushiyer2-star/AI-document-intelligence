"""AI document chat (RAG over Qdrant + Elasticsearch, streamed over SSE)."""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, get_db
from app.models import Conversation, Message
from app.schemas import ChatRequest, ConversationDetail, ConversationOut
from app.security.access import hidden_ids
from app.security.auth import require
from app.security.rbac import User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])


def _own(db: Session, conversation_id: str, user: User) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return conv


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


@router.post("/stream")
async def chat_stream(body: ChatRequest, user: User = Depends(require("chat:use"))):
    from app.intelligence.chat_graph import stream_answer
    from app.security.ratelimit import check_ai_rate
    from app.services import llm

    if body.model and body.model not in settings.claude_models_allowed:
        raise HTTPException(422, f"Model not allowed. Choose one of: {', '.join(settings.claude_models_allowed)}")
    check_ai_rate(user.id)
    with SessionLocal() as db:
        if body.conversation_id:
            conv = _own(db, body.conversation_id, user)
            if body.document_ids:
                conv.document_ids = body.document_ids
        else:
            conv = Conversation(user_id=user.id, title=body.message[:80], document_ids=body.document_ids)
            db.add(conv)
        db.flush()
        history = [{"role": m.role, "content": m.content} for m in conv.messages]
        db.add(Message(conversation_id=conv.id, role="user", content=body.message))
        db.commit()
        conv_id, doc_ids = conv.id, list(conv.document_ids or [])
        hidden = hidden_ids(db, user)

    async def events():
        yield _sse({"type": "conversation", "conversation_id": conv_id})
        final = None
        try:
            async for ev in stream_answer(body.message, history, doc_ids, user_id=user.username, session_id=conv_id,
                                          model=body.model, hidden_ids=hidden):
                if ev["type"] == "done":
                    final = ev
                yield _sse(ev)
        except llm.LLMError as exc:
            yield _sse({"type": "error", "message": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("chat failed")
            yield _sse({"type": "error", "message": str(llm.friendly_error(exc))})
            return
        if final:
            with SessionLocal() as db:
                db.add(Message(conversation_id=conv_id, role="assistant", content=final["answer"], sources=final["sources"]))
                db.commit()

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations", response_model=list[ConversationOut])
def conversations(db: Session = Depends(get_db), user: User = Depends(require("chat:use"))):
    return db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.created_at.desc()).limit(100)).all()


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def conversation(conversation_id: str, db: Session = Depends(get_db), user: User = Depends(require("chat:use"))):
    return _own(db, conversation_id, user)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db), user: User = Depends(require("chat:use"))):
    db.delete(_own(db, conversation_id, user))
    db.commit()
