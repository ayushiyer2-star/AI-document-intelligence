"""API request/response models."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.intelligence.schemas import CustomField


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    content_type: str
    size_bytes: int
    source: str
    uploaded_by: str
    visibility: str = "org"
    status: str
    progress: int
    error: str | None
    page_count: int
    ocr_used: bool
    ocr_confidence: float | None
    doc_type: str | None
    risk_score: float | None
    risk_level: str | None
    review_status: str
    tags: list[str]
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None = None
    processing_ms: int | None = None


class DocumentDetail(DocumentOut):
    classification: dict | None
    summary: dict | None
    extracted: dict | None
    risks: list | None
    pii: list | None
    tables: list | None
    file_metadata: dict | None
    pages: list | None


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int


class UploadResult(BaseModel):
    document: DocumentOut
    duplicate: bool = False


class UrlIngest(BaseModel):
    url: HttpUrl
    filename: str | None = None
    visibility: str = Field(default="org", pattern="^(org|private)$")


class VisibilityUpdate(BaseModel):
    visibility: str = Field(pattern="^(org|private)$")


class ReviewUpdate(BaseModel):
    review_status: str = Field(pattern="^(none|needs_review|approved|rejected|escalated|archived)$")
    tags: list[str] | None = None


class CustomExtractRequest(BaseModel):
    fields: list[CustomField] = Field(min_length=1, max_length=40)
    instructions: str = ""


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    document_ids: list[str] = Field(default_factory=list)
    model: str | None = Field(default=None, description="One of CLAUDE_MODELS_ALLOWED; defaults to CLAUDE_MODEL")


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    sources: list | None
    created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    document_ids: list[str]
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    document_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=10, ge=1, le=50)


class Condition(BaseModel):
    field: str
    op: str = Field(pattern="^(eq|neq|gt|gte|lt|lte|contains|not_contains|in|exists|matches)$")
    value: str | float | int | bool | list | None = None


class Action(BaseModel):
    type: str = Field(pattern="^(add_tag|set_review_status|webhook_n8n|webhook|redact_pii|custom_extraction|request_approval|notify|export_webhook)$")
    params: dict = Field(default_factory=dict)


class WorkflowRuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = ""
    enabled: bool = True
    trigger: str = Field(default="document.analyzed", pattern="^(document\\.analyzed|document\\.quarantined|manual)$")
    conditions: list[Condition] = Field(default_factory=list)
    match: str = Field(default="all", pattern="^(all|any)$")
    actions: list[Action] = Field(min_length=1)


class WorkflowRuleOut(WorkflowRuleIn):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_by: str
    created_at: datetime


class WorkflowRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_id: str | None
    rule_name: str
    document_id: str | None
    status: str
    results: list
    created_at: datetime


class RunWorkflowRequest(BaseModel):
    document_id: str
    rule_ids: list[str] | None = None


class N8nCallback(BaseModel):
    document_id: str
    action: str = Field(pattern="^(escalated|archived|approved|needs_review|tag)$")
    note: str = ""
    tag: str | None = None


class EvalRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1)
    questions: list[dict] = Field(default_factory=list, description="[{question, reference?}] — empty = auto-generate")
    num_questions: int = Field(default=5, ge=1, le=30)


class EvalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    document_ids: list[str]
    metrics: dict | None
    samples: list | None
    error: str | None
    created_at: datetime


# --------------------------------------------------------------------------- review & collaboration
class ApprovalCreate(BaseModel):
    document_id: str
    chain: list[str] = Field(default_factory=lambda: ["analyst", "admin"], min_length=1, max_length=5)
    due_hours: int | None = Field(default=48, ge=1, le=24 * 60)
    title: str = Field(default="", max_length=255)
    note: str = Field(default="", max_length=2000)


class ApprovalDecision(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    comment: str = Field(default="", max_length=2000)


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    title: str
    note: str
    steps: list
    current_step: int
    status: str
    requested_by: str
    due_at: datetime | None
    created_at: datetime
    completed_at: datetime | None
    filename: str | None = None
    overdue: bool = False
    can_decide: bool = False


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    user_id: str
    body: str
    created_at: datetime


class ExtractedPatch(BaseModel):
    changes: dict[str, str | float | int | bool | list | None] = Field(min_length=1, max_length=50)


class DocumentTypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    description: str = Field(default="", max_length=1000)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    fields: list[CustomField] = Field(min_length=1, max_length=40)
    enabled: bool = True


class DocumentTypeOut(DocumentTypeIn):
    model_config = ConfigDict(from_attributes=True)

    id: str
    key: str
    created_by: str
    created_at: datetime


# --------------------------------------------------------------------------- integrations
class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    roles: list[str] = Field(default_factory=lambda: ["viewer"], min_length=1)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    prefix: str
    roles: list[str]
    created_by: str
    created_at: datetime
    last_used_at: datetime | None
    revoked: bool


class ConnectorIn(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    kind: str = Field(pattern="^(s3|imap|folder|gdrive|m365)$")
    config: dict = Field(default_factory=dict)
    enabled: bool = True


class ConnectorOut(BaseModel):
    id: str
    name: str
    kind: str
    config: dict
    enabled: bool
    last_run_at: datetime | None
    last_status: str
    last_error: str | None
    items_ingested: int
    created_at: datetime


class IntegrationSettingsIn(BaseModel):
    slack_webhook_url: str | None = Field(default=None, max_length=500)
    teams_webhook_url: str | None = Field(default=None, max_length=1000)
    slack_signing_secret: str | None = Field(default=None, max_length=200)


class NotifyTest(BaseModel):
    channel: str = Field(pattern="^(slack|teams)$")
