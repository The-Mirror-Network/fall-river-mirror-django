#!/usr/bin/env bash
# Exit 0 when no stray sqlite3 holds the pipeline DB; exit 3 if blocked.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../../../" && pwd)"
DB="${PIPELINE_DB:-${REPO_ROOT}/django-ninja/backend/app/data/fr-mirror.db}"

if [ ! -f "$DB" ]; then
  echo "ERROR: Database not found: $DB" >&2
  exit 1
fi

if ! command -v fuser >/dev/null 2>&1; then
  echo "WARN: fuser unavailable; skipping sqlite lock check" >&2
  exit 0
fi

holders="$(fuser -v "$DB" 2>&1 || true)"
if echo "$holders" | grep -q 'sqlite3'; then
  echo "ERROR: Database lock risk — sqlite3 CLI holds ${DB}" >&2
  echo "Close DevDB/SQLTools or run: fuser -v ${DB}" >&2
  echo "$holders" >&2
  exit 3
fi

exit 0
