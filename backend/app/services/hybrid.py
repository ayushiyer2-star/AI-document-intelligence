"""Hybrid retrieval: Qdrant (semantic) + Elasticsearch (BM25) fused with Reciprocal Rank Fusion."""

import logging

log = logging.getLogger(__name__)


def _key(hit: dict) -> str:
    return f"{hit['document_id']}:{hit['chunk_index']}"


def rrf_fuse(result_lists: list[list[dict]], k: int = 60, top_k: int = 6) -> list[dict]:
    """Pure function: Reciprocal Rank Fusion over several ranked lists."""
    scores: dict[str, float] = {}
    items: dict[str, dict] = {}
    for results in result_lists:
        for rank, hit in enumerate(results):
            key = _key(hit)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
            merged = items.setdefault(key, dict(hit))
            if hit.get("highlights"):
                merged["highlights"] = hit["highlights"]
    ranked = sorted(scores, key=lambda key: -scores[key])[:top_k]
    return [{**items[key], "score": round(scores[key], 5)} for key in ranked]


def hybrid_search(query: str, top_k: int = 6, document_ids: list[str] | None = None) -> list[dict]:
    from app.services import keyword_search, vectorstore

    lists = []
    try:
        lists.append(vectorstore.search(query, top_k * 2, document_ids))
    except Exception as exc:  # noqa: BLE001
        log.warning("Qdrant search failed: %s", exc)
    try:
        lists.append(keyword_search.search(query, top_k * 2, document_ids))
    except Exception as exc:  # noqa: BLE001
        log.warning("Elasticsearch search failed: %s", exc)
    return rrf_fuse(lists, top_k=top_k)
