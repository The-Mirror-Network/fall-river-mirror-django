---
name: pipeline-run
description: >-
  Read-only FR Mirror pipeline status: systemd timers, in-progress runs, DB
  locks, recent articles, last journal outcomes. Use when the user says
  /pipeline-run or asks whether a scheduled run is happening, the timer
  calendar, which article was written, or why a run failed. Do not trigger API
  requests unless the user explicitly says /pipeline-run trigger or asks to
  start/fire/run the job.
---

# Pipeline run status (report-only)

## Triggers

| User says | Agent does |
|-----------|------------|
| **`/pipeline-run`** | Status report **only**. No trigger. No confirmation prompts. |
| **`/pipeline-run trigger`** or "run it" / "fire the request" | Status first, then `trigger.sh` if clear |
| Status questions (same as `/pipeline-run`) | Report only |

## Schedule (America/New_York)

| Window | Timer | Service | API |
|--------|-------|---------|-----|
| Midnight–5 AM hourly | `fr-mirror-pipeline.timer` | `fr-mirror-pipeline.service` | `POST /api/pipeline/run` (new YouTube uploads only) |
| 6 AM–11 PM hourly | `fr-mirror-regenerate.timer` | `fr-mirror-regenerate.service` | `POST /api/pipeline/regenerate/1` |

## `/pipeline-run` workflow

1. Run **one** read-only command:

```bash
bash .cursor/skills/pipeline-run/scripts/status.sh
```

2. Fill the response template below. **Stop.** Do not run `trigger.sh`, curl, or sqlite writes.

3. If something is already running, say so — do not start another job.

4. Optional one-liner at the end: "Say `/pipeline-run trigger` to start the expected job manually."

## Report fields

From `status.sh` output, cover:

1. **Calendar** — next/last timer, expected job for current Eastern hour
2. **In progress?** — active systemd unit or pipeline `curl` PID
3. **DB lock risk** — `sqlite_lock_risk` / stray `sqlite3` in fuser output
4. **Last outcome** — journal lines (`articles_regenerated`, `Pipeline run complete`, `No new articles were found`, `PROXY_AUTH_FAILED`, `database is locked`)
5. **Latest articles** — id, date, `article_type`, title

## Trigger (explicit only)

Only when user says **`/pipeline-run trigger`** or clearly asks to start the job:

```bash
bash .cursor/skills/pipeline-run/scripts/trigger.sh --job auto
```

| Exit code | Meaning |
|-----------|---------|
| 2 | Already running |
| 3 | DB lock — stray `sqlite3` (DevDB/SQLTools) |

Use background trigger; never block chat on curl.

## Response template

```markdown
## Pipeline status
- **Now (ET):** …
- **Expected job now:** pipeline | regenerate
- **Next timer:** …
- **Running:** yes/no (…)
- **DB lock risk:** yes/no

## Last run
- …

## Latest articles
| id | date | type | title |
| … | … | … | … |
```

No **Action** section unless the user asked to trigger.

## Commands reference

```bash
bash .cursor/skills/pipeline-run/scripts/status.sh          # /pipeline-run
bash .cursor/skills/pipeline-run/scripts/trigger.sh --job auto  # explicit trigger only
```

## Notes

- Installed units: `~/.config/systemd/user/fr-mirror-*.service`
- DevDB/SQLTools `sqlite3` → `database is locked`
- API base: `http://127.0.0.1:8005/api`
- `/pipeline/run` only fetches **new** YouTube uploads (already-transcribed IDs are skipped). A proxy HTTP 407 aborts the walk (`PROXY_AUTH_FAILED`).
