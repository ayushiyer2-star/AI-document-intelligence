DocIntel is a private, AI-powered document intelligence platform. It reads your documents (digital or scanned), understands them, answers questions about them with citations, pulls out structured data, flags risks and personal data, and triggers automations. All the AI runs on your own computer through Ollama, so document text never leaves it.

What it does (the 7 capabilities)
Document ingestion. You can upload files, give it a URL, or have other systems send files in through n8n. Each file's type is checked from its contents, programs are blocked, duplicates are skipped, and ClamAV scans for viruses. Originals are stored in MinIO, and processing runs in the background with Celery and Redis.
OCR and understanding. PyMuPDF reads PDF text and Docling recovers headings, tables and reading order. Scanned pages are cleaned up with OpenCV and read with PaddleOCR, with a confidence score per page.
AI chat. You ask questions and get answers with page citations. It finds relevant passages by meaning (Qdrant) and by exact keywords (Elasticsearch), merges both, and has the local Qwen3 8B model answer from them. A LangGraph pipeline runs these steps.
Summaries. Each document gets an executive summary, key points, people, companies, dates and amounts, and action items.
Data extraction. Fields come out according to the document type, such as invoice totals or contract parties, plus any custom fields you define, as clean structured data.
Risk and compliance. Three checks run together: fixed rules (e.g. auto-renewal or uncapped liability), an AI review that must quote evidence, and Presidio for personal data. They produce a 0–100 risk score and a level from low to critical.
Workflow automation. Rules run after each analysis to tag documents, flag them for review, redact personal data, or call n8n.
How it's built
Frontend: Next.js, React, TypeScript, Tailwind and shadcn/ui, with a glassmorphism look in light and dark themes. Pages: dashboard, documents, chat, search, risk center, workflows, evaluation, audit log and system health.
Backend: Python with FastAPI and PostgreSQL, plus LangGraph pipelines for analysis, chat and workflows.
Security: Keycloak login with three roles (admin, analyst, viewer), ClamAV virus scanning, Presidio for personal data, and an audit log.
Quality and monitoring: Ragas and DeepEval score answer quality, and Langfuse records every AI call.
Running it: 13 Docker containers started with Docker Compose. GitHub Actions runs the tests and builds images on every push
