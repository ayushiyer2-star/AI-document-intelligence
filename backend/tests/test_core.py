"""Unit tests for pure logic (no external services or ML models required)."""

import pytest

from app.intelligence import risk_rules
from app.security.rbac import User, permissions_for
from app.services.chunking import chunk_pages
from app.services.hybrid import rrf_fuse
from app.services.ingestion import IngestionError, detect_kind, inspect
from app.workflows.conditions import DEFAULT_RULES, document_context, evaluate, resolve, rule_matches


# ----------------------------------------------------------------------------- ingestion
def test_detect_kind_by_extension_and_magic():
    assert detect_kind("a.pdf", b"%PDF-1.7") == "pdf"
    assert detect_kind("scan.png", b"\x89PNG\r\n") == "image"
    assert detect_kind("notes.txt", b"hello") == "text"
    assert detect_kind("contract.docx", b"PK\x03\x04") == "office"
    # bytes win over a misleading extension
    assert detect_kind("report.txt", b"%PDF-1.4") == "pdf"


def test_detect_kind_rejects_bad_files():
    with pytest.raises(IngestionError):
        detect_kind("evil.exe", b"MZ")
    with pytest.raises(IngestionError):
        detect_kind("broken.docx", b"not a zip")
    with pytest.raises(IngestionError):
        detect_kind("file.xyz", b"???")


def test_inspect_sanitizes_name_and_hashes():
    info = inspect("../../etc/report.pdf", b"%PDF-1.7 data", max_bytes=1024)
    assert info.filename == "report.pdf"
    assert len(info.sha256) == 64
    with pytest.raises(IngestionError):
        inspect("big.pdf", b"%PDF" + b"0" * 2000, max_bytes=1000)
    with pytest.raises(IngestionError):
        inspect("empty.pdf", b"", max_bytes=1000)


# ----------------------------------------------------------------------------- chunking
def test_chunking_keeps_page_numbers():
    pages = [{"page": 1, "text": "A" * 2500}, {"page": 2, "text": ""}, {"page": 3, "text": "short text"}]
    chunks = chunk_pages(pages, size=1000, overlap=100)
    assert {c.page for c in chunks} == {1, 3}
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert all(len(c.text) <= 1000 for c in chunks)


# ----------------------------------------------------------------------------- hybrid search
def test_rrf_fusion_prefers_items_in_both_lists():
    a = [{"document_id": "d", "chunk_index": i, "text": str(i)} for i in (1, 2, 3)]
    b = [{"document_id": "d", "chunk_index": i, "text": str(i)} for i in (3, 4)]
    fused = rrf_fuse([a, b], top_k=3)
    assert fused[0]["chunk_index"] == 3
    assert len(fused) == 3


# ----------------------------------------------------------------------------- risk
CONTRACT = (
    "This Agreement shall automatically renew for successive one-year terms. "
    "The Supplier shall indemnify and hold harmless the Customer. Liquidated damages of $10,000 per day apply."
)


def test_risk_rules_detect_contract_clauses():
    ids = {f["rule_id"] for f in risk_rules.run_rules(CONTRACT, "contract")}
    assert {"auto_renewal", "indemnify", "liquidated_damages", "governing_law_missing"} <= ids
    # contract-only rules don't fire for invoices
    assert "auto_renewal" not in {f["rule_id"] for f in risk_rules.run_rules(CONTRACT, "invoice")}


def test_risk_score_levels():
    assert risk_rules.score([]) == (0.0, "low")
    assert risk_rules.score([{"severity": "low"}])[1] == "low"
    assert risk_rules.score([{"severity": "medium"}])[1] == "medium"
    assert risk_rules.score([{"severity": "high"}])[1] == "high"
    assert risk_rules.score([{"severity": "critical"}])[1] == "critical"
    value, _ = risk_rules.score([{"severity": "low"}] * 50)
    assert 0 < value <= 100


def test_pii_findings_severity():
    out = risk_rules.pii_findings([{"entity_type": "US_SSN", "count": 1, "max_score": 0.9, "samples": ["12***89"]}])
    assert out[0]["severity"] == "high"


# ----------------------------------------------------------------------------- RBAC
def test_rbac_permissions():
    assert "documents:delete" not in permissions_for(["analyst"])
    assert "documents:delete" in permissions_for(["admin"])
    assert User(id="1", username="v", roles=["viewer"]).can("chat:use")
    assert not User(id="1", username="v", roles=["viewer"]).can("documents:write")
    assert permissions_for(["unknown"]) == set()


# ----------------------------------------------------------------------------- workflows
DOC = {
    "id": "x",
    "filename": "inv.pdf",
    "doc_type": "invoice",
    "risk_level": "high",
    "risk_score": 62.5,
    "tags": ["finance"],
    "pii": [{"entity_type": "US_SSN", "count": 1}],
    "risks": [{"category": "privacy"}],
    "extracted": {"data": {"total": 15000, "vendor_name": "Acme"}},
}


def test_conditions():
    ctx = document_context(DOC)
    assert resolve(ctx, "extracted.data.vendor_name") == "Acme"
    assert evaluate({"field": "doc_type", "op": "eq", "value": "INVOICE"}, ctx)
    assert evaluate({"field": "risk_score", "op": "gte", "value": 60}, ctx)
    assert evaluate({"field": "pii_types", "op": "contains", "value": "US_SSN"}, ctx)
    assert evaluate({"field": "risk_level", "op": "in", "value": ["high", "critical"]}, ctx)
    assert evaluate({"field": "risk_level", "op": "in", "value": "medium, high"}, ctx)
    assert evaluate({"field": "filename", "op": "matches", "value": r"\.pdf$"}, ctx)
    assert not evaluate({"field": "missing.path", "op": "exists"}, ctx)
    assert not evaluate({"field": "risk_score", "op": "gt", "value": "abc"}, ctx)


def test_default_rules_match_sample_document():
    ctx = document_context(DOC)
    matched = [r["name"] for r in DEFAULT_RULES if rule_matches(r["conditions"], ctx, r["match"])]
    assert matched == ["Escalate high-risk documents", "Large invoice approval", "Redact sensitive PII"]
    assert rule_matches([], ctx)
