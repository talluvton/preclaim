#!/usr/bin/env sh
# Stop PreClaim's containers (macOS and Linux). Other containers and images are untouched.
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

docker compose -f "$ROOT/compose.yaml" down || {
  echo "Could not stop PreClaim. Is the Docker engine running?" >&2
  exit 1
}
echo "PreClaim stopped."
