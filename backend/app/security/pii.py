"""PII detection & redaction with Microsoft Presidio."""

import logging
from functools import lru_cache

from app.config import settings

log = logging.getLogger(__name__)

MAX_CHARS = 200_000  # spaCy/Presidio cost grows with text length


@lru_cache
def _analyzer():
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import NlpEngineProvider

    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": settings.spacy_model}],
        }
    )
    return AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=["en"])


@lru_cache
def _anonymizer():
    from presidio_anonymizer import AnonymizerEngine

    return AnonymizerEngine()


def _mask(value: str) -> str:
    if len(value) <= 4:
        return "*" * len(value)
    return value[:2] + "*" * (len(value) - 4) + value[-2:]


def detect_pii(text: str, min_score: float = 0.5) -> list[dict]:
    """Return PII findings grouped by entity type with masked samples (never raw values)."""
    if not settings.pii_enabled or not text:
        return []
    try:
        results = _analyzer().analyze(text=text[:MAX_CHARS], language="en", score_threshold=min_score)
    except Exception as exc:  # noqa: BLE001
        log.warning("Presidio unavailable: %s", exc)
        return []
    grouped: dict[str, dict] = {}
    for r in results:
        g = grouped.setdefault(r.entity_type, {"entity_type": r.entity_type, "count": 0, "max_score": 0.0, "samples": []})
        g["count"] += 1
        g["max_score"] = round(max(g["max_score"], r.score), 3)
        if len(g["samples"]) < 3:
            g["samples"].append(_mask(text[r.start : r.end]))
    return sorted(grouped.values(), key=lambda g: -g["count"])


def redact(text: str) -> str:
    if not settings.pii_enabled or not text:
        return text
    try:
        results = _analyzer().analyze(text=text[:MAX_CHARS], language="en")
        return _anonymizer().anonymize(text=text[:MAX_CHARS], analyzer_results=results).text
    except Exception as exc:  # noqa: BLE001
        log.warning("Presidio redaction failed: %s", exc)
        return text
