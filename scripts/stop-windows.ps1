# Stop PreClaim's containers (Windows). Other containers and images are untouched.
# Run: powershell -ExecutionPolicy Bypass -File scripts\stop-windows.ps1

$Compose = Join-Path (Split-Path -Parent $PSScriptRoot) "compose.yaml"

docker compose -f $Compose down
if ($LASTEXITCODE -ne 0) {
    Write-Host "Could not stop PreClaim. Is the Docker engine running?" -ForegroundColor Red
    exit 1
}
Write-Host "PreClaim stopped."
