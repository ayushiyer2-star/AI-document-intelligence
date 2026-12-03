"""Deterministic risk & compliance rules (complement the LLM review). Pure logic, unit-tested."""

import re
from dataclasses import dataclass

SEVERITY_WEIGHT = {"low": 1, "medium": 3, "high": 6, "critical": 10}


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    title: str
    severity: str
    pattern: str
    recommendation: str
    doc_types: tuple[str, ...] = ()  # empty = all
    regulation: str | None = None


RULES: list[Rule] = [
    Rule("auto_renewal", "legal", "Automatic renewal clause", "medium",
         r"\b(automatic(ally)?\s+renew|auto[- ]renew|shall\s+renew\s+automatically)",
         "Confirm the notice period to opt out and calendar the renewal date.", ("contract",)),
    Rule("unlimited_liability", "legal", "Unlimited or uncapped liability", "high",
         r"\b(unlimited\s+liability|without\s+limit(ation)?\s+of\s+liability|liability\s+shall\s+not\s+be\s+limited)",
         "Negotiate a liability cap (e.g. 12 months of fees).", ("contract",)),
    Rule("indemnify", "legal", "Broad indemnification obligation", "medium",
         r"\b(indemnif(y|ies|ication)|hold\s+harmless)",
         "Check that indemnities are mutual and limited to third-party claims.", ("contract",)),
    Rule("termination_convenience", "legal", "Termination for convenience", "low",
         r"terminat\w*\s+(this\s+agreement\s+)?(at\s+any\s+time|for\s+convenience|without\s+cause)",
         "Assess revenue/continuity impact of unilateral termination.", ("contract",)),
    Rule("exclusivity", "legal", "Exclusivity / non-compete restriction", "medium",
         r"\b(exclusive(ly)?\s+(supplier|provider|rights?)|non[- ]compete|shall\s+not\s+compete)",
         "Verify scope, territory and duration of exclusivity.", ("contract",)),
    Rule("late_penalty", "financial", "Late payment penalties / interest", "low",
         r"\b(late\s+(fee|payment\s+(charge|penalty|interest))|interest\s+at\s+\d+(\.\d+)?\s*%)",
         "Ensure payment SLAs are tracked to avoid penalties."),
    Rule("liquidated_damages", "financial", "Liquidated damages / penalty clause", "high",
         r"\bliquidated\s+damages\b",
         "Quantify maximum exposure and compare with contract value.", ("contract",)),
    Rule("personal_data_transfer", "privacy", "Cross-border personal data transfer", "high",
         r"\b(transfer\w*\s+(of\s+)?personal\s+data\s+(outside|to\s+third\s+countr)|standard\s+contractual\s+clauses)",
         "Confirm SCCs / adequacy decision and a DPA are in place.", regulation="GDPR"),
    Rule("health_data", "privacy", "Protected health information referenced", "high",
         r"\b(protected\s+health\s+information|PHI|diagnos(is|ed)|medical\s+record)",
         "Restrict access and confirm a BAA exists with processors.", regulation="HIPAA"),
    Rule("card_data", "security", "Payment card data present", "critical",
         r"\b(?:\d[ -]?){13,16}\b(?=.*\b(exp|cvv|card)\b)",
         "Remove or tokenize card numbers; documents must not store PAN.", regulation="PCI-DSS"),
    Rule("confidential_marking", "compliance", "Document marked confidential", "low",
         r"\b(strictly\s+confidential|confidential\s+information|attorney[- ]client\s+privileged)",
         "Apply the matching data-classification label and restrict sharing."),
    Rule("governing_law_missing", "legal", "No governing-law clause found", "medium", r"(?!x)x",
         "Add a governing law and jurisdiction clause.", ("contract",)),
]


def run_rules(text: str, doc_type: str | None) -> list[dict]:
    findings: list[dict] = []
    lowered = text or ""
    for rule in RULES:
        if rule.doc_types and doc_type not in rule.doc_types:
            continue
        if rule.id == "governing_law_missing":
            if not re.search(r"govern(ed|ing)\s+(by\s+the\s+)?law", lowered, re.IGNORECASE):
                findings.append(_finding(rule, ""))
            continue
        m = re.search(rule.pattern, lowered, re.IGNORECASE | re.DOTALL)
        if m:
            start = max(m.start() - 80, 0)
            evidence = re.sub(r"\s+", " ", lowered[start : m.end() + 80]).strip()
            findings.append(_finding(rule, evidence))
    return findings


def _finding(rule: Rule, evidence: str) -> dict:
    return {
        "source": "rule",
        "rule_id": rule.id,
        "category": rule.category,
        "title": rule.title,
        "severity": rule.severity,
        "description": rule.title,
        "evidence": evidence[:300],
        "recommendation": rule.recommendation,
        "regulation": rule.regulation,
    }


def pii_findings(pii: list[dict]) -> list[dict]:
    """Turn Presidio results into compliance findings."""
    sensitive = {"CREDIT_CARD", "US_SSN", "IBAN_CODE", "US_PASSPORT", "US_BANK_NUMBER", "MEDICAL_LICENSE", "UK_NHS"}
    out = []
    for g in pii:
        sev = "high" if g["entity_type"] in sensitive else ("medium" if g["count"] >= 5 else "low")
        out.append(
            {
                "source": "presidio",
                "category": "privacy",
                "title": f"PII detected: {g['entity_type']} ×{g['count']}",
                "severity": sev,
                "description": f"Presidio found {g['count']} {g['entity_type']} entities (max score {g['max_score']}).",
                "evidence": ", ".join(g.get("samples", [])),
                "recommendation": "Redact before sharing externally; restrict access per data-classification policy.",
                "regulation": "GDPR",
            }
        )
    return out


def score(findings: list[dict]) -> tuple[float, str]:
    """0-100 risk score and level. Saturating sum so many low findings don't dominate one critical."""
    if not findings:
        return 0.0, "low"
    raw = sum(SEVERITY_WEIGHT.get(f.get("severity", "low"), 1) for f in findings)
    value = round(100 * (1 - 0.92**raw), 1)
    worst = max(SEVERITY_WEIGHT.get(f.get("severity", "low"), 1) for f in findings)
    if worst >= SEVERITY_WEIGHT["critical"]:
        level = "critical"
    elif worst >= SEVERITY_WEIGHT["high"] or value >= 55:
        level = "high"
    elif worst >= SEVERITY_WEIGHT["medium"] or value >= 20:
        level = "medium"
    else:
        level = "low"
    return value, level
