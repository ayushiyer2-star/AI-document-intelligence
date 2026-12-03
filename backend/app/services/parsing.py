"""Document understanding: PyMuPDF (text layer, metadata, rasterization) + Docling (layout,
markdown, tables) + PaddleOCR for scanned pages and images."""

import csv
import io
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache

from app.config import settings
from app.services import ocr

log = logging.getLogger(__name__)

ProgressFn = Callable[[str, int], None]


@dataclass
class ParsedDocument:
    text: str = ""
    markdown: str = ""
    pages: list[dict] = field(default_factory=list)  # [{page, text, ocr, confidence}]
    tables: list[dict] = field(default_factory=list)  # [{page, markdown, rows}]
    metadata: dict = field(default_factory=dict)
    page_count: int = 0
    ocr_used: bool = False
    ocr_confidence: float | None = None


# ----------------------------------------------------------------------------- Docling
@lru_cache
def _docling(pdf_ocr: bool = False):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions()
    opts.do_ocr = pdf_ocr  # OCR is handled by PaddleOCR
    opts.do_table_structure = True
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})


def _docling_convert(data: bytes, filename: str) -> tuple[str, list[dict]]:
    from docling.datamodel.base_models import DocumentStream

    result = _docling().convert(DocumentStream(name=filename, stream=io.BytesIO(data)))
    doc = result.document
    markdown = doc.export_to_markdown()
    tables: list[dict] = []
    for t in doc.tables:
        try:
            df = t.export_to_dataframe(doc=doc)
        except TypeError:
            df = t.export_to_dataframe()
        try:
            md = t.export_to_markdown(doc=doc)
        except TypeError:
            md = t.export_to_markdown()
        page = t.prov[0].page_no if getattr(t, "prov", None) else None
        tables.append(
            {
                "page": page,
                "markdown": md,
                "columns": [str(c) for c in df.columns],
                "rows": df.astype(str).to_dict(orient="records")[:500],
            }
        )
    return markdown, tables


# ----------------------------------------------------------------------------- PDF
def _parse_pdf(data: bytes, filename: str, progress: ProgressFn) -> ParsedDocument:
    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24 module name
    except ImportError:  # pragma: no cover - older PyMuPDF
        import fitz

    out = ParsedDocument()
    with fitz.open(stream=data, filetype="pdf") as pdf:
        out.page_count = pdf.page_count
        out.metadata = {k: v for k, v in (pdf.metadata or {}).items() if v}
        out.metadata["encrypted"] = pdf.is_encrypted
        confidences: list[float] = []
        for i, page in enumerate(pdf):
            text = page.get_text("text", sort=True)
            entry = {"page": i + 1, "text": text, "ocr": False, "confidence": None}
            if len(text.strip()) < settings.ocr_min_text_chars:
                # Scanned / image-only page → rasterize at 300 DPI and OCR
                progress("ocr", 15 + int(35 * (i + 1) / max(pdf.page_count, 1)))
                pix = page.get_pixmap(dpi=300)
                try:
                    res = ocr.ocr_pixmap(pix.tobytes("png"))
                    entry.update(text=res.text, ocr=True, confidence=res.confidence)
                    confidences.append(res.confidence)
                    out.ocr_used = True
                except Exception as exc:  # noqa: BLE001
                    log.warning("OCR failed on page %s: %s", i + 1, exc)
            out.pages.append(entry)
        if confidences:
            out.ocr_confidence = round(sum(confidences) / len(confidences), 4)

    out.text = "\n\n".join(p["text"] for p in out.pages)

    # Docling layout analysis for digital PDFs (tables, headings, reading order)
    digital_pages = sum(1 for p in out.pages if not p["ocr"])
    if digital_pages >= max(1, out.page_count // 2):
        progress("parsing", 55)
        try:
            out.markdown, out.tables = _docling_convert(data, filename)
        except Exception as exc:  # noqa: BLE001
            log.warning("Docling failed, falling back to PyMuPDF text: %s", exc)
    if not out.markdown:
        out.markdown = "\n\n".join(f"<!-- page {p['page']} -->\n{p['text']}" for p in out.pages)
    return out


# ----------------------------------------------------------------------------- Other kinds
def _parse_image(data: bytes) -> ParsedDocument:
    results = ocr.ocr_image_bytes(data)
    out = ParsedDocument(page_count=len(results), ocr_used=True)
    out.pages = [{"page": i + 1, "text": r.text, "ocr": True, "confidence": r.confidence} for i, r in enumerate(results)]
    out.text = "\n\n".join(r.text for r in results)
    out.markdown = out.text
    out.ocr_confidence = round(sum(r.confidence for r in results) / len(results), 4) if results else None
    return out


def _parse_office(data: bytes, filename: str) -> ParsedDocument:
    markdown, tables = _docling_convert(data, filename)
    return ParsedDocument(
        text=markdown, markdown=markdown, tables=tables, page_count=1, pages=[{"page": 1, "text": markdown, "ocr": False, "confidence": None}]
    )


def _parse_text(data: bytes, filename: str) -> ParsedDocument:
    text = data.decode("utf-8", errors="replace")
    out = ParsedDocument(text=text, markdown=text, page_count=1, pages=[{"page": 1, "text": text, "ocr": False, "confidence": None}])
    if filename.lower().endswith(".csv"):
        try:
            rows = list(csv.DictReader(io.StringIO(text)))
            out.tables = [{"page": 1, "markdown": "", "columns": list(rows[0].keys()) if rows else [], "rows": rows[:500]}]
        except csv.Error:
            pass
    return out


def parse(data: bytes, filename: str, kind: str, progress: ProgressFn | None = None) -> ParsedDocument:
    progress = progress or (lambda *_: None)
    if kind == "pdf":
        return _parse_pdf(data, filename, progress)
    if kind == "image":
        progress("ocr", 20)
        return _parse_image(data)
    if kind in ("office", "markup"):
        progress("parsing", 20)
        return _parse_office(data, filename)
    return _parse_text(data, filename)
