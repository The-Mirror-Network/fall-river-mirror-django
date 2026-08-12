#!/usr/bin/env bash
set -euo pipefail

API_URL="${SITE_DATA_API_URL:-http://django-ninja-api:8000}"
HEALTH_URL="${API_URL%/}/api/health"
HOST="${ASTRO_DEV_HOST:-0.0.0.0}"
PORT="${ASTRO_DEV_PORT:-4321}"

echo "Waiting for Django API at ${HEALTH_URL}..."
node -e "
const u = process.argv[1];
(async () => {
  for (let i = 0; i < 30; i++) {
    try {
      const r = await fetch(u);
      if (r.ok) {
        console.log('API ready');
        process.exit(0);
      }
    } catch (_) {}
    await new Promise((r) => setTimeout(r, 2000));
  }
  console.error('API not ready');
  process.exit(1);
})().catch((e) => { console.error(e); process.exit(1); });
" "${HEALTH_URL}"

echo "Starting Astro dev server on ${HOST}:${PORT}..."
exec npm run dev -- --host "${HOST}" --port "${PORT}"
