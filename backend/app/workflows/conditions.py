"""Rule-condition evaluation over a document context. Pure logic, unit-tested."""

import re
from typing import Any

OPERATORS = ["eq", "neq", "gt", "gte", "lt", "lte", "contains", "not_contains", "in", "exists", "matches"]

ACTION_TYPES = [
    "add_tag", "set_review_status", "request_approval", "notify", "webhook_n8n", "webhook", "export_webhook", "redact_pii", "custom_extraction",
]


def document_context(doc: Any) -> dict:
    """Flatten a Document ORM object (or dict) into the fields rules can reference."""
    get = (lambda k: doc.get(k)) if isinstance(doc, dict) else (lambda k: getattr(doc, k, None))
    risks = get("risks") or []
    return {
        "id": get("id"),
        "filename": get("filename"),
        "doc_type": get("doc_type"),
        "status": get("status"),
        "risk_level": get("risk_level"),
        "risk_score": get("risk_score"),
        "review_status": get("review_status"),
        "ocr_used": get("ocr_used"),
        "ocr_confidence": get("ocr_confidence"),
        "page_count": get("page_count"),
        "tags": get("tags") or [],
        "pii_types": [p["entity_type"] for p in (get("pii") or [])],
        "risk_categories": sorted({r.get("category") for r in risks if r.get("category")}),
        "risk_count": len(risks),
        "classification": get("classification") or {},
        "extracted": get("extracted") or {},
        "summary": get("summary") or {},
    }


def resolve(ctx: dict, path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def evaluate(condition: dict, ctx: dict) -> bool:
    actual = resolve(ctx, condition["field"])
    op = condition.get("op", "eq")
    expected = condition.get("value")
    if op == "exists":
        return actual not in (None, "", [], {})
    if op == "eq":
        return str(actual).lower() == str(expected).lower() if actual is not None else expected is None
    if op == "neq":
        return not evaluate({**condition, "op": "eq"}, ctx)
    if op in ("gt", "gte", "lt", "lte"):
        a, e = _num(actual), _num(expected)
        if a is None or e is None:
            return False
        return {"gt": a > e, "gte": a >= e, "lt": a < e, "lte": a <= e}[op]
    if op == "contains":
        if isinstance(actual, list):
            return any(str(x).lower() == str(expected).lower() for x in actual)
        return actual is not None and str(expected).lower() in str(actual).lower()
    if op == "not_contains":
        return not evaluate({**condition, "op": "contains"}, ctx)
    if op == "in":
        options = expected if isinstance(expected, list) else [s.strip() for s in str(expected).split(",")]
        return str(actual).lower() in {str(o).lower() for o in options}
    if op == "matches":
        return actual is not None and re.search(str(expected), str(actual), re.IGNORECASE) is not None
    raise ValueError(f"Unknown operator {op}")


def rule_matches(conditions: list[dict], ctx: dict, match: str = "all") -> bool:
    if not conditions:
        return True
    results = (evaluate(c, ctx) for c in conditions)
    return any(results) if match == "any" else all(results)


DEFAULT_RULES = [
    {
        "name": "Escalate high-risk documents",
        "description": "Flag documents with high/critical risk for review and notify n8n.",
        "conditions": [{"field": "risk_level", "op": "in", "value": ["high", "critical"]}],
        "match": "all",
        "actions": [
            {"type": "set_review_status", "params": {"status": "needs_review"}},
            {"type": "add_tag", "params": {"tag": "high-risk"}},
            {"type": "webhook_n8n", "params": {"path": "docintel-events"}},
        ],
    },
    {
        "name": "Large invoice approval",
        "description": "Invoices above 10,000 require approval.",
        "conditions": [
            {"field": "doc_type", "op": "eq", "value": "invoice"},
            {"field": "extracted.data.total", "op": "gt", "value": 10000},
        ],
        "match": "all",
        "actions": [
            {"type": "add_tag", "params": {"tag": "approval-required"}},
            {"type": "set_review_status", "params": {"status": "needs_review"}},
        ],
    },
    {
        "name": "Redact sensitive PII",
        "description": "Produce a redacted copy when SSNs or card numbers are found.",
        "conditions": [
            {"field": "pii_types", "op": "contains", "value": "US_SSN"},
            {"field": "pii_types", "op": "contains", "value": "CREDIT_CARD"},
        ],
        "match": "any",
        "actions": [{"type": "redact_pii", "params": {}}, {"type": "add_tag", "params": {"tag": "contains-pii"}}],
    },
]
