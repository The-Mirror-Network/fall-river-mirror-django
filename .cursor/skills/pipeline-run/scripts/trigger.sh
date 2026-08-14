#!/usr/bin/env bash
# Trigger pipeline or regenerate manually (default: auto by Eastern hour).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../../../" && pwd)"
LOG_DIR="${REPO_ROOT}/logs"
TZ="${PIPELINE_TZ:-America/New_York}"
JOB="auto"
BACKGROUND=1

usage() {
  cat <<EOF
Usage: $(basename "$0") [--job pipeline|regenerate|auto] [--foreground]

  auto       Pick job from current Eastern hour (default)
  pipeline   POST /api/pipeline/run (midnight–5am ET window)
  regenerate POST /api/pipeline/regenerate/1 (6am–11pm ET window)
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --job) JOB="${2:?}"; shift 2 ;;
    --foreground) BACKGROUND=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

hour_et="$(TZ="$TZ" date +%H)"
hour_et=$((10#$hour_et))

pick_auto() {
  if [ "$hour_et" -ge 0 ] && [ "$hour_et" -le 5 ]; then
    echo pipeline
  elif [ "$hour_et" -ge 6 ] && [ "$hour_et" -le 23 ]; then
    echo regenerate
  else
    echo regenerate
  fi
}

if [ "$JOB" = "auto" ]; then
  JOB="$(pick_auto)"
fi

case "$JOB" in
  pipeline)
    SERVICE_FILE="${REPO_ROOT}/scripts/systemd/fr-mirror-pipeline.service"
    ;;
  regenerate)
    SERVICE_FILE="${REPO_ROOT}/scripts/systemd/fr-mirror-regenerate.service"
    ;;
  *)
    echo "Invalid --job: $JOB (use pipeline, regenerate, or auto)" >&2
    exit 1
    ;;
esac

URL="$(grep -o 'http[^"]*' "$SERVICE_FILE" | head -1)"
if [ -z "$URL" ]; then
  echo "Could not read URL from $SERVICE_FILE" >&2
  exit 1
fi

mkdir -p "$LOG_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${LOG_DIR}/pipeline-run-manual-${JOB}-${STAMP}.json"
META="${LOG_DIR}/pipeline-run-manual-${JOB}-${STAMP}.log"

if pgrep -f 'curl.*127\.0\.0\.1:\(3004\|8005\).*/pipeline' >/dev/null 2>&1; then
  echo "ERROR: A pipeline curl request is already running." >&2
  pgrep -af 'curl.*127\.0\.0\.1:.*/pipeline' >&2 || true
  exit 2
fi

if systemctl --user is-active fr-mirror-pipeline.service >/dev/null 2>&1 \
  || systemctl --user is-active fr-mirror-regenerate.service >/dev/null 2>&1; then
  echo "ERROR: A systemd pipeline service unit is already active." >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
bash "${SCRIPT_DIR}/check-db-lock.sh"

run_curl() {
  {
    echo "started_utc=$(date -u -Is)"
    echo "job=${JOB}"
    echo "url=${URL}"
    curl -sS -X POST "$URL" -H "accept: application/json" -d "" -o "$OUT" -w "http_code=%{http_code}\n"
    echo "finished_utc=$(date -u -Is)"
    echo "output=${OUT}"
  } >"$META" 2>&1
}

echo "job=${JOB}"
echo "url=${URL}"
echo "log=${META}"
echo "json=${OUT}"

if [ "$BACKGROUND" -eq 1 ]; then
  nohup bash -c "$(declare -f run_curl); run_curl" >/dev/null 2>&1 &
  echo "pid=$!"
  echo "status=started_background"
else
  run_curl
  cat "$META"
  echo "status=finished_foreground"
fi
