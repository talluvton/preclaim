# Build and start PreClaim with Docker Compose (Windows).
# Run: powershell -ExecutionPolicy Bypass -File scripts\start-windows.ps1

$Root = Split-Path -Parent $PSScriptRoot
$Compose = Join-Path $Root "compose.yaml"
$EnvFile = Join-Path $Root "backend\.env"

function Stop-WithError([string[]]$Lines) {
    $Lines | ForEach-Object { Write-Host $_ -ForegroundColor Red }
    exit 1
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Stop-WithError "Docker is not installed. Install Docker Desktop for Windows."
}
docker compose version *> $null
if ($LASTEXITCODE -ne 0) { Stop-WithError "Docker Compose v2 is not available ('docker compose'). Update Docker Desktop." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Stop-WithError "The Docker engine is not running. Start Docker Desktop and try again." }

if (-not (Test-Path $EnvFile)) {
    Stop-WithError @(
        "Missing backend\.env. Create it from the example and set your Anthropic API key:",
        "  copy backend\.env.example backend\.env",
        "  then edit backend\.env: ANTHROPIC_API_KEY=..."
    )
}
if (-not (Select-String -Path $EnvFile -Pattern '^\s*ANTHROPIC_API_KEY=\S' -Quiet)) {
    Stop-WithError "ANTHROPIC_API_KEY is empty in backend\.env. Set it and try again."
}

Write-Host "Building and starting PreClaim (the first build takes a few minutes)..."
docker compose -f $Compose up --build -d --wait
if ($LASTEXITCODE -ne 0) {
    Stop-WithError @("PreClaim did not start. See the logs with:", "  docker compose -f `"$Compose`" logs")
}

Write-Host "PreClaim is running: http://localhost:3000 (backend: http://localhost:8000)" -ForegroundColor Green
