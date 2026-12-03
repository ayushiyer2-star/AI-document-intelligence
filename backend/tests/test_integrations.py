"""Unit tests for analytics, approvals, API keys, Slack, connectors and learning (no services needed)."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest

from app.analytics.overview import build_graph, compute_overview, norm_entity, processing_ms, to_number
from app.intelligence.learning import format_correction_hints
from app.security.apikeys import generate, grantable_roles, hash_key, looks_like_key
from app.services import connectors
from app.services.slack import format_answer, safe_response_url, verify_signature
from app.workflows.approvals import ApprovalError, apply_decision, can_decide, is_overdue, new_steps, parse_chain

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


# ----------------------------------------------------------------------------- API keys
def test_api_keys_are_hashed_and_scoped():
    raw, prefix, digest = generate()
    assert looks_like_key(raw) and raw.startswith(prefix) and len(prefix) == 12
    assert digest == hash_key(raw) and raw not in digest
    assert not looks_like_key("eyJhbGciOi.jwt.token")
    assert grantable_roles(["admin", "viewer"], ["analyst", "viewer"]) == ["viewer"]  # can't exceed creator


# ----------------------------------------------------------------------------- approvals
def test_approval_chain_progression():
    steps = new_steps(parse_chain("analyst, admin"))
    assert [s["status"] for s in steps] == ["pending", "waiting"]
    assert can_decide("pending", steps, 0, ["analyst"]) and not can_decide("pending", steps, 0, ["viewer"])
    steps, cur, status = apply_decision(steps, 0, "approve", "alex", "ok", NOW)
    assert (cur, status, steps[1]["status"]) == (1, "pending", "pending")
    assert not can_decide(status, steps, cur, ["analyst"]) and can_decide(status, steps, cur, ["admin"])
    steps, cur, status = apply_decision(steps, 1, "approve", "ada", "", NOW)
    assert status == "approved"


def test_approval_rejection_and_validation():
    steps, _, status = apply_decision(new_steps(["analyst", "admin"]), 0, "reject", "alex", "missing PO", NOW)
    assert status == "rejected" and steps[1]["status"] == "skipped"
    with pytest.raises(ApprovalError):
        parse_chain("analyst, ceo")
    with pytest.raises(ApprovalError):
        apply_decision(new_steps(["admin"]), 0, "maybe", "x", "", NOW)
    assert is_overdue("pending", NOW - timedelta(hours=1), NOW) and not is_overdue("approved", NOW - timedelta(hours=1), NOW)


# ----------------------------------------------------------------------------- Slack
def _sign(secret: str, ts: str, body: bytes) -> str:
    return "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()


def test_slack_signature_verification():
    body, ts = b"text=hello&response_url=https%3A%2F%2Fhooks.slack.com%2Fx", "1764676800"
    sig = _sign("s3cret", ts, body)
    assert verify_signature("s3cret", ts, body, sig, now=1764676800 + 10)
    assert not verify_signature("s3cret", ts, body + b"x", sig, now=1764676800)  # tampered body
    assert not verify_signature("s3cret", ts, body, sig, now=1764676800 + 3600)  # replayed
    assert not verify_signature("", ts, body, sig, now=1764676800)
    assert safe_response_url("https://hooks.slack.com/commands/T/1/abc")
    assert not safe_response_url("https://evil.example.com/hooks.slack.com")
    msg = format_answer("Q?", "A [1]", [{"document_id": "d1", "filename": "c.pdf", "page": 2}], "http://localhost:3000")
    assert "<http://localhost:3000/documents/d1|c.pdf, p.2>" in msg["text"]


# ----------------------------------------------------------------------------- connectors
def test_email_attachments_and_config_validation(tmp_path, monkeypatch):
    msg = EmailMessage()
    msg["Subject"] = "Invoice"
    msg.set_content("see attached")
    msg.add_attachment(b"%PDF-1.7 test", maintype="application", subtype="pdf", filename="inv.pdf")
    assert connectors.extract_attachments(msg.as_bytes()) == [("inv.pdf", b"%PDF-1.7 test")]

    with pytest.raises(connectors.ConnectorError):
        connectors.validate_config("s3", {"endpoint": "s3.amazonaws.com"})
    monkeypatch.setattr(connectors.settings, "inbox_dir", str(tmp_path))
    assert connectors.resolve_folder("scanner") == (tmp_path / "scanner").resolve()
    with pytest.raises(connectors.ConnectorError):
        connectors.resolve_folder("../../etc")  # path traversal blocked
    assert connectors.public_config("imap", {"host": "h", "password": "x"})["password"] == "••••••"


# ----------------------------------------------------------------------------- analytics & graph
DOCS = [
    {"id": "a", "filename": "inv1.pdf", "doc_type": "invoice", "status": "completed", "risk_level": "medium", "review_status": "none",
     "created_at": NOW - timedelta(days=1), "processed_at": NOW - timedelta(days=1), "processing_ms": 60000, "page_count": 1,
     "extracted": {"data": {"vendor_name": "Acme Ltd", "total": "1,200.50", "currency": "usd"}}, "risks": [{"category": "financial"}],
     "summary": {"entities": {"organizations": ["Globex Corporation"]}}},
    {"id": "b", "filename": "inv2.pdf", "doc_type": "invoice", "status": "completed", "risk_level": "high", "review_status": "needs_review",
     "created_at": NOW - timedelta(days=2), "processed_at": NOW - timedelta(days=2), "processing_ms": 120000, "page_count": 2,
     "extracted": {"data": {"vendor_name": "ACME Limited.", "total": 800, "currency": "USD"}}, "risks": [], "summary": {}},
    {"id": "c", "filename": "msa.pdf", "doc_type": "contract", "status": "completed", "risk_level": "critical", "review_status": "none",
     "created_at": NOW - timedelta(days=40), "processed_at": None, "processing_ms": None, "page_count": 9,
     "extracted": {"data": {"parties": [{"name": "Globex Corp", "role": "Customer"}]}}, "risks": [{"category": "legal"}], "summary": {}},
]


def test_entity_normalisation_and_numbers():
    assert norm_entity("ACME Limited.") == norm_entity("Acme Ltd") == "acme"
    assert to_number("USD 1,200.50") == 1200.5 and to_number(None) is None and to_number(True) is None


def test_compute_overview():
    o = compute_overview(DOCS, [{"status": "pending", "due_at": NOW - timedelta(hours=2)}], NOW, days=30)
    assert o["kpis"]["documents"] == 3 and o["kpis"]["documents_in_range"] == 2
    assert o["kpis"]["avg_processing_seconds"] == 90.0 and o["kpis"]["overdue_approvals"] == 1
    assert o["kpis"]["straight_through_pct"] == pytest.approx(66.7)
    assert o["spend_by_vendor"] == [{"vendor": "Acme Ltd", "currency": "USD", "amount": 2000.5, "documents": 2}]  # entity-linked
    assert len(o["timeseries"]) == 30 and sum(r["uploaded"] for r in o["timeseries"]) == 2
    assert sum(w["high"] + w["medium"] for w in o["risk_by_week"]) == 2


def test_processing_time_counts_reruns_from_requeue():
    uploaded = datetime(2026, 1, 1, 9, 0)  # naive timestamps from the DB are treated as UTC
    done = datetime(2026, 1, 1, 17, 0, 30, tzinfo=UTC)
    assert processing_ms(uploaded, done) == 8 * 3600 * 1000 + 30_000  # first run: upload → analysed
    requeued = datetime(2026, 1, 1, 17, 0, tzinfo=UTC).isoformat()
    assert processing_ms(uploaded, done, requeued) == 30_000  # re-run: only the re-run itself


def test_knowledge_graph_links_shared_entities():
    g = build_graph(DOCS)
    labels = {n["id"]: n for n in g["nodes"]}
    globex = labels["ent:globex"]
    assert globex["degree"] == 2 and g["stats"]["shared_entities"] >= 2  # Globex and Acme appear in 2 docs each
    assert {"source": "doc:a", "target": "ent:acme", "relation": "vendor"} in g["links"]


# ----------------------------------------------------------------------------- learning
def test_correction_hints():
    hints = format_correction_hints([
        {"doc_type": "invoice", "field": "total", "old_value": "1,200", "new_value": 1200.0},
        {"doc_type": "invoice", "field": "total", "old_value": "9", "new_value": 9.0},  # older duplicate field ignored
        {"doc_type": "contract", "field": "governing_law", "old_value": None, "new_value": "England"},
    ])
    assert set(hints) == {"invoice", "contract"}
    assert "'1,200'" in hints["invoice"] and "1200.0" in hints["invoice"] and "'9'" not in hints["invoice"]
