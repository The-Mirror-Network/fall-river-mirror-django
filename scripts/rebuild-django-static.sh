#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "Building static site from Django API..."
docker compose --profile django-ninja-prod run --rm django-ninja-static

echo "Restarting gateway to serve new static files..."
docker compose --profile django-ninja-prod up -d --force-recreate \
  tailscale-django django-ninja-gateway

echo "Done. Static site rebuilt."
