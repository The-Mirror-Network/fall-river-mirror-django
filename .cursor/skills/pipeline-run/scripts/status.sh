#!/usr/bin/env bash
# Pipeline timer status, active runs, DB locks, recent articles.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../../../" && pwd)"
DB="${PIPELINE_DB:-${REPO_ROOT}/django-ninja/backend/app/data/fr-mirror.db}"
API_BASE="${PIPELINE_API_BASE_URL:-http://127.0.0.1:8005/api}"
TZ="${PIPELINE_TZ:-America/New_York}"

hour_et="$(TZ="$TZ" date +%H)"
hour_et=$((10#$hour_et))

if [ "$hour_et" -ge 0 ] && [ "$hour_et" -le 5 ]; then
  expected_job="pipeline"
elif [ "$hour_et" -ge 6 ] && [ "$hour_et" -le 23 ]; then
  expected_job="regenerate"
else
  expected_job="none"
fi

now_et="$(TZ="$TZ" date '+%Y-%m-%d %I:%M %p %Z')"
now_utc="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"

timer_lines=""
if command -v systemctl >/dev/null 2>&1; then
  timer_lines="$(systemctl --user list-timers 'fr-mirror-*' --all --no-pager 2>&1 || true)"
fi

service_active=""
for unit in fr-mirror-pipeline.service fr-mirror-regenerate.service; do
  state="$(systemctl --user is-active "$unit" 2>/dev/null || echo inactive)"
  if [ "$state" = "active" ]; then
    service_active="${service_active}${unit} "
  fi
done
service_active="${service_active%" "}"

curl_pids="$(pgrep -af 'curl.*127\.0\.0\.1:.*/pipeline' 2>/dev/null || true)"

db_holders=""
if [ -f "$DB" ] && command -v fuser >/dev/null 2>&1; then
  db_holders="$(fuser -v "$DB" 2>&1 || true)"
fi

sqlite_lock_risk="no"
if echo "$db_holders" | grep -q 'sqlite3'; then
  sqlite_lock_risk="yes"
fi

recent_articles=""
if [ -f "$DB" ] && command -v sqlite3 >/dev/null 2>&1; then
  recent_articles="$(sqlite3 -separator '|' "$DB" \
    "SELECT id, substr(date,1,19), article_type, substr(replace(title, '|', '/'),1,60) FROM articles ORDER BY id DESC LIMIT 5;" 2>/dev/null || true)"
fi

last_journal=""
if command -v journalctl >/dev/null 2>&1; then
  last_journal="$(journalctl --user -u fr-mirror-pipeline.service -u fr-mirror-regenerate.service \
    --since '6 hours ago' --no-pager -o short-iso 2>&1 | grep -E 'Starting|Finished|database is locked|articles_regenerated|Pipeline run complete|No new articles were found|PROXY_AUTH_FAILED|407' | tail -8 || true)"
fi

pipeline_url=""
regenerate_url=""
if [ -f "${REPO_ROOT}/scripts/systemd/fr-mirror-pipeline.service" ]; then
  pipeline_url="$(grep -o 'http[^"]*' "${REPO_ROOT}/scripts/systemd/fr-mirror-pipeline.service" | head -1 || true)"
fi
if [ -f "${REPO_ROOT}/scripts/systemd/fr-mirror-regenerate.service" ]; then
  regenerate_url="$(grep -o 'http[^"]*' "${REPO_ROOT}/scripts/systemd/fr-mirror-regenerate.service" | head -1 || true)"
fi

cat <<EOF
=== FR Mirror pipeline status ===
now_et: ${now_et}
now_utc: ${now_utc}
expected_job_now: ${expected_job}
api_base: ${API_BASE}
db_path: ${DB}
sqlite_lock_risk: ${sqlite_lock_risk}

--- timers ---
${timer_lines:-systemctl unavailable}

--- active systemd services ---
${service_active:-none}

--- active curl requests ---
${curl_pids:-none}

--- db holders (fuser) ---
${db_holders:-none}

--- recent articles (id|date|type|title) ---
${recent_articles:-none}

--- recent journal (last 8 notable lines) ---
${last_journal:-none}

--- repo curl URLs ---
pipeline: ${pipeline_url:-unknown}
regenerate: ${regenerate_url:-unknown}
EOF
