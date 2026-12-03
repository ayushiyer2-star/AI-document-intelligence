"""Portfolio analytics and the knowledge graph. Pure functions over plain dicts (unit-testable)."""

import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

LEVELS = ("low", "medium", "high", "critical")
SPEND_TYPES = {"invoice", "receipt", "purchase_order"}
_SUFFIXES = {"inc", "ltd", "llc", "limited", "corp", "corporation", "co", "plc", "gmbh", "sa", "ag", "pvt", "private", "the", "company"}


def processing_ms(created_at: datetime, finished_at: datetime, queued_at: str | None = None) -> int:
    """Upload → fully analysed for a new document; for a re-run, measured from when the re-run was queued
    (otherwise re-analysing an old document would report hours or days of "processing")."""
    start = datetime.fromisoformat(queued_at) if queued_at else created_at
    start = start if start.tzinfo else start.replace(tzinfo=UTC)
    return max(0, int((finished_at - start).total_seconds() * 1000))


def norm_entity(name: str | None) -> str:
    """Entity linking key: 'ACME Limited.' and 'Acme Ltd' both become 'acme'."""
    words = re.sub(r"[^a-z0-9& ]+", " ", (name or "").lower()).split()
    words = [w for w in words if w not in _SUFFIXES]
    return " ".join(words)


def to_number(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        cleaned = re.sub(r"[^0-9.\-]", "", value.replace(",", ""))
        try:
            return float(cleaned) if cleaned not in ("", ".", "-") else None
        except ValueError:
            return None
    return None


def as_dict(d) -> dict:
    if isinstance(d, dict):
        return d
    keys = ("id", "filename", "doc_type", "status", "risk_level", "risk_score", "review_status", "created_at",
            "processed_at", "processing_ms", "page_count", "extracted", "risks", "summary", "ocr_used")
    return {k: getattr(d, k, None) for k in keys}


def compute_overview(docs: list[dict], approvals: list[dict], now: datetime, days: int = 30) -> dict:
    docs = [as_dict(d) for d in docs]
    start = (now - timedelta(days=days - 1)).date()
    day_keys = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    uploaded, completed = Counter(), Counter()
    for d in docs:
        if d.get("created_at") and d["created_at"].date() >= start:
            uploaded[d["created_at"].date().isoformat()] += 1
        if d.get("processed_at") and d["processed_at"].date() >= start:
            completed[d["processed_at"].date().isoformat()] += 1
    timeseries = [{"date": k, "uploaded": uploaded[k], "completed": completed[k]} for k in day_keys]

    # risk mix by ISO week (last 8 weeks, Monday start)
    week0 = (now - timedelta(days=now.weekday())).date() - timedelta(weeks=7)
    weeks = [(week0 + timedelta(weeks=i)) for i in range(8)]
    risk_weeks = {w.isoformat(): Counter() for w in weeks}
    for d in docs:
        if d.get("risk_level") and d.get("created_at"):
            wk = d["created_at"].date() - timedelta(days=d["created_at"].weekday())
            if wk.isoformat() in risk_weeks:
                risk_weeks[wk.isoformat()][d["risk_level"]] += 1
    risk_by_week = [{"week": w, **{lvl: c.get(lvl, 0) for lvl in LEVELS}} for w, c in risk_weeks.items()]

    # spend by vendor (entity-linked) and per currency
    vendors: dict[tuple[str, str], dict] = {}
    spend_by_currency: Counter = Counter()
    for d in docs:
        if d.get("doc_type") not in SPEND_TYPES:
            continue
        data = (d.get("extracted") or {}).get("data") or {}
        total = to_number(data.get("total"))
        if total is None:
            continue
        currency = (data.get("currency") or "—").upper()[:5]
        key = norm_entity(data.get("vendor_name")) or "unknown vendor"
        v = vendors.setdefault((key, currency), {"vendor": data.get("vendor_name") or "Unknown vendor", "currency": currency, "amount": 0.0, "documents": 0})
        v["amount"] += total
        v["documents"] += 1
        spend_by_currency[currency] += total
    spend = sorted(vendors.values(), key=lambda v: -v["amount"])[:10]

    # processing time by type
    proc = defaultdict(list)
    for d in docs:
        if d.get("processing_ms"):
            proc[d.get("doc_type") or "unclassified"].append(d["processing_ms"] / 1000)
    processing = sorted(({"doc_type": t, "avg_seconds": round(sum(v) / len(v), 1), "documents": len(v)} for t, v in proc.items()),
                        key=lambda r: -r["avg_seconds"])
    all_secs = [s for v in proc.values() for s in v]

    completed_docs = [d for d in docs if d.get("status") == "completed"]
    straight_through = [d for d in completed_docs if (d.get("review_status") or "none") == "none"]
    categories = Counter(r.get("category") or "other" for d in docs for r in (d.get("risks") or []))
    pending = [a for a in approvals if a.get("status") == "pending"]
    overdue = [a for a in pending if a.get("due_at") and a["due_at"] < now]

    return {
        "range_days": days,
        "kpis": {
            "documents": len(docs),
            "documents_in_range": sum(uploaded.values()),
            "pages": sum(d.get("page_count") or 0 for d in docs),
            "avg_processing_seconds": round(sum(all_secs) / len(all_secs), 1) if all_secs else None,
            "straight_through_pct": round(100 * len(straight_through) / len(completed_docs), 1) if completed_docs else None,
            "high_risk": sum(1 for d in docs if d.get("risk_level") in ("high", "critical")),
            "pending_approvals": len(pending),
            "overdue_approvals": len(overdue),
            "ocr_documents": sum(1 for d in docs if d.get("ocr_used")),
        },
        "spend_by_currency": [{"currency": c, "amount": round(a, 2)} for c, a in spend_by_currency.most_common()],
        "timeseries": timeseries,
        "risk_by_week": risk_by_week,
        "spend_by_vendor": [v | {"amount": round(v["amount"], 2)} for v in spend],
        "processing_by_type": processing,
        "risk_categories": [{"category": c, "count": n} for c, n in categories.most_common(8)],
        "doc_types": [{"doc_type": t, "count": n} for t, n in Counter(d.get("doc_type") or "unclassified" for d in docs).most_common()],
    }


def _entity_refs(d: dict) -> list[tuple[str, str, str]]:
    """(name, kind, relation) for every organisation/person a document mentions."""
    refs: list[tuple[str, str, str]] = []
    data = (d.get("extracted") or {}).get("data") or {}
    for key, rel in (("vendor_name", "vendor"), ("customer_name", "customer"), ("organization", "organization")):
        if isinstance(data.get(key), str):
            refs.append((data[key], "organization", rel))
    for p in data.get("parties") or []:
        if isinstance(p, dict) and p.get("name"):
            refs.append((p["name"], "organization", (p.get("role") or "party").lower()))
    if isinstance(data.get("name"), str) and d.get("doc_type") == "resume":
        refs.append((data["name"], "person", "candidate"))
    for key, values in ((d.get("summary") or {}).get("entities") or {}).items():
        k = key.lower()
        kind = "organization" if ("org" in k or "compan" in k) else "person" if ("people" in k or "person" in k) else None
        if kind and isinstance(values, list):
            refs += [(v, kind, "mentions") for v in values if isinstance(v, str)]
    return refs


def build_graph(docs: list[dict], max_entities: int = 150) -> dict:
    docs = [as_dict(d) for d in docs]
    entities: dict[str, dict] = {}
    edges: dict[tuple[str, str], str] = {}
    for d in docs:
        if d.get("status") != "completed":
            continue
        for name, kind, rel in _entity_refs(d):
            key = norm_entity(name)
            if len(key) < 2:
                continue
            eid = f"ent:{key}"
            e = entities.setdefault(eid, {"id": eid, "label": name.strip(), "kind": kind, "aliases": set(), "documents": set()})
            e["aliases"].add(name.strip())
            e["documents"].add(d["id"])
            edge = (f"doc:{d['id']}", eid)
            if edges.get(edge) in (None, "mentions"):  # keep the most specific relation
                edges[edge] = rel
    keep = sorted(entities.values(), key=lambda e: (-len(e["documents"]), e["label"]))[:max_entities]
    keep_ids = {e["id"] for e in keep}
    doc_ids = {f"doc:{d['id']}" for d in docs if d.get("status") == "completed"}
    nodes = [
        {"id": f"doc:{d['id']}", "label": d["filename"], "kind": "document", "doc_type": d.get("doc_type"),
         "risk_level": d.get("risk_level"), "document_id": d["id"]}
        for d in docs if f"doc:{d['id']}" in doc_ids
    ] + [
        {"id": e["id"], "label": e["label"], "kind": e["kind"], "degree": len(e["documents"]), "aliases": sorted(e["aliases"])[:5]}
        for e in keep
    ]
    links = [{"source": s, "target": t, "relation": r} for (s, t), r in edges.items() if t in keep_ids and s in doc_ids]
    shared = sum(1 for e in keep if len(e["documents"]) > 1)
    return {"nodes": nodes, "links": links, "stats": {"documents": len(doc_ids), "entities": len(keep), "shared_entities": shared}}
