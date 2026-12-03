"""Sentence Transformers embeddings."""

from functools import lru_cache

from app.config import settings


@lru_cache
def model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(settings.embedding_model, device="cpu")


@lru_cache
def dimension() -> int:
    # Measure directly: the accessor name has changed across sentence-transformers majors
    return len(model().encode(["dimension probe"], normalize_embeddings=True)[0])


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    vecs = model().encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
    return vecs.tolist()


def embed_query(text: str) -> list[float]:
    return embed([text])[0]


@lru_cache
def langchain_embeddings():
    """LangChain-compatible wrapper (used by Ragas)."""
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(model_name=settings.embedding_model, encode_kwargs={"normalize_embeddings": True})
