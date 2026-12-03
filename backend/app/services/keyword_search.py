"""Elasticsearch BM25 index for chunks (keyword / exact-phrase search)."""

from functools import lru_cache

from app.config import settings
from app.services.chunking import Chunk

INDEX_MAPPING = {
    "mappings": {
        "properties": {
            "document_id": {"type": "keyword"},
            "filename": {"type": "text", "fields": {"raw": {"type": "keyword"}}},
            "chunk_index": {"type": "integer"},
            "page": {"type": "integer"},
            "text": {"type": "text", "analyzer": "english"},
            "doc_type": {"type": "keyword"},
        }
    }
}


@lru_cache
def client():
    from elasticsearch import Elasticsearch

    return Elasticsearch(settings.elasticsearch_url, request_timeout=60)


def ensure_index() -> None:
    es = client()
    if not es.indices.exists(index=settings.elasticsearch_index):
        es.indices.create(index=settings.elasticsearch_index, body=INDEX_MAPPING)


def index_chunks(document_id: str, filename: str, chunks: list[Chunk]) -> None:
    from elasticsearch.helpers import bulk

    ensure_index()
    actions = (
        {
            "_index": settings.elasticsearch_index,
            "_id": f"{document_id}:{c.index}",
            "_source": {"document_id": document_id, "filename": filename, "chunk_index": c.index, "page": c.page, "text": c.text},
        }
        for c in chunks
    )
    bulk(client(), actions, refresh="wait_for")


def set_doc_type(document_id: str, doc_type: str) -> None:
    client().update_by_query(
        index=settings.elasticsearch_index,
        body={
            "script": {"source": "ctx._source.doc_type = params.t", "params": {"t": doc_type}},
            "query": {"term": {"document_id": document_id}},
        },
        conflicts="proceed",
    )


def delete_document(document_id: str) -> None:
    if client().indices.exists(index=settings.elasticsearch_index):
        client().delete_by_query(index=settings.elasticsearch_index, body={"query": {"term": {"document_id": document_id}}})


def search(query: str, top_k: int, document_ids: list[str] | None = None) -> list[dict]:
    ensure_index()
    must = [{"multi_match": {"query": query, "fields": ["text^3", "filename"], "type": "best_fields"}}]
    flt = [{"terms": {"document_id": document_ids}}] if document_ids else []
    res = client().search(
        index=settings.elasticsearch_index,
        body={
            "size": top_k,
            "query": {"bool": {"must": must, "filter": flt}},
            "highlight": {"fields": {"text": {"fragment_size": 180, "number_of_fragments": 2}}},
        },
    )
    hits = []
    for h in res["hits"]["hits"]:
        src = h["_source"]
        hits.append({**src, "id": h["_id"], "score": float(h["_score"] or 0), "highlights": h.get("highlight", {}).get("text", [])})
    return hits
