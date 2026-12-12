#!/usr/bin/env bash
# DocIntel launcher for macOS and Linux (the Windows one is start-docintel.cmd / start-docintel.ps1).
#
# Brings the DocIntel server (and its Claude gateway) online and opens the standalone page:
#   1. Checks that .env has an Anthropic API key (the value is never printed).
#   2. Starts the Docker stack (docker compose up -d) if the API is not answering, and waits for it.
#   3. Makes sure docintel.html is served on http://localhost:8765 - by the stack's "page" container, or by a local
#      Python server as a fallback - and opens it.
# With the Python fallback, keep this terminal open while you use the page (Ctrl+C stops serving it).
# The Docker stack keeps running either way (docker compose stop to stop it).
#
# Usage: ./start-docintel.sh [--port 8765] [--api http://localhost:8000] [--no-docker] [--no-browser]

set -euo pipefail

PORT=8765
API="http://localhost:8000"
USE_DOCKER=1
OPEN_BROWSER=1
while [ $# -gt 0 ]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --api) API="$2"; shift 2 ;;
    --no-docker) USE_DOCKER=0; shift ;;
    --no-browser) OPEN_BROWSER=0; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_URL="http://localhost:$PORT/docintel.html"
PROBE_URL="http://127.0.0.1:$PORT/docintel.html"   # the page server is IPv4-only

step() { printf '  \033[36m> %s\033[0m\n' "$1"; }
ok()   { printf '  \033[32mOK %s\033[0m\n' "$1"; }
warn() { printf '  \033[33m!  %s\033[0m\n' "$1"; }

command -v curl >/dev/null || { echo "curl is needed by this script." >&2; exit 1; }

# True only when the DocIntel API itself answers (another program on port 8000 doesn't count)
api_up() { curl -fsS --max-time "${1:-10}" "$API/api/health" 2>/dev/null | grep -q '"checks"'; }
http_up() { curl -fsS -o /dev/null --max-time "${2:-3}" "$1" 2>/dev/null; }
docker_ready() { command -v docker >/dev/null && docker info >/dev/null 2>&1; }

echo
echo "  DocIntel - AI Document Intelligence"
echo

# 1) Anthropic key present? (only checks that a value exists; never prints it)
if [ -f "$ROOT/.env" ]; then
  if grep -Eq '^[[:space:]]*ANTHROPIC_API_KEY[[:space:]]*=[[:space:]]*[^[:space:]]+' "$ROOT/.env"; then
    ok "ANTHROPIC_API_KEY is set in .env"
  else
    warn "ANTHROPIC_API_KEY is empty in .env - Claude answers are off until you add it."
    warn "Add the key from console.anthropic.com to .env, then run:  docker compose up -d api worker"
  fi
else
  warn "No .env file next to docker-compose.yml. Run:  cp .env.example .env  and fill it in."
fi

# 2) The API server (Claude gateway) - start the Docker stack if it is not answering
if api_up 10; then
  ok "DocIntel API is online at $API"
elif [ "$USE_DOCKER" = 1 ]; then
  if ! command -v docker >/dev/null; then
    warn "Docker was not found. Install Docker Desktop (macOS) or Docker Engine (Linux), then run:  docker compose up -d"
  elif ! docker info >/dev/null 2>&1; then
    warn "Docker is not running (or your user can't reach it). Start it, then run this again."
  else
    step "Starting the DocIntel stack (docker compose up -d) - the first start can take several minutes"
    (cd "$ROOT" && docker compose up -d)
    step "Waiting for the API at $API"
    for _ in $(seq 1 120); do api_up 3 && break; sleep 2; done
    if api_up 10; then ok "DocIntel API is online at $API"
    else warn "The API did not answer yet. Check it with:  docker compose logs api"; fi
  fi
fi
if api_up 10; then
  health="$(curl -fsS --max-time 15 "$API/api/health" 2>/dev/null || true)"
  if printf '%s' "$health" | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["checks"]["llm"]["ok"] else 1)' 2>/dev/null; then
    ok "Claude is ready"
  else
    warn "Claude is not available yet: see checks.llm in $API/api/health"
  fi
else
  warn "DocIntel will still open and answer with quotes from your documents."
fi

# 3) Serve the page from localhost: the stack's "page" container first (it keeps serving after this script exits)
if ! http_up "$PROBE_URL" 2 && [ "$USE_DOCKER" = 1 ] && docker_ready; then
  step "Starting the page server (docker compose up -d page)"
  (cd "$ROOT" && docker compose up -d page) || true
  for _ in $(seq 1 20); do http_up "$PROBE_URL" 1 && break; sleep 0.5; done
fi

SERVER_PID=""
cleanup() { if [ -n "$SERVER_PID" ]; then kill "$SERVER_PID" 2>/dev/null || true; fi; }
trap cleanup EXIT INT TERM

if http_up "$PROBE_URL" 2; then
  ok "DocIntel is already being served at $APP_URL"
else
  PY="$(command -v python3 || command -v python || true)"
  [ -n "$PY" ] || { echo "Python 3 is needed to serve the page. It was not found on PATH." >&2; exit 1; }
  # serve-docintel.py serves only docintel.html: this folder also holds .env files with secrets
  step "Serving docintel.html on http://localhost:$PORT"
  LOG="${TMPDIR:-/tmp}/docintel-http.log"
  "$PY" "$ROOT/serve-docintel.py" "$PORT" 2>"$LOG" &
  SERVER_PID=$!
  for _ in $(seq 1 30); do http_up "$PROBE_URL" 1 && break; sleep 0.3; done
  if ! http_up "$PROBE_URL" 2; then
    echo "The local web server did not start (see $LOG). If port $PORT is busy, run: ./start-docintel.sh --port 8770" >&2
    echo "(and add that origin to CORS_ORIGINS in .env)" >&2
    exit 1
  fi
  ok "DocIntel is online at $APP_URL"
fi

# The query string makes the browser fetch the current page instead of a cached copy
if [ "$OPEN_BROWSER" = 1 ]; then
  url="$APP_URL?v=$(date +%Y%m%d%H%M%S)"
  if command -v open >/dev/null; then open "$url"
  elif command -v xdg-open >/dev/null; then xdg-open "$url" >/dev/null 2>&1 || true
  else echo "  Open $url in your browser."; fi
fi

echo
if [ -n "$SERVER_PID" ]; then
  echo "  DocIntel is running. Keep this terminal open while you use the standalone page; Ctrl+C stops it."
  echo "  The full platform UI is at http://localhost:3000 (Docker keeps running after you stop this)."
  wait "$SERVER_PID"
else
  echo "  DocIntel is running at $APP_URL and Docker serves the page, so you can close this terminal."
  echo "  The full platform UI is at http://localhost:3000."
fi
