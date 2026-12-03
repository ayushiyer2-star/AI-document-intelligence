"""Qdrant vector store for document chunks."""

import uuid
from functools import lru_cache

from app.config import settings
from app.services import embeddings
from app.services.chunking import Chunk


@lru_cache
def client():
    from qdrant_client import QdrantClient

    return QdrantClient(url=settings.qdrant_url, timeout=60)


def ensure_collection() -> None:
    from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

    c = client()
    if not c.collection_exists(settings.qdrant_collection):
        c.create_collection(
            settings.qdrant_collection,
            vectors_config=VectorParams(size=embeddings.dimension(), distance=Distance.COSINE),
        )
        c.create_payload_index(settings.qdrant_collection, "document_id", PayloadSchemaType.KEYWORD)


def _point_id(document_id: str, index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{document_id}:{index}"))


def upsert_chunks(document_id: str, filename: str, chunks: list[Chunk]) -> None:
    from qdrant_client.models import PointStruct

    ensure_collection()
    vectors = embeddings.embed([c.text for c in chunks])
    points = [
        PointStruct(
            id=_point_id(document_id, c.index),
            vector=v,
            payload={"document_id": document_id, "filename": filename, "chunk_index": c.index, "page": c.page, "text": c.text},
        )
        for c, v in zip(chunks, vectors, strict=True)
    ]
    for i in range(0, len(points), 256):
        client().upsert(settings.qdrant_collection, points=points[i : i + 256], wait=True)


def delete_document(document_id: str) -> None:
    from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

    if not client().collection_exists(settings.qdrant_collection):
        return
    client().delete(
        settings.qdrant_collection,
        points_selector=FilterSelector(filter=Filter(must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))])),
    )


def search(query: str, top_k: int, document_ids: list[str] | None = None) -> list[dict]:
    from qdrant_client.models import FieldCondition, Filter, MatchAny

    ensure_collection()
    flt = Filter(must=[FieldCondition(key="document_id", match=MatchAny(any=document_ids))]) if document_ids else None
    res = client().query_points(
        settings.qdrant_collection, query=embeddings.embed_query(query), limit=top_k, query_filter=flt, with_payload=True
    )
    return [{**p.payload, "id": str(p.id), "score": float(p.score)} for p in res.points]
