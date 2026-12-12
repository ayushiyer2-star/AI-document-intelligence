# DocIntel — AI Document Intelligence Platform

A self-hosted document intelligence platform. Ingest documents, OCR them, chat with them, summarize them, extract structured data, detect risk and compliance problems, and automate workflows. Language-model work runs on **Claude** through the Anthropic API (default `claude-opus-5-5`), called only from the server with a key kept in `.env`; OCR, parsing, embeddings, search and PII detection run inside your own containers.

> **Data handling:** document text used for chat, summaries, extraction, risk review and evaluation is sent to Anthropic's API. Use an API key from a workspace your organization controls and review Anthropic's data-retention terms before processing regulated data. Files, embeddings and search indexes stay in your infrastructure.

| Capability | How it works |
|---|---|
| **Intelligent Document Ingestion** | Multi-file drag-and-drop, URL ingestion (SSRF-guarded), and a machine webhook (`/api/ingest/webhook`) for n8n, email or drive connectors. Detects file type from magic bytes, blocks executables, de-duplicates by SHA-256, scans with **ClamAV** (infected files are quarantined in MinIO), stores originals in **MinIO/S3**, and processes in the background with **Celery + Redis**. |
| **OCR & Document Understanding** | **PyMuPDF** reads the text layer and metadata page by page. Pages with no usable text are rendered at 300 DPI and passed through **OpenCV** (upscale, denoise, deskew, CLAHE) and then **PaddleOCR**, which reports a confidence score for each page. **Docling** handles layout, Markdown export and table structure for PDF, DOCX, PPTX, XLSX and HTML. |
| **AI Document Chat** | A **LangGraph** RAG graph: condense the question, run hybrid retrieval (**Qdrant** vectors from **Sentence Transformers** plus **Elasticsearch** BM25, fused with Reciprocal Rank Fusion), then generate an answer that cites `[n]` passages with page numbers. Answers stream over SSE. Conversations are saved, and a chat can cover one document, several, or all of them. |
| **Intelligent Summarization** | Executive summary, key points, entities, action items and sentiment. Long documents use map-reduce section summaries. |
| **Structured Data Extraction** | Schema chosen by document type (invoice, contract, resume, or a generic schema) and enforced with Claude **structured outputs** (`messages.parse` + Pydantic schemas), so results are schema-valid by construction. Users can also define their own fields, and Docling tables are exported as rows. |
| **Risk & Compliance Detection** | Three layers: deterministic rules (auto-renewal, uncapped liability, liquidated damages, cross-border transfer, PCI and more), an LLM review that must quote evidence, and **Presidio** PII detection (findings store only masked samples). Results roll up into a 0–100 risk score and a low/medium/high/critical level, and you can view the text with PII redacted. |
| **Workflow Automation** | A rule engine (conditions over any document field, with all/any matching) running as a **LangGraph** graph. Actions: tag, set review status, redact PII, custom extraction, or call an **n8n** webhook. n8n can call back with `X-Service-Key`. Three default rules are seeded on startup, and an importable n8n flow is in `infra/n8n/`. |
| **Security** | **Keycloak** OIDC with PKCE, plus **RBAC** with three roles: viewer (read and chat), analyst (adds upload, extract and run workflows) and admin (adds manage rules, delete, evaluation and audit). **Document-level sharing**: each document is *organization* or *private* (uploader + admins only), enforced on lists, search, chat passages, exports, analytics and Slack. Per-user **AI rate limits**, a Claude **model allow-list**, request size caps, security headers, ClamAV, Presidio and an audit log. With `APP_ENV=production` the API refuses to start on default secrets, disabled auth or a fail-open virus scan. |
| **Evaluation & Observability** | **Ragas** (faithfulness, answer relevancy, context precision and recall) and **DeepEval** (answer relevancy, faithfulness, contextual relevancy), with Claude as judge, run on your own **golden set** (CSV/JSON of real questions + reference answers) or an auto-generated Q&A set. **Extraction accuracy** is measured from human review (`GET /api/eval/extraction-accuracy`). Every Claude call (model, tokens, latency) and score is traced in **Langfuse**. |

### Analytics, UX and integrations (v1.1)

| Feature | Where | How it works |
|---|---|---|
| **Analytics dashboard** | `/analytics` | KPIs (volume, pages, average processing time, straight-through rate, high risk, overdue approvals), uploads vs. completions over time, risk by week, spend by vendor (entity-linked across documents, per currency), processing time by type and top risk categories. Served by `GET /api/analytics/overview?days=`. |
| **Knowledge graph** | `/graph` | Documents linked through shared organizations and people (names normalized, so “Acme Ltd” = “ACME Limited”). d3-force layout with search, pan/zoom and a “shared entities only” filter. `GET /api/analytics/graph`. |
| **Side-by-side viewer** | Chat citations, risk evidence, Content tab | Clicking a `[n]` citation or a source card opens the original PDF (pdf.js) at the cited page with the passage highlighted. Risk findings have **Show in document**. |
| **Approvals** | `/approvals`, document **Review** tab | Multi-step chains (e.g. analyst → admin) with due dates, comments per decision, an inbox of what is waiting for your role, and overdue reminders (Celery beat, every 30 min). Workflow action `request_approval` can open one automatically. Each document also has a discussion thread. |
| **Human-in-the-loop corrections** | Extracted data tab → **Correct fields** | Fixes are stored as `corrections` and the latest ones per document type are added to the extraction prompt, so the model learns your conventions. Corrected fields are badged. |
| **Custom document types** | `/document-types` | Define a type (name, description, keywords, fields) without code; the classifier and extractor use it on the next upload. |
| **Mobile scanning** | `/scan` | Live camera (HTTPS or localhost) or the phone's native camera. Pages are auto-cropped and de-skewed with OpenCV, merged into one PDF and run through OCR. `POST /api/documents/scan`. |
| **Slack & Teams** | `/integrations` | Approval requests, decisions, reminders and workflow `notify` actions are posted to Slack/Teams webhooks. A `/docintel <question>` Slack slash command answers with citations (request signatures verified). |
| **Connectors** | `/integrations` → Connectors | Pull documents from **Google Drive** (service account, Google Docs/Sheets/Slides exported to PDF), **Microsoft 365** (SharePoint sites or OneDrive through Microsoft Graph, app-only credentials), an **IMAP mailbox** (attachments of unread mail), an **S3-compatible bucket** (AWS, R2, MinIO) or a **watched folder** (`./inbox/<name>`), polled every 5 minutes. Secrets are Fernet-encrypted at rest; n8n flows remain available for other sources (`infra/n8n/`). |
| **ERP / CRM export** | `/integrations` → Export, document header | CSV/JSON export of every extracted field (`/api/integrations/exports/extracted.csv?doc_type=invoice`), per-document JSON, and an `export_webhook` workflow action that POSTs results to your system. |
| **Public REST API** | `/integrations` → API keys | Create scoped keys (`dik_…`, stored hashed, never more than your own roles) and call any endpoint with `X-API-Key`. |
| **Live datasets** | `docintel.html` → Data analysis → **Connect live data** | Keep a dataset in sync with its source: a **link** to a CSV, Excel or JSON file (Google Sheets, OneDrive, SharePoint, Dropbox and GitHub share links are converted to download links), a **REST API** that returns JSON (optional auth header; nested fields become columns such as `customer.name`), or a read-only **SQL query** on a connection an admin sets up in `LIVE_SQL_CONNECTIONS` (PostgreSQL, MySQL/MariaDB, SQL Server). The server fetches the data (`POST /api/live/link`, `/api/live/api`, `/api/live/sql`), so browser CORS rules don't apply and database credentials stay on the server. The page refreshes it on a schedule (every minute to every day) or on demand, and the dashboard, insights, pivot, search and chat pick up the new rows. Link and API fetches are SSRF-guarded on every redirect and size-capped; SQL accepts one `SELECT`/`WITH` statement and runs it in a read-only session with a timeout. Links and APIs need `documents:write`, SQL needs `data:query` (analyst, admin); refreshes are rate limited and audited. |

## Architecture

```
Next.js 15 + TS + Tailwind + shadcn/ui  ──►  FastAPI  ──►  PostgreSQL (metadata, results, audit)
        │ keycloak-js (PKCE)                    │  └──►  MinIO (originals, redacted copies, quarantine)
        ▼                                       ▼
     Keycloak ◄── JWT (RS256, JWKS) ──    Celery workers (Redis broker)
                                           scan (ClamAV) → parse (PyMuPDF/Docling) → OCR (OpenCV+PaddleOCR)
                                           → chunk → embed (Sentence Transformers) → Qdrant + Elasticsearch
                                           → LangGraph analysis ─► Claude (Anthropic API) ─► Langfuse traces
                                              classify → [summarize ‖ extract ‖ risk ‖ Presidio] → finalize
                                           → LangGraph workflow engine ─► n8n webhooks ─► callbacks
```

## Quick start (Docker)

Prerequisites: **Docker Desktop** (8 GB RAM or more allocated) and an **Anthropic API key** (console.anthropic.com).

```powershell
Copy-Item .env.example .env
notepad .env   # set ANTHROPIC_API_KEY=...
docker compose up -d --build
```

`GET http://localhost:8000/api/health` shows `checks.llm.ok: true` once the key works. Without a key the platform still ingests, OCRs, indexes and searches documents; AI features report that the key is missing.

| Service | URL | Credentials |
|---|---|---|
| Web app | http://localhost:3000 | — (auth off by default) |
| Standalone page | http://localhost:8765/docintel.html | — (this PC only) |
| API docs (Swagger) | http://localhost:8000/docs | |
| Keycloak | http://localhost:8080 | admin / admin |
| n8n | http://localhost:5678 | create an owner on first visit |
| Langfuse | http://localhost:3001 | admin@docintel.local / admin12345 |
| MinIO console | http://localhost:9011 | minioadmin / minioadmin |

The first build takes a while because torch, PaddleOCR and Docling are large (the backend image is ~4.7 GB). Python dependencies install from `backend/requirements.lock.txt`, a uv-resolved lock with CPU-only torch, so builds skip dependency resolution. MinIO no longer publishes community images, so `infra/minio/Dockerfile` builds it from the official source. On the first document, the embedding, PaddleOCR and Docling models download into cached volumes. The app starts with no data; a few made-up files for a smoke test are in `samples/`.

**Standalone page:** `docintel.html` is a lightweight single-user client. While the stack runs, it is served at http://localhost:8765/docintel.html by the `page` service, and double-clicking the file opens that address (browsers block API calls from pages opened as files). `start-docintel.cmd` starts the stack if it isn't running, checks that Claude is ready and opens the page. It keeps documents in the browser and sends AI requests to this server's gateway (`/api/ai/chat`, `/api/ai/embed`), which holds the Anthropic key and applies auth, the model allow-list, rate limits and audit logging. Its sample documents are opt-in (Dashboard → *Load sample documents*). Its **Analytics** page lets you choose which documents to analyze: one, for that document's own analysis, or several to compare them. It can re-run or delete the chosen documents, *Reset analytics* puts back all documents, the last 30 days and the default charts, and *Download PDF report* saves the current analysis as a PDF built in the browser. With no analyzed documents, the page starts again from an empty state. Its **Data analysis** page reads Excel and CSV files in the browser (rows and columns, insights, a dashboard you can rearrange, a pivot table and an AI write-up) and can connect **live datasets** from a link, a REST API or a SQL query through this server; automatic refreshes run while the page is open. Use the Next.js app for multi-user work.

### Hardware sizing

Because the language model runs at Anthropic, the stack needs no GPU. The containers use about 2.5–4 GB of RAM at rest, plus about 1.5 GB per document being OCRed; 16 GB of RAM is comfortable.

**OCR memory:** PaddleOCR uses the CPU-friendly `PP-OCRv5_mobile` models with the detection input capped at 1600 px (about 1.5 GB RAM, ~10 s per page on CPU). The `server` models are more accurate but need 10+ GB RAM per page on CPU; switch to them with `OCR_DET_MODEL` / `OCR_REC_MODEL` only on a GPU machine.

On a smaller machine you can also stop the optional services until you need them (`docker compose stop n8n langfuse keycloak`); the core pipeline does not depend on them while `AUTH_ENABLED=false`.

### Turn on authentication (Keycloak + RBAC)

Set `AUTH_ENABLED=true` in `.env`, then run `docker compose up -d --build api worker frontend`. The development `docintel` realm is imported automatically with these demo users (development only; the production overlay imports a realm with **no** users and a password policy):

| User | Password | Roles |
|---|---|---|
| admin | admin123 | admin, analyst, viewer |
| analyst | analyst123 | analyst, viewer |
| viewer | viewer123 | viewer |

### Connect n8n

In n8n, choose **Import from file** and pick `infra/n8n/docintel-document-events.json`, then activate the workflow. The seeded rule *Escalate high-risk documents* posts to `http://n8n:5678/webhook/docintel-events`. The n8n flow branches on risk level and calls back `/api/workflows/callbacks/n8n` with the service key.

### Use the public API

Create a key in **Integrations → API keys**, then:

```powershell
curl.exe -H "X-API-Key: dik_your_key" http://localhost:8000/api/documents?limit=5
```

```powershell
curl.exe -H "X-API-Key: dik_your_key" -F "files=@samples/sample-contract.pdf" http://localhost:8000/api/documents/upload
```

### Scan from a phone

Open `http://<your-PC-IP>:3000/scan` on a phone on the same network and use **Take or choose photos** (browsers allow the live camera view only over HTTPS or on localhost). Set `NEXT_PUBLIC_API_URL` to `http://<your-PC-IP>:8000` and rebuild the frontend so the phone can reach the API.

## Local development (without Docker for the app)

Run only the infrastructure in Docker:

```powershell
docker compose up -d postgres redis qdrant elasticsearch minio clamav
```

Backend (Python 3.11 is recommended; PaddlePaddle wheels can lag behind on newer Python versions):

```powershell
cd backend
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m spacy download en_core_web_sm
Copy-Item ..\.env.example .env
uvicorn app.main:app --reload --port 8000   # applies database migrations on startup
```

In a second terminal (Windows needs the `solo` pool):

```powershell
celery -A app.workers.celery_app worker -Q documents,analysis,workflows,evaluation --pool=solo -l INFO
```

Frontend:

```powershell
cd frontend
npm install
Copy-Item .env.local.example .env.local
npm run dev
```

## Configuration

All settings are environment variables (see `.env.example` and `backend/app/config.py`). The main ones:

- `ANTHROPIC_API_KEY`: the server's Claude key (never sent to browsers).
- `CLAUDE_MODEL` (default `claude-opus-5-5`) and `CLAUDE_MODELS_ALLOWED`: the default model and the allow-list users may pick from (e.g. `claude-sonnet-5-5` or `claude-haiku-5-5` for lower cost and latency).
- `CLAUDE_EFFORT_CHAT` / `CLAUDE_EFFORT_ANALYSIS` / `CLAUDE_EFFORT_FAST` (`low`/`medium`/`high`): reasoning depth per task; `CLAUDE_MAX_TOKENS`, `CLAUDE_TIMEOUT_S`, `CLAUDE_FALLBACKS`.
- `AI_REQUESTS_PER_MINUTE` (per user) and `AI_MAX_INPUT_CHARS` (per gateway request): cost and abuse limits.
- `LIVE_SQL_CONNECTIONS`: SQL databases that live datasets may query, as JSON, e.g. `{"sales":"postgresql+psycopg://reader:pass@db:5432/sales"}` (`mysql+pymysql://`, `mssql+pymssql://` also work; from Docker, a database on the host is `host.docker.internal`). Give each one a login that can only read. Users see the names, never the URLs. Restart the API after changing it (`docker compose up -d api`).
- `LIVE_ALLOW_PRIVATE_URLS` (default `false`): live links and APIs on private networks are refused unless this is on. `LIVE_MAX_MB`, `LIVE_MAX_ROWS`, `LIVE_TIMEOUT_S` and `LIVE_REQUESTS_PER_MINUTE` cap each fetch and each user.
- `EMBEDDING_MODEL`: any Sentence Transformers model. Delete the Qdrant collection after changing it, because vector sizes differ.
- `CLAMAV_FAIL_CLOSED=true`: rejects files when ClamAV is unreachable. Use this in production.
- `OCR_LANG`, `OCR_MIN_TEXT_CHARS`: PaddleOCR language, and the threshold below which a PDF page counts as scanned.
- `MIGRATE_ON_STARTUP` (default `true`): the API applies database migrations when it starts. Docker Compose sets it to `false` because its one-shot `migrate` service does that first.

## Database migrations

The PostgreSQL schema is managed with [Alembic](https://alembic.sqlalchemy.org/); the migrations live in `backend/migrations/versions`. With Docker Compose, the `migrate` service runs `python -m app.migrate` before the API and workers start, so `docker compose up` (or the production command) is all an upgrade needs. Outside Docker the API does the same on startup.

Databases created before migrations existed are adopted automatically: the first run applies the old in-place column upgrades, records the baseline revision `0001` and continues from there. Nothing is dropped or recreated.

To change the schema, edit `backend/app/models.py`, then from `backend/` with `DATABASE_URL` pointing at an up-to-date database:

```powershell
alembic revision --autogenerate -m "add invoices.due_date"   # writes migrations/versions/<rev>_add_invoices_due_date.py
# review the generated file, then
alembic upgrade head
```

`pytest` fails while the models and migrations disagree, so CI catches a forgotten migration. More commands (status, rollback, SQL preview) are in [backend/migrations/README.md](backend/migrations/README.md).

## Project layout

```
backend/app
  api/            FastAPI routers: documents, chat (SSE), search, workflows, evaluation, audit, live datasets
  intelligence/   LangGraph analysis + chat graphs, prompts, schemas, deterministic risk rules
  services/       ingestion, parsing (Docling/PyMuPDF), ocr (OpenCV/PaddleOCR), embeddings,
                  vectorstore (Qdrant), keyword_search (Elasticsearch), hybrid (RRF), llm (Claude / Anthropic SDK), connectors (Drive, M365, S3, IMAP, folder), storage (MinIO),
                  live_data (live links, REST APIs and read-only SQL for the Data analysis page)
  security/       Keycloak JWT auth, RBAC, document access control, rate limits, ClamAV, Presidio
  workflows/      condition evaluator + LangGraph workflow engine (n8n actions)
  evaluation/     Ragas + DeepEval runner, Langfuse scores
  workers/        Celery app, pipeline tasks, beat job that re-queues stuck documents
backend/migrations  Alembic migrations (schema history; run by the `migrate` service)
frontend/src      Next.js App Router pages, shadcn/ui components, Keycloak auth, typed API client
infra/            Keycloak realm, n8n workflow, Postgres init
.github/workflows CI: ruff + pytest, ESLint + Vitest + Next build + Playwright, Docker images to GHCR
```

## Tests and CI

```powershell
cd backend; pip install -r requirements-dev.txt; ruff check app tests; pytest -q   # Claude, connectors and HTTP are faked: no key needed
```

```powershell
cd frontend; npm run lint; npm run typecheck; npm test      # Vitest + Testing Library unit and page tests (jsdom, API mocked)
npm run build; npx playwright install chromium; npm run test:e2e   # Playwright smoke tests on the production build
```

Frontend tests need Node 22. The Playwright tests start the built app themselves and answer every API call with mocks (`frontend/e2e/mock-api.ts`), so no backend is needed. Page tests live next to the code in `__tests__` folders; shared fetch mocks are in `frontend/src/test/`.

CI (`.github/workflows/ci.yml`) runs both on every push and pull request. On pushes to `main` it also builds the backend and frontend images and pushes them to GHCR.

## Production deployment

```powershell
Copy-Item .env.production.example .env.production   # fill in every value
docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.production up -d --build
```

The production overlay (`docker-compose.prod.yml`) makes every secret mandatory, sets `APP_ENV=production` (the API refuses to start with default secrets, auth off or fail-open scanning), turns on Keycloak sign-in in production mode with a user-less realm, password policy and brute-force protection, password-protects Redis, and publishes only **Caddy** on ports 80/443 with automatic TLS for `APP_DOMAIN`, `API_DOMAIN` and `AUTH_DOMAIN`. Databases, queues and admin consoles stay on the internal network.

Still your responsibility before go-live:

- **Validate on your own documents.** The test suites prove the code paths, not accuracy on your data. Upload a representative set, review/correct the extracted fields (the Evaluation page then reports field-level accuracy per document type) and run a golden-set RAG evaluation with real questions.
- **Security review.** Run a penetration test and dependency scan, create real Keycloak users/groups, rotate secrets, back up Postgres/MinIO, and restrict outbound egress (admin-created `webhook` actions accept any URL, and live datasets fetch public links and APIs that users enter).
- **Data processing terms** with Anthropic for any personal or regulated data.
- **Back up Postgres before upgrading.** Schema changes ship as Alembic migrations and run automatically on `up`; review new files in `backend/migrations/versions` before deploying them.
