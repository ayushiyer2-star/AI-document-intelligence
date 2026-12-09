<#
  DocIntel launcher - brings the DocIntel server (and its Claude gateway) online and opens the app.

  How AI works now:
    * docintel.html never talks to an AI provider directly. It calls the DocIntel API server
      (http://localhost:8000/api/ai/*), which holds the Anthropic API key (ANTHROPIC_API_KEY in .env),
      checks sign-in/permissions, rate-limits, audit-logs and then calls Claude.
    * Browsers send "Origin: null" from pages opened as files, which the API's CORS policy rejects,
      so docintel.html is served from http://localhost:8765 (an allowed origin).

  What it does (no system settings are changed):
    1. Checks that .env has an Anthropic API key (the value is never printed).
    2. Starts the Docker stack (docker compose up -d) if the API is not answering, and waits for it.
    3. Makes sure docintel.html is served on http://localhost:8765 - by the stack's "page" container, or by a local
       Python server as a fallback - and opens it.
  When Docker serves the page this window can be closed. With the Python fallback, closing it stops serving the page.
  The Docker stack keeps running either way (docker compose stop to stop it).
#>
param(
  [int]$Port = 8765,
  [string]$Api = "http://localhost:8000",   # same address the page uses; another program may hold 127.0.0.1:8000
  [switch]$NoDocker,
  [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Host.UI.RawUI.WindowTitle = "DocIntel - close this window to stop"
$root = $PSScriptRoot
$appUrl = "http://localhost:$Port/docintel.html"     # what the browser opens (an allowed CORS origin of the API)
$probeUrl = "http://127.0.0.1:$Port/docintel.html"  # readiness checks: "localhost" tries IPv6 first and the server is IPv4-only

# True only when the DocIntel API itself answers (a different program listening on port 8000 doesn't count)
function Test-Api([int]$timeout = 10) {
  try { return ((Invoke-WebRequest "$Api/api/health" -UseBasicParsing -TimeoutSec $timeout).Content -match '"checks"') } catch { return $false }
}
function Test-Http([string]$url, [int]$timeout = 3) {
  try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec $timeout | Out-Null; return $true } catch { return $false }
}
function Write-Step([string]$text) { Write-Host "  > $text" -ForegroundColor Cyan }
function Write-Ok([string]$text) { Write-Host "  OK $text" -ForegroundColor Green }
function Write-Warn([string]$text) { Write-Host "  !  $text" -ForegroundColor Yellow }
function Get-Docker {
  $found = (Get-Command docker -ErrorAction SilentlyContinue).Source
  if ($found) { return $found }
  foreach ($c in @((Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin\docker.exe"), (Join-Path $env:ProgramFiles "Docker\Docker\resources\bin\docker.exe"))) {
    if (Test-Path $c) { return $c }
  }
  return $null
}

Write-Host ""
Write-Host "  DocIntel - AI Document Intelligence" -ForegroundColor White
Write-Host ""

# 1) Anthropic key present? (only checks that a value exists; never prints it)
$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
  $hasKey = Select-String -Path $envFile -Pattern '^\s*ANTHROPIC_API_KEY\s*=\s*\S+' -Quiet
  if ($hasKey) { Write-Ok "ANTHROPIC_API_KEY is set in .env" }
  else {
    Write-Warn "ANTHROPIC_API_KEY is empty in .env - Claude answers are off until you add it."
    Write-Warn "Add the key from console.anthropic.com to .env, then run:  docker compose up -d api worker"
  }
} else {
  Write-Warn "No .env file next to docker-compose.yml. Copy .env.example to .env and fill it in."
}

# 2) The API server (Claude gateway) - start the Docker stack if it is not answering
$server = $null
try {
if (Test-Api 10) {
  Write-Ok "DocIntel API is online at $Api"
} elseif (-not $NoDocker) {
  $docker = Get-Docker
  if (-not $docker) {
    Write-Warn "Docker was not found. Install/start Docker Desktop, then run:  docker compose up -d"
  } else {
    & $docker info *> $null
    if ($LASTEXITCODE -ne 0) {
      Write-Warn "Docker Desktop is not running. Start it, wait for 'Engine running', then run this again."
    } else {
      Write-Step "Starting the DocIntel stack (docker compose up -d) - the first start can take several minutes"
      Push-Location $root
      try { & $docker compose up -d } finally { Pop-Location }
      Write-Step "Waiting for the API at $Api"
      for ($i = 0; $i -lt 120 -and -not (Test-Api 3); $i++) { Start-Sleep -Seconds 2 }
      if (Test-Api 10) { Write-Ok "DocIntel API is online at $Api" }
      else { Write-Warn "The API did not answer yet. Check it with:  docker compose logs api" }
    }
  }
}
if (Test-Api 10) {
  try {
    $ai = (Invoke-RestMethod "$Api/api/health" -TimeoutSec 15).checks.llm
    if ($ai.ok) { Write-Ok "Claude is ready ($($ai.display_name))" }
    elseif ($ai.error) { Write-Warn "Claude is not available: $($ai.error)" }
  } catch { }
} else {
  Write-Warn "DocIntel will still open and answer with quotes from your documents."
}

# 3) Serve the page from localhost: the stack's "page" container first (it keeps serving after this window closes)
if (-not (Test-Http $probeUrl 2) -and -not $NoDocker) {
  $docker = Get-Docker
  if ($docker) {
    & $docker info *> $null
    if ($LASTEXITCODE -eq 0) {
      Write-Step "Starting the page server (docker compose up -d page)"
      Push-Location $root
      try { & $docker compose up -d page } catch { } finally { Pop-Location }
      for ($i = 0; $i -lt 20 -and -not (Test-Http $probeUrl 1); $i++) { Start-Sleep -Milliseconds 500 }
    }
  }
}
if (Test-Http $probeUrl 2) {
  Write-Ok "DocIntel is already being served at $appUrl"
} else {
  $portBusy = (Test-NetConnection 127.0.0.1 -Port $Port -WarningAction SilentlyContinue).TcpTestSucceeded
  if ($portBusy) { throw "Port $Port is used by another program. Run:  .\start-docintel.ps1 -Port 8770  (and add that origin to CORS_ORIGINS in .env)" }
  $python = (Get-Command python -ErrorAction SilentlyContinue).Source
  if (-not $python) { $python = (Get-Command py -ErrorAction SilentlyContinue).Source }
  if (-not $python) { throw "Python is needed to serve the page (python.org). It was not found on PATH." }
  # serve-docintel.py serves only docintel.html: this folder also holds .env files with secrets
  Write-Step "Serving docintel.html on http://localhost:$Port"
  $server = Start-Process $python -ArgumentList @("`"$(Join-Path $root 'serve-docintel.py')`"", "$Port") -NoNewWindow -PassThru -RedirectStandardError (Join-Path $env:TEMP "docintel-http.log")
  for ($i = 0; $i -lt 30 -and -not (Test-Http $probeUrl 1); $i++) { Start-Sleep -Milliseconds 300 }
  if (-not (Test-Http $probeUrl 2)) { throw "The local web server did not start (see $env:TEMP\docintel-http.log)." }
  Write-Ok "DocIntel is online at $appUrl"
}

# The query string makes the browser fetch the current page instead of a cached copy
if (-not $NoBrowser) { Start-Process ("$appUrl" + "?v=" + (Get-Date -Format "yyyyMMddHHmmss")) }
Write-Host ""
if ($server) {
  Write-Host "  DocIntel is running. Keep this window open while you use the standalone page; close it to stop." -ForegroundColor White
} else {
  Write-Host "  DocIntel is running at $appUrl and Docker serves the page, so you can close this window." -ForegroundColor White
  Write-Host "  While the stack runs, double-clicking docintel.html opens the same page." -ForegroundColor White
}
Write-Host "  The full platform UI is at http://localhost:3000 (Docker keeps running after you close this window)." -ForegroundColor White
Write-Host ""

  if ($server) { $server.WaitForExit() } else { Start-Sleep -Seconds 6 }
} finally {
  if ($server -and -not $server.HasExited) { Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue }
}
