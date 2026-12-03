"""OCR with PaddleOCR, preceded by OpenCV preprocessing (denoise, deskew, binarize)."""

import logging
import threading
from dataclasses import dataclass, field
from functools import lru_cache

from app.config import settings

log = logging.getLogger(__name__)
_lock = threading.Lock()  # PaddleOCR predictors are not thread-safe


@dataclass
class OcrResult:
    text: str
    confidence: float
    lines: list[dict] = field(default_factory=list)  # [{text, score, box}]


@lru_cache
def _engine():
    from paddleocr import PaddleOCR

    models = {}
    if settings.ocr_det_model and settings.ocr_rec_model:
        models = {"text_detection_model_name": settings.ocr_det_model, "text_recognition_model_name": settings.ocr_rec_model}
    try:  # PaddleOCR 3.x
        return PaddleOCR(
            lang=settings.ocr_lang,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=True,
            text_det_limit_side_len=settings.ocr_max_side,
            text_det_limit_type="max",
            # paddlepaddle 3.3's oneDNN kernels crash on PP-OCRv5 ("ConvertPirAttribute2RuntimeAttribute not support")
            enable_mkldnn=False,
            **models,
        )
    except TypeError:  # PaddleOCR 2.x
        return PaddleOCR(lang=settings.ocr_lang, use_angle_cls=True, show_log=False)


def preprocess(image):
    """OpenCV pipeline: grayscale → denoise → deskew → CLAHE contrast. Returns 3-channel BGR."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    # Upscale small scans: OCR accuracy drops sharply below ~1000px width
    h, w = gray.shape[:2]
    if w < 1000:
        scale = 1000 / w
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.fastNlMeansDenoising(gray, h=10)

    # Deskew using the minimum-area rectangle of foreground pixels
    thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) > 100:
        angle = cv2.minAreaRect(coords[:, ::-1].astype(np.float32))[-1]  # (x, y) points
        # Normalize OpenCV's angle convention (varies by version) to [-45, 45]
        if angle > 45:
            angle -= 90
        elif angle < -45:
            angle += 90
        if 0.3 < abs(angle) < 15:
            (hh, ww) = gray.shape[:2]
            m = cv2.getRotationMatrix2D((ww // 2, hh // 2), angle, 1.0)
            gray = cv2.warpAffine(gray, m, (ww, hh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def _parse(raw) -> list[dict]:
    """Normalize PaddleOCR 2.x and 3.x result formats."""
    lines: list[dict] = []
    for page in raw or []:
        if page is None:
            continue
        # 3.x: dict-like OCRResult with rec_texts / rec_scores / rec_polys
        if hasattr(page, "get") or isinstance(page, dict):
            texts = page.get("rec_texts") or []
            scores = page.get("rec_scores") or []
            polys = page.get("rec_polys") or page.get("dt_polys") or []
            for i, t in enumerate(texts):
                box = polys[i].tolist() if i < len(polys) and hasattr(polys[i], "tolist") else None
                lines.append({"text": t, "score": float(scores[i]) if i < len(scores) else 0.0, "box": box})
            continue
        # 2.x: [[box, (text, score)], ...]
        for item in page:
            box, (text, score) = item[0], item[1]
            lines.append({"text": text, "score": float(score), "box": box})
    return lines


def _reading_order(lines: list[dict]) -> list[dict]:
    def key(line):
        box = line.get("box")
        if not box:
            return (0, 0)
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        return (round(min(ys) / 15), min(xs))  # group into ~15px rows, then left→right

    return sorted(lines, key=key)


def ocr_image(image) -> OcrResult:
    """`image` is a BGR numpy array."""
    prepared = preprocess(image)
    engine = _engine()
    with _lock:
        raw = engine.predict(prepared) if hasattr(engine, "predict") else engine.ocr(prepared, cls=True)
    lines = _reading_order(_parse(raw))
    text = "\n".join(line["text"] for line in lines if line["text"].strip())
    conf = sum(line["score"] for line in lines) / len(lines) if lines else 0.0
    return OcrResult(text=text, confidence=round(conf, 4), lines=lines)


def ocr_image_bytes(data: bytes) -> list[OcrResult]:
    """OCR an image file; multi-page TIFFs return one result per frame."""
    import cv2
    import numpy as np

    arr = np.frombuffer(data, dtype=np.uint8)
    ok, frames = cv2.imdecodemulti(arr, cv2.IMREAD_COLOR)
    if not ok or not frames:
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Could not decode image")
        frames = [img]
    return [ocr_image(f) for f in frames]


def ocr_pixmap(png_bytes: bytes) -> OcrResult:
    return ocr_image_bytes(png_bytes)[0]
