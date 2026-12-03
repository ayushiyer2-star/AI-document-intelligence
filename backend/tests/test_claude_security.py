"""Tests for the Claude AI layer, the AI gateway, document access control, rate limiting, production checks and the
Google Drive / Microsoft 365 connectors. No network or API key needed: the Anthropic client and HTTP are faked."""

import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.config import DEFAULT_SECRETS, Settings, settings
from app.security import access, ratelimit
from app.security.rbac import User
from app.services import connectors, llm


# ----------------------------------------------------------------------------- fakes
class Usage:
    input_tokens = 12
    output_tokens = 5


def fake_response(text="", stop_reason="end_turn", parsed=None):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop_reason, usage=Usage(),
                           model="claude-opus-5-5", parsed_output=parsed, stop_details=None)


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    def parse(self, **kw):
        self.calls.append(kw)
        return self.response

    def create(self, **kw):
        self.calls.append(kw)
        return self.response


@pytest.fixture
def fake_claude(monkeypatch):
    """Replace the Anthropic client with a recorder and pretend a key is configured."""
    holder = {}

    def install(response):
        msgs = FakeMessages(response)
        monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
        holder["messages"] = msgs
        return msgs

    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "_langfuse", lambda: None)
    return install


class Verdict(BaseModel):
    label: str
    score: float


# ----------------------------------------------------------------------------- model selection / options
def test_resolve_model_only_allows_the_allow_list(monkeypatch):
    monkeypatch.setattr(settings, "claude_model", "claude-opus-5-5")
    monkeypatch.setattr(settings, "claude_models_allowed", ["claude-opus-5-5", "claude-haiku-5-5"])
    assert llm.resolve_model("claude-haiku-5-5") == "claude-haiku-5-5"
    assert llm.resolve_model("claude-some-other-model") == "claude-opus-5-5"
    assert llm.resolve_model(None) == "claude-opus-5-5"


def test_request_options_effort_and_fallback(monkeypatch):
    monkeypatch.setattr(settings, "claude_model", "claude-opus-5-5")
    monkeypatch.setattr(settings, "claude_models_allowed", ["claude-opus-5-5", "claude-haiku-5-5"])
    monkeypatch.setattr(settings, "claude_fallbacks", True)
    opts = llm.request_options("high")
    assert opts["model"] == "claude-opus-5-5"
    assert opts["output_config"] == {"effort": "high"}
    assert opts["betas"] == [llm.FALLBACK_BETA] and opts["fallbacks"] == "default"
    assert "temperature" not in opts and "thinking" not in opts  # adaptive thinking is the model default
    assert llm.request_options("bogus")["output_config"]["effort"] == "medium"
    haiku = llm.request_options("low", "claude-haiku-5-5")
    assert "betas" not in haiku and "fallbacks" not in haiku  # fallback beta only on supported models
    monkeypatch.setattr(settings, "claude_fallbacks", False)
    assert "betas" not in llm.request_options("low")


def test_to_claude_messages_starts_with_user_and_trims():
    history = [{"role": "assistant", "content": "Hi! Ask me anything."}, {"role": "user", "content": "Q1"},
               {"role": "assistant", "content": "A1"}, {"role": "user", "content": "   "}]
    turns = llm.to_claude_messages(history, "Q2")
    assert turns[0] == {"role": "user", "content": "Q1"}
    assert turns[-1] == {"role": "user", "content": "Q2"}
    assert all(t["content"].strip() for t in turns)
    long = llm.to_claude_messages([{"role": "user", "content": "x" * 10_000}], "q", max_chars=100)
    assert len(long[0]["content"]) == 100


# ----------------------------------------------------------------------------- calls
def test_invoke_structured_uses_structured_outputs(fake_claude):
    msgs = fake_claude(fake_response(parsed=Verdict(label="invoice", score=0.9)))
    out = llm.invoke_structured("classify", "<document>INVOICE #1</document>", Verdict, effort="low", name="classify")
    assert out.label == "invoice"
    call = msgs.calls[0]
    assert call["output_format"] is Verdict
    assert call["messages"] == [{"role": "user", "content": "<document>INVOICE #1</document>"}]
    assert call["output_config"]["effort"] == "low"


def test_refusal_and_truncation_become_user_facing_errors(fake_claude):
    fake_claude(fake_response(stop_reason="refusal"))
    with pytest.raises(llm.LLMError, match="declined"):
        llm.invoke_text("sys", "user")
    fake_claude(fake_response(text="partial", stop_reason="max_tokens"))
    with pytest.raises(llm.LLMError, match="cut off"):
        llm.invoke_text("sys", "user")
    fake_claude(fake_response(parsed=None))
    with pytest.raises(llm.LLMError, match="no Verdict"):
        llm.invoke_structured("sys", "user", Verdict)


def test_missing_key_is_reported_not_crashing(monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: False)
    with pytest.raises(llm.LLMError, match="ANTHROPIC_API_KEY"):
        llm.invoke_text("sys", "user")
    h = llm.health()
    assert h["ok"] is False and "ANTHROPIC_API_KEY" in h["error"] and h["provider"] == "anthropic"


def test_friendly_errors_never_leak_raw_exceptions():
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    import anthropic

    auth = anthropic.AuthenticationError("bad key", response=httpx.Response(401, request=req), body=None)
    assert "API key" in str(llm.friendly_error(auth))
    limited = anthropic.RateLimitError("slow down", response=httpx.Response(429, request=req), body=None)
    assert "rate-limiting" in str(llm.friendly_error(limited))
    assert "reach the Anthropic API" in str(llm.friendly_error(anthropic.APIConnectionError(request=req)))


# ----------------------------------------------------------------------------- AI gateway (/api/ai)
@pytest.fixture
def gateway(monkeypatch):
    from app.api import ai

    monkeypatch.setattr(settings, "auth_enabled", False)
    monkeypatch.setattr(settings, "claude_models_allowed", ["claude-opus-5-5", "claude-haiku-5-5"])
    monkeypatch.setattr(ai, "check_ai_rate", lambda user_id: None)
    monkeypatch.setattr(ai, "_audit", lambda *a, **k: None)
    monkeypatch.setattr(llm, "_langfuse", lambda: None)
    app = FastAPI()
    app.include_router(ai.router)
    return TestClient(app)


def _events(resp) -> list[dict]:
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_gateway_streams_tokens(gateway, monkeypatch):
    seen = {}

    async def fake_stream(system, messages, config=None, **kw):
        seen.update(system=system, messages=messages, **kw)
        for t in ("Hello", " world"):
            yield t

    monkeypatch.setattr(llm, "stream_text", fake_stream)
    r = gateway.post("/api/ai/chat", json={"system": "Be brief.", "messages": [{"role": "user", "content": "Hi"}],
                                           "model": "claude-haiku-5-5", "effort": "low", "max_tokens": 100})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = _events(r)
    assert "".join(e["content"] for e in ev if e["type"] == "token") == "Hello world"
    assert ev[-1] == {"type": "done", "model": "claude-haiku-5-5"}
    assert seen["model"] == "claude-haiku-5-5" and seen["effort"] == "low" and seen["max_tokens"] == 100


def test_gateway_rejects_bad_requests(gateway, monkeypatch):
    monkeypatch.setattr(settings, "ai_max_input_chars", 50)
    msg = [{"role": "user", "content": "x" * 60}]
    assert gateway.post("/api/ai/chat", json={"messages": msg}).status_code == 413
    monkeypatch.setattr(settings, "ai_max_input_chars", 120_000)
    assert gateway.post("/api/ai/chat", json={"messages": [{"role": "assistant", "content": "hi"}]}).status_code == 422
    assert gateway.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "hi"}], "model": "gpt-4"}).status_code == 422
    assert gateway.post("/api/ai/chat", json={"messages": [{"role": "system", "content": "hi"}]}).status_code == 422
    assert gateway.post("/api/ai/embed", json={"texts": ["x" * 8001]}).status_code == 413


def test_gateway_reports_claude_errors_as_events(gateway, monkeypatch):
    async def failing(*a, **kw):
        raise llm.LLMError("Claude declined this request: test")
        yield  # pragma: no cover

    monkeypatch.setattr(llm, "stream_text", failing)
    ev = _events(gateway.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "hi"}]}))
    assert ev == [{"type": "error", "message": "Claude declined this request: test"}]


def test_gateway_status_lists_allowed_models(gateway, monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: False)
    body = gateway.get("/api/ai/status").json()
    assert body["ok"] is False and body["allowed"] == ["claude-opus-5-5", "claude-haiku-5-5"]
    assert "default_model" in body and "embedding_model" in body


# ----------------------------------------------------------------------------- document access control
ADMIN = User(id="1", username="root", roles=["admin"])
ANA = User(id="2", username="ana", roles=["analyst"])
BOB = User(id="3", username="bob", roles=["viewer"])


def test_private_documents_are_only_visible_to_owner_and_admins():
    private = SimpleNamespace(visibility="private", uploaded_by="ana")
    shared = SimpleNamespace(visibility="org", uploaded_by="ana")
    legacy = SimpleNamespace(visibility=None, uploaded_by="ana")
    assert access.can_see(private, ANA) and access.can_see(private, ADMIN)
    assert not access.can_see(private, BOB)
    assert access.can_see(shared, BOB) and access.can_see(legacy, BOB)
    assert access.can_manage(private, ANA) and access.can_manage(shared, ADMIN)
    assert not access.can_manage(shared, BOB)


def test_scoped_search_never_returns_hidden_passages(monkeypatch):
    import app.services.hybrid as hybrid

    calls = []

    def fake_search(query, top_k, document_ids):
        calls.append((top_k, document_ids))
        return [{"document_id": d, "text": d} for d in ("secret", "a", "secret", "b", "c")][:top_k]

    monkeypatch.setattr(hybrid, "hybrid_search", fake_search)
    hits = access.scoped_search("q", 2, None, {"secret"})
    assert [h["document_id"] for h in hits] == ["a", "b"]
    assert calls[-1] == (8, None)  # over-fetched
    assert access.scoped_search("q", 3, ["secret"], {"secret"}) == []
    access.scoped_search("q", 3, ["secret", "a"], {"secret"})
    assert calls[-1] == (3, ["a"])


# ----------------------------------------------------------------------------- rate limiting
class FakeRedis:
    def __init__(self):
        self.counts: dict[str, int] = {}

    def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def expire(self, key, ttl):
        pass


def test_ai_rate_limit(monkeypatch):
    from fastapi import HTTPException

    fake = FakeRedis()
    monkeypatch.setattr(ratelimit, "_redis", lambda: fake)
    for _ in range(3):
        ratelimit.check_ai_rate("u1", limit=3)
    with pytest.raises(HTTPException) as exc:
        ratelimit.check_ai_rate("u1", limit=3)
    assert exc.value.status_code == 429 and exc.value.headers["Retry-After"] == "60"
    ratelimit.check_ai_rate("u2", limit=3)  # other users are unaffected


def test_rate_limit_fails_open_without_redis(monkeypatch):
    def broken():
        raise ConnectionError("redis down")

    monkeypatch.setattr(ratelimit, "_redis", broken)
    ratelimit.check_ai_rate("u1", limit=1)
    ratelimit.check_ai_rate("u1", limit=1)


# ----------------------------------------------------------------------------- production configuration
def test_production_refuses_unsafe_defaults():
    dev = Settings(_env_file=None, app_env="development")
    assert dev.production_problems() == []
    prod = Settings(_env_file=None, app_env="production", auth_enabled=False, clamav_fail_closed=False, **DEFAULT_SECRETS,
                    database_url="postgresql+psycopg://docintel:docintel@postgres:5432/docintel",
                    cors_origins=["http://docintel.example.com"])
    problems = " | ".join(prod.production_problems())
    for needle in ("SECRET_KEY", "SERVICE_API_KEY", "AUTH_ENABLED", "CLAMAV_FAIL_CLOSED", "DATABASE_URL", "CORS_ORIGINS"):
        assert needle in problems
    safe = Settings(_env_file=None, app_env="production", auth_enabled=True, clamav_fail_closed=True,
                    secret_key="s" * 40, service_api_key="k" * 40, minio_secret_key="m" * 40,
                    database_url="postgresql+psycopg://docintel:Str0ng-pass@postgres:5432/docintel",
                    cors_origins=["https://docintel.example.com"])
    assert safe.production_problems() == []


# ----------------------------------------------------------------------------- Google Drive / Microsoft 365
def _rsa_pem() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def test_cloud_connector_config_validation():
    sa = json.dumps({"client_email": "bot@proj.iam.gserviceaccount.com", "private_key": "-----BEGIN PRIVATE KEY-----"})
    assert connectors.validate_config("gdrive", {"folder_id": "1AbC-dEf_9", "service_account_json": sa})["folder_id"] == "1AbC-dEf_9"
    with pytest.raises(connectors.ConnectorError):
        connectors.validate_config("gdrive", {"folder_id": "x' or '1'='1", "service_account_json": sa})  # Drive query injection
    with pytest.raises(connectors.ConnectorError):
        connectors.validate_config("gdrive", {"folder_id": "abc", "service_account_json": "{not json"})
    base = {"tenant_id": "contoso-tenant", "client_id": "app-123", "client_secret": "s"}
    assert connectors.validate_config("m365", {**base, "site": "contoso.sharepoint.com/sites/Finance"})
    assert connectors.validate_config("m365", {**base, "user": "ana@contoso.com"})
    for bad in ({}, {"site": "evil.example.com/sites/x"}, {"user": "not an email"}, {"drive_id": "../x"}):
        with pytest.raises(connectors.ConnectorError):
            connectors.validate_config("m365", {**base, **bad})
    assert connectors.SECRETS["gdrive"] == ["service_account_json"] and connectors.SECRETS["m365"] == ["client_secret"]


def test_google_token_signs_a_jwt_assertion():
    import jwt

    pem = _rsa_pem()
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["form"] = dict(x.split("=", 1) for x in request.content.decode().split("&"))
        return httpx.Response(200, json={"access_token": "tok"})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert connectors.google_token({"client_email": "bot@p.iam.gserviceaccount.com", "private_key": pem}, http) == "tok"
    assert seen["url"] == "https://oauth2.googleapis.com/token"
    claims = jwt.decode(seen["form"]["assertion"], options={"verify_signature": False})
    assert claims["scope"].endswith("/auth/drive.readonly") and claims["iss"] == "bot@p.iam.gserviceaccount.com"
    with pytest.raises(connectors.ConnectorError):  # a tampered key file must not redirect the token request
        connectors.google_token({"client_email": "x", "private_key": pem, "token_uri": "https://evil.example.com/token"}, http)


class Conn(SimpleNamespace):
    pass


def _patch_http(monkeypatch, handler):
    monkeypatch.setattr(connectors, "_http", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    ingested = []
    def fake_ingest(db, c, name, data, result):
        ingested.append((name, data))
        result["ingested"] += 1

    monkeypatch.setattr(connectors, "_ingest", fake_ingest)
    return ingested


def test_gdrive_lists_pages_exports_google_docs_and_skips_seen(monkeypatch):
    def handler(request: httpx.Request):
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/"):
            return httpx.Response(200, json={"access_token": "tok"})
        assert request.headers["Authorization"] == "Bearer tok"
        if request.url.path == "/drive/v3/files":
            if request.url.params.get("pageToken") == "p2":
                doc = {"id": "f3", "name": "Policy", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "t"}
                return httpx.Response(200, json={"files": [doc]})
            return httpx.Response(200, json={"nextPageToken": "p2", "files": [
                {"id": "f1", "name": "contract.pdf", "mimeType": "application/pdf", "md5Checksum": "aa", "size": "10"},
                {"id": "f2", "name": "Sub", "mimeType": "application/vnd.google-apps.folder"},
                {"id": "f4", "name": "seen.pdf", "mimeType": "application/pdf", "md5Checksum": "bb", "size": "5"}]})
        if request.url.path.endswith("/f3/export") and request.url.params.get("mimeType") == "application/pdf":
            return httpx.Response(200, content=b"%PDF-export")
        if request.url.path.endswith("/f1"):
            return httpx.Response(200, content=b"%PDF-1.7")
        return httpx.Response(404)

    ingested = _patch_http(monkeypatch, handler)
    c = Conn(state={"seen": ["f4:bb"]})
    result = {"found": 0, "ingested": 0, "duplicates": 0, "skipped": 0, "errors": []}
    sa = json.dumps({"client_email": "bot@p.iam.gserviceaccount.com", "private_key": _rsa_pem()})
    connectors._run_gdrive(None, c, {"folder_id": "fold", "service_account_json": sa}, result, dry=False)
    assert sorted(ingested) == [("Policy.pdf", b"%PDF-export"), ("contract.pdf", b"%PDF-1.7")]
    assert result["found"] == 2 and set(c.state["seen"]) >= {"f1:aa", "f3:t", "f4:bb"}


def test_m365_follows_graph_paging_only(monkeypatch):
    g = "https://graph.microsoft.com/v1.0"

    def handler(request: httpx.Request):
        url = str(request.url)
        if url.startswith("https://login.microsoftonline.com/contoso/oauth2/v2.0/token"):
            return httpx.Response(200, json={"access_token": "tok"})
        if "/users/ana" in url and url.endswith("/drive"):
            return httpx.Response(200, json={"id": "drv"})
        if url.startswith(f"{g}/drives/drv/root/children"):
            files = [{"id": "i1", "name": "a.pdf", "file": {}, "cTag": "c1", "size": 3}, {"id": "dir", "name": "x", "folder": {}}]
            return httpx.Response(200, json={"value": files, "@odata.nextLink": "https://attacker.example.com/steal"})
        return httpx.Response(404)

    _patch_http(monkeypatch, handler)
    cfg = {"tenant_id": "contoso", "client_id": "app", "client_secret": "s", "user": "ana@contoso.com"}
    result = {"found": 0, "ingested": 0, "duplicates": 0, "skipped": 0, "errors": []}
    with pytest.raises(connectors.ConnectorError, match="paging link"):
        connectors._run_m365(None, Conn(state={}), cfg, result, dry=False)


# ----------------------------------------------------------------------------- RAG chat graph (LangGraph + Claude)
def test_chat_graph_streams_cited_answer_without_hidden_documents(monkeypatch):
    import asyncio

    from app.intelligence import chat_graph

    searched = {}

    def fake_scoped(query, top_k, document_ids, hidden):
        searched.update(query=query, hidden=hidden)
        return [{"document_id": "d1", "filename": 'msa "final".pdf', "page": 2, "chunk_index": 0, "score": 0.9,
                 "text": "Fees are USD 240,000 per year."}]

    async def fake_condense(system, messages, config=None, **kw):
        return "annual fee in the MSA"

    seen = {}

    async def fake_stream(system, messages, config=None, **kw):
        seen.update(system=system, messages=messages, model=kw.get("model"))
        for t in ("USD 240,000", " per year [1]."):
            yield t

    import app.security.access as access_mod

    monkeypatch.setattr(access_mod, "scoped_search", fake_scoped)
    monkeypatch.setattr(llm, "ainvoke_text", fake_condense)
    monkeypatch.setattr(llm, "stream_text", fake_stream)
    monkeypatch.setattr(llm, "_langfuse", lambda: None)
    monkeypatch.setattr(chat_graph, "_graph", None)

    async def collect():
        return [e async for e in chat_graph.stream_answer("and the fee?", [{"role": "user", "content": "Tell me about the MSA"},
                                                                          {"role": "assistant", "content": "It is a 24-month deal."}],
                                                          [], user_id="ana", hidden_ids={"secret-doc"})]

    events = asyncio.run(collect())
    kinds = [e["type"] for e in events]
    assert kinds[0] == "sources" and kinds[-1] == "done" and kinds.count("token") == 2
    assert events[-1]["answer"] == "USD 240,000 per year [1]."
    assert searched == {"query": "annual fee in the MSA", "hidden": {"secret-doc"}}
    assert '<passage index="1" source="msa &quot;final&quot;.pdf, page 2">' in seen["system"]
    assert seen["messages"][0]["role"] == "user" and seen["messages"][-1] == {"role": "user", "content": "and the fee?"}