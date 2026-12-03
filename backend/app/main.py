import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import ai, analytics, approvals, audit, chat, doctypes, documents, evaluation, integrations, live, search, workflows
from app.config import settings
from app.db import SessionLocal, get_db, init_db
from app.security.auth import get_current_user, require
from app.security.rbac import User

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("docintel")


@asynccontextmanager
async def lifespan(_: FastAPI):
    problems = settings.production_problems()
    if problems:
        raise RuntimeError("Refusing to start in production:\n- " + "\n- ".join(problems))
    init_db()
    from app.services import llm
    from app.workflows.engine import seed_default_rules

    with SessionLocal() as db:
        seed_default_rules(db)
    if not llm.configured():
        log.warning("ANTHROPIC_API_KEY is not set: AI chat and document analysis will fail until it is configured")
    log.info("DocIntel API ready (env=%s, LLM=Claude %s, auth=%s)", settings.app_env, settings.claude_model, settings.auth_enabled)
    yield


app = FastAPI(
    title="DocIntel — AI Document Intelligence",
    version="1.1.0",
    lifespan=lifespan,
    description="Public REST API. Authenticate with an API key (`X-API-Key: dik_…` or `Authorization: Bearer dik_…`) created by an "
    "admin under Integrations → API keys, or with a Keycloak access token.",
)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if settings.app_env == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


for r in (documents.router, chat.router, search.router, workflows.router, evaluation.router, audit.router,
          approvals.router, integrations.router, analytics.router, doctypes.router, ai.router, live.router):
    app.include_router(r)


@app.get("/api/health")
def health(db=Depends(get_db)):
    import redis

    from app.services import keyword_search, llm, vectorstore

    probes = {
        "postgres": lambda: db.execute(text("SELECT 1")),
        "qdrant": lambda: vectorstore.client().get_collections(),
        "elasticsearch": lambda: keyword_search.client().info(),
        "redis": lambda: redis.from_url(settings.redis_url).ping(),
    }
    checks: dict = {}
    for name, probe in probes.items():
        try:
            probe()
            checks[name] = True
        except Exception:  # noqa: BLE001
            checks[name] = False
    checks["llm"] = llm.health()
    healthy = all(v for k, v in checks.items() if k != "llm") and checks["llm"].get("ok")
    return {"status": "ok" if healthy else "degraded", "checks": checks, "env": settings.app_env, "auth": settings.auth_enabled}


@app.get("/api/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "username": user.username, "email": user.email, "roles": user.roles, "permissions": sorted(user.permissions)}


@app.post("/api/ingest/webhook", tags=["documents"])
async def ingest_webhook(files: list[UploadFile] = File(...), db=Depends(get_db), user: User = Depends(require("documents:write"))):
    """Machine-to-machine ingestion (n8n, email/drive connectors) using the X-Service-Key header."""
    out = []
    for f in files:
        out.append(documents.ingest_bytes(db, user, f.filename or "document", await f.read(), "webhook"))
    return out
