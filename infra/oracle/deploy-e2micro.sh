#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ ! -f .env.oracle ]]; then
  echo "ERROR: .env.oracle not found in $SCRIPT_DIR. Copy .env.oracle.example and populate secrets." >&2
  exit 1
fi

set -a
source .env.oracle
set +a

if [[ -z "${API_DOMAIN:-}" || "$API_DOMAIN" == "api.example.com" ]]; then
  echo "ERROR: Set API_DOMAIN to your actual DNS hostname or <public-ip>.sslip.io in .env.oracle." >&2
  exit 1
fi

if [[ "${DATABASE_URL:-}" == *"localhost"* || "${DATABASE_URL:-}" == *"127.0.0.1"* ]]; then
  echo "ERROR: DATABASE_URL must point to managed Supabase PostgreSQL, not localhost." >&2
  exit 1
fi

if ! docker image inspect twiggy-backend:amd64 >/dev/null 2>&1; then
  echo "ERROR: twiggy-backend:amd64 image not loaded. Build linux/amd64 locally and load via docker load." >&2
  exit 1
fi

docker compose -f docker-compose.e2micro.yml --env-file .env.oracle up -d --remove-orphans

echo "Waiting for backend readiness..."
for i in $(seq 1 20); do
  if docker compose -f docker-compose.e2micro.yml exec -T backend \
    python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3).read().decode())"; then
    echo "Deployment healthy."
    exit 0
  fi
  sleep 3
done

echo "ERROR: Backend readiness check timed out." >&2
docker compose -f docker-compose.e2micro.yml logs --tail=50 backend
exit 1
