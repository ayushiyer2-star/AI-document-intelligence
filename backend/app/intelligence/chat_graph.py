"""LangGraph RAG chat: condense → retrieve (Qdrant + Elasticsearch, RRF) → generate with Claude, citing passages."""

import html
from collections.abc import AsyncIterator
from typing import TypedDict

from langchain_core.runnables import RunnableConfig

from app.config import settings
from app.intelligence import prompts
from app.services import llm


class ChatState(TypedDict, total=False):
    question: str
    history: list[dict]  # [{role, content}]
    document_ids: list[str]
    hidden_ids: list[str]  # private documents this user may not see
    model: str | None
    query: str
    contexts: list[dict]
    answer: str


def format_context(contexts: list[dict]) -> str:
    blocks = []
    for i, c in enumerate(contexts, start=1):
        page = f", page {c['page']}" if c.get("page") else ""
        source = html.escape(f"{c.get('filename') or 'document'}{page}", quote=True)
        blocks.append(f"<passage index=\"{i}\" source=\"{source}\">\n{c['text']}\n</passage>")
    return "\n\n".join(blocks) if blocks else "(no relevant passages found)"


async def condense(state: ChatState, config: RunnableConfig) -> dict:
    """Turn a follow-up ("and the second one?") into a standalone search query."""
    history = state.get("history") or []
    if not history:
        return {"query": state["question"]}
    convo = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history[-6:])
    try:
        query = await llm.ainvoke_text(
            prompts.CONDENSE_SYSTEM, [{"role": "user", "content": f"{convo}\nuser: {state['question']}"}], config,
            effort=settings.claude_effort_fast, max_tokens=2000, name="condense-query",
        )
    except llm.LLMError:
        query = ""
    return {"query": query.strip().strip('"') or state["question"]}


def retrieve(state: ChatState) -> dict:
    from app.security.access import scoped_search

    hits = scoped_search(state["query"], settings.retrieval_top_k, state.get("document_ids") or None, set(state.get("hidden_ids") or []))
    return {"contexts": hits}


async def generate(state: ChatState, config: RunnableConfig) -> dict:
    from langgraph.config import get_stream_writer

    write = get_stream_writer()
    system = prompts.CHAT_SYSTEM.format(context=format_context(state.get("contexts", [])))
    messages = llm.to_claude_messages(state.get("history") or [], state["question"])
    parts: list[str] = []
    async for token in llm.stream_text(system, messages, config, name="chat-answer", model=state.get("model")):
        parts.append(token)
        write({"token": token})
    return {"answer": "".join(parts).strip()}


def build_graph():
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(ChatState)
    g.add_node("condense", condense)
    g.add_node("retrieve", retrieve)
    g.add_node("generate", generate)
    g.add_edge(START, "condense")
    g.add_edge("condense", "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", END)
    return g.compile()


_graph = None


def graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def public_sources(contexts: list[dict]) -> list[dict]:
    return [
        {
            "index": i,
            "document_id": c["document_id"],
            "filename": c.get("filename"),
            "page": c.get("page"),
            "chunk_index": c.get("chunk_index"),
            "score": c.get("score"),
            "text": c["text"][:600],
        }
        for i, c in enumerate(contexts, start=1)
    ]


async def stream_answer(
    question: str, history: list[dict], document_ids: list[str], user_id: str | None = None, session_id: str | None = None,
    model: str | None = None, hidden_ids: set[str] | None = None,
) -> AsyncIterator[dict]:
    """Yields {'type': 'sources'|'token'|'done', ...} events."""
    config = llm.start_trace("document-chat", user_id=user_id, session_id=session_id, metadata={"documents": len(document_ids)})
    state = {"question": question, "history": history, "document_ids": document_ids, "model": model,
             "hidden_ids": sorted(hidden_ids or [])}
    sources: list[dict] = []
    parts: list[str] = []
    async for mode, payload in graph().astream(state, config=config, stream_mode=["updates", "custom"]):
        if mode == "custom" and "token" in payload:
            parts.append(payload["token"])
            yield {"type": "token", "content": payload["token"]}
        elif mode == "updates":
            if "retrieve" in payload:
                sources = public_sources(payload["retrieve"]["contexts"])
                yield {"type": "sources", "sources": sources}
            elif "generate" in payload:
                yield {"type": "done", "answer": payload["generate"]["answer"], "sources": sources, "model": llm.resolve_model(model)}
                return
    yield {"type": "done", "answer": "".join(parts), "sources": sources, "model": llm.resolve_model(model)}


async def answer(question: str, document_ids: list[str] | None = None, history: list[dict] | None = None,
                 hidden_ids: set[str] | None = None) -> dict:
    """Non-streaming helper (evaluation, Slack)."""
    config = llm.start_trace("document-chat-batch")
    result = await graph().ainvoke({"question": question, "history": history or [], "document_ids": document_ids or [],
                                    "hidden_ids": sorted(hidden_ids or [])}, config=config)
    return {"answer": result["answer"], "contexts": result.get("contexts", [])}
