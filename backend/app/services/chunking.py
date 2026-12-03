"""Page-aware chunking so every chunk keeps a page reference for citations."""

import re
from dataclasses import dataclass

from app.config import settings


@dataclass
class Chunk:
    index: int
    text: str
    page: int | None


def _split(text: str, size: int, overlap: int) -> list[str]:
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=size, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", " ", ""]
        )
        return splitter.split_text(text)
    except ImportError:  # minimal fallback (used in lightweight test envs)
        out, start = [], 0
        while start < len(text):
            out.append(text[start : start + size])
            start += max(size - overlap, 1)
        return out


def chunk_pages(pages: list[dict], size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    size = size or settings.chunk_size
    overlap = overlap if overlap is not None else settings.chunk_overlap
    chunks: list[Chunk] = []
    for page in pages:
        text = re.sub(r"[ \t]+", " ", page.get("text") or "").strip()
        if not text:
            continue
        for piece in _split(text, size, overlap):
            if piece.strip():
                chunks.append(Chunk(index=len(chunks), text=piece.strip(), page=page.get("page")))
    return chunks
