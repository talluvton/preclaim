#!/usr/bin/env sh
# Build and start PreClaim with Docker Compose (macOS and Linux).
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/backend/.env"

fail() {
  printf '%s\n' "$@" >&2
  exit 1
}

command -v docker >/dev/null 2>&1 \
  || fail "Docker is not installed. Install Docker Desktop (macOS) or Docker Engine (Linux)."
docker compose version >/dev/null 2>&1 \
  || fail "Docker Compose v2 is not available ('docker compose'). Update Docker."
docker info >/dev/null 2>&1 \
  || fail "The Docker engine is not running. Start Docker Desktop (or the docker service) and try again."

[ -f "$ENV_FILE" ] || fail \
  "Missing backend/.env. Create it from the example and set your Anthropic API key:" \
  "  cp backend/.env.example backend/.env" \
  "  then edit backend/.env: ANTHROPIC_API_KEY=..."
grep -Eq '^[[:space:]]*ANTHROPIC_API_KEY=[^[:space:]]' "$ENV_FILE" \
  || fail "ANTHROPIC_API_KEY is empty in backend/.env. Set it and try again."

echo "Building and starting PreClaim (the first build takes a few minutes)..."
docker compose -f "$ROOT/compose.yaml" up --build -d --wait \
  || fail "PreClaim did not start. See the logs with:" \
          "  docker compose -f \"$ROOT/compose.yaml\" logs"

echo "PreClaim is running: http://localhost:3000 (backend: http://localhost:8000)"
