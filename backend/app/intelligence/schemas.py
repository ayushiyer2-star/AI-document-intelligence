"""Pydantic schemas Claude fills via structured outputs (`messages.parse`).

Structured outputs need closed objects (additionalProperties: false), so every object here has fixed keys —
free-form dict[str, ...] fields would come back empty.
"""

from typing import Literal

from pydantic import BaseModel, Field

DOC_TYPES = [
    "invoice",
    "contract",
    "resume",
    "financial_statement",
    "purchase_order",
    "receipt",
    "legal_notice",
    "policy",
    "report",
    "letter",
    "form",
    "identity_document",
    "medical_record",
    "other",
]

DocType = Literal[
    "invoice",
    "contract",
    "resume",
    "financial_statement",
    "purchase_order",
    "receipt",
    "legal_notice",
    "policy",
    "report",
    "letter",
    "form",
    "identity_document",
    "medical_record",
    "other",
]


class Classification(BaseModel):
    doc_type: DocType
    confidence: float = Field(ge=0, le=1)
    language: str = Field(description="ISO 639-1 code, e.g. 'en'")
    title: str
    tags: list[str] = Field(default_factory=list, description="3-6 short topical tags")


class Entities(BaseModel):
    people: list[str] = Field(default_factory=list)
    organizations: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)


class Summary(BaseModel):
    executive_summary: str = Field(description="3-5 sentence overview")
    key_points: list[str] = Field(description="5-8 most important points")
    entities: Entities = Field(default_factory=Entities, description="Named entities exactly as written in the document")
    action_items: list[str] = Field(default_factory=list)
    sentiment: Literal["positive", "neutral", "negative", "mixed"] = "neutral"


class SectionSummary(BaseModel):
    summary: str
    key_points: list[str]


class Party(BaseModel):
    name: str
    role: str = ""


class LineItem(BaseModel):
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


class InvoiceData(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    vendor_name: str | None = None
    vendor_address: str | None = None
    customer_name: str | None = None
    currency: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    payment_terms: str | None = None
    line_items: list[LineItem] = Field(default_factory=list)


class ContractData(BaseModel):
    title: str | None = None
    parties: list[Party] = Field(default_factory=list)
    effective_date: str | None = None
    expiration_date: str | None = None
    term: str | None = None
    renewal: str | None = None
    termination: str | None = None
    governing_law: str | None = None
    payment_terms: str | None = None
    total_value: str | None = None
    confidentiality: bool | None = None
    liability_cap: str | None = None
    key_obligations: list[str] = Field(default_factory=list)


class Experience(BaseModel):
    title: str = ""
    company: str = ""
    period: str = ""
    summary: str = ""


class Education(BaseModel):
    degree: str = ""
    institution: str = ""
    year: str = ""


class ResumeData(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    headline: str | None = None
    years_experience: float | None = None
    skills: list[str] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)


class KeyValue(BaseModel):
    key: str
    value: str


class GenericData(BaseModel):
    title: str | None = None
    date: str | None = None
    author: str | None = None
    organization: str | None = None
    reference_numbers: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    key_values: list[KeyValue] = Field(default_factory=list)


EXTRACTION_SCHEMAS: dict[str, type[BaseModel]] = {
    "invoice": InvoiceData,
    "receipt": InvoiceData,
    "purchase_order": InvoiceData,
    "contract": ContractData,
    "legal_notice": ContractData,
    "resume": ResumeData,
}


def schema_for(doc_type: str | None) -> type[BaseModel]:
    return EXTRACTION_SCHEMAS.get(doc_type or "", GenericData)


Severity = Literal["low", "medium", "high", "critical"]


class RiskFinding(BaseModel):
    category: Literal["legal", "financial", "compliance", "privacy", "operational", "security"]
    title: str
    severity: Severity
    description: str
    evidence: str = Field(description="Short verbatim quote from the document")
    recommendation: str
    regulation: str | None = Field(default=None, description="e.g. GDPR, HIPAA, SOX, PCI-DSS, if relevant")


class RiskAssessment(BaseModel):
    findings: list[RiskFinding] = Field(default_factory=list)
    overall_assessment: str = ""


class CustomField(BaseModel):
    name: str
    description: str = ""
    type: Literal["string", "number", "date", "boolean", "list"] = "string"
