# Configuration Guide

Environment variables are loaded from a **`.env`** file in the project root. The tracked **`.env.sample`** is the reference template—copy it and fill in real values.

For **`fr-mirror-ai`** and **`caddy`**, Compose loads **`.env`** then **`.env.prod`** (when present), so production-only overrides can live in `.env.prod` without editing `.env`.

> **Note:** `.env.sample` has historically repeated some keys (e.g. `WEBSHARE_PROXY_*`, `DEFAULT_YOUTUBE_CHANNEL_URL`, `XAI_API_KEY`). In your real `.env`, define **each variable only once**.

---

## Docker Compose (ports and database)

Used by `docker-compose.yml` for API and Caddy port mapping.

```bash
DJANGO_API_PORT=8005
```

Newspaper and pipeline HTTP is Django Ninja at `http://localhost:8005/api/`. The compose file defines the Docker network as **`fr-mirror-bridge`**; a `network=...` line in older samples is not used by this compose file.

`fr-mirror-ai` is the worker image used for tools such as `yt-dlp`. It does not serve HTTP. Logs from pipeline code that runs in that image go to **`/tmp/fr-mirror-app.log`** (override with `APP_LOG_PATH`).

Per-video extract/article debug payloads and merged metrics use
`PIPELINE_LOG_BACKEND` (`off` \| `files` \| `postgres`; default `files`). Invalid
values fall back to `files` with a WARNING. Retention uses
`PIPELINE_LOG_PAYLOAD_RETENTION_DAYS` (default 30) with
`prune_pipeline_debug_logs` (`--archive` / `--delete`; default dry-run).
Compressed payload size cap is `PIPELINE_LOG_PAYLOAD_MAX_BYTES` (default
8388608). Staff-only read API: `/api/pipeline-debug-logs`. See README
“Per-video pipeline logs & metrics”.

---

## Git identity (AI container startup)

The `fr-mirror-ai` service runs `git config` using:

```bash
GIT_USER_EMAIL=you@example.com
GIT_USER_NAME=your_github_username
```

---

## AI application keys

```bash
XAI_API_KEY=your_xai_api_key_here
XAI_MODEL=grok-4
OPENAI_API_KEY=your_openai_api_key_here
YOUTUBE_API_KEY=your_youtube_api_key_here
ANTHROPIC_API_KEY=your_anthropic_api_key_here
# Optional; default in code is claude-3-5-sonnet-20241022
ANTHROPIC_MODEL=claude-3-5-sonnet-20241022
```

**xAI text** (journalists, editors, fact-check with `provider=xai`): requires `XAI_API_KEY` and `XAI_MODEL` (no default model id in code).

**Anthropic text** (fact-check with `provider=anthropic`): requires `ANTHROPIC_API_KEY`; `ANTHROPIC_MODEL` is optional.

**Fact-check endpoint** — `POST /editor/article/by-youtube/{youtube_id}/fact-check?provider=xai|anthropic` (Swagger shows a provider dropdown). Every response includes `provider` and `model` (the backend and model id from env).

**OpenAI** is used for Whisper transcription fallback and for image generation (`OPENAI_API_KEY`); there is no separate `DALLE_API_KEY` in this codebase.

---

## FastAPI database

Passed explicitly into the AI container by Compose:

```bash
DATABASE_URL=sqlite:///fr-mirror.db
```

Tests may override via `pytest.ini`.

---

## Typesense and public search host

```bash
TYPESENSE_API_KEY=your_typesense_api_key_here
# Hostname for Caddy HTTPS in front of Typesense (no scheme, no port). Used when the `caddy` service runs.
TYPESENSE_SEARCH_HOST=your.public.hostname.example
```

Inside Docker, apps reach Typesense at `http://typesense:8108`.

---

## YouTube: channel, transcripts, cookies, OAuth

```bash
DEFAULT_YOUTUBE_CHANNEL_URL=https://www.youtube.com/@YourChannel/videos
YOUTUBE_COOKIES_PATH=/code/youtube_cookies.txt
```

**OAuth paths** (caption/OAuth flows — see `app/data/youtube_oauth.py`):

```bash
YOUTUBE_OAUTH_CREDENTIALS_PATH=/code/client_secret.json
YOUTUBE_OAUTH_TOKEN_PATH=youtube_token.json
```

---

## Webshare proxy

Present in `.env.sample` for egress through Webshare when Google/YouTube blocks datacenter IPs.

```bash
WEBSHARE_PROXY_USERNAME=your_proxy_username
WEBSHARE_PROXY_PASSWORD=your_proxy_password
WEBSHARE_PROXY_HOST=your_proxy_host
# Optional if not using default port:
# WEBSHARE_PROXY_PORT=80
```

**Transcript fetching** (`youtube-transcript-api` in `transcript_manager` / `video_queue_manager`): uses **`WEBSHARE_PROXY_USERNAME`** and **`WEBSHARE_PROXY_PASSWORD`** when both are set.

**Whisper fallback (`yt-dlp`)** in `WhisperProcessor`: uses **`YOUTUBE_COOKIES_PATH`** when the file exists. Proxy: **`WEBSHARE_RESIDENTIAL_PROXY_URL`** with **`WEBSHARE_RESIDENTIAL_PROXY_USERNAME`** / **`WEBSHARE_RESIDENTIAL_PROXY_PASSWORD`** (assembled with URL-encoded credentials when auth is not already in the URL). Same URL is used for the whole download. Transcript **`WEBSHARE_PROXY_*`** vars are unrelated to yt-dlp.

---

## Optional FastAPI toggles (not in `.env.sample`)

```bash
DOCS_SECRET=
QUEUE_BUILD_RATE_LIMIT=5
QUEUE_BUILD_WINDOW_SECONDS=60
```

---

## Comics HITL + MCP (document here; do not put secrets in `.env.sample`)

```bash
# Absolute preview URLs and OAuth fallback origin (no trailing slash)
DJANGO_PUBLIC_URL=https://django-mirror-dev.ferret-boa.ts.net

# Optional shared service key (transitional full-power comics auth)
COMICS_SERVICE_KEY=

# Preview link TTL hours (default 72)
COMIC_PREVIEW_TOKEN_TTL_HOURS=72

# Image model for panel draws (default gpt-image-2.6-flare)
COMIC_IMAGE_MODEL=gpt-image-2.6-flare

# MCP DNS-rebinding allowlist (comma-separated; never *). Defaults cover
# django-mirror-dev / django-mirror MagicDNS + localhost.
MCP_ALLOWED_HOSTS=django-mirror-dev.ferret-boa.ts.net,django-mirror.ferret-boa.ts.net,localhost,127.0.0.1

# Optional browser Origins for MCP (usually empty for bots)
MCP_ALLOWED_ORIGINS=
```

Mint per-client tokens in Django admin (`ApiClientToken`); plaintext is shown once. Dev MCP: `https://django-mirror-dev.ferret-boa.ts.net/mcp` with `Authorization: Bearer <token>`.

---

## yt-dlp version / rebuild

If YouTube audio downloads fail or behave oddly, rebuild the AI image so `requirements.txt` pins a current `yt-dlp`:

```bash
docker compose --profile dev build --no-cache fr-mirror-ai
docker compose --profile dev up -d fr-mirror-ai
docker compose --profile dev exec fr-mirror-ai python -m yt_dlp --version
```

(`fr-mirror-ai` is the worker image, not the HTTP API. The HTTP API is the `django-ninja-api` service.)

---

## Minimal first-time `.env` checklist

1. Copy `.env.sample` → `.env` and remove duplicate keys.
2. Set `YOUTUBE_API_KEY`, `DEFAULT_YOUTUBE_CHANNEL_URL`, and any keys you need for Grok (`XAI_API_KEY`) and Whisper fallback (`OPENAI_API_KEY`).
3. For Docker AI + Typesense: set `DATABASE_URL`, `TYPESENSE_API_KEY`, and (prod) `TYPESENSE_SEARCH_HOST`.

---

## How `DEFAULT_YOUTUBE_CHANNEL_URL` works

Bulk transcript fetch uses that default channel:

```bash
curl -X POST "http://localhost:8005/api/transcript/fetch/25"
```

---

## Troubleshooting: "Could not find channel ID"

1. **Logs** — Check `YouTube channels API response: status=..., items_count=..., error=...`.
2. **Channel ID URL** — Use `https://www.youtube.com/channel/UC...` instead of a `@handle` if lookup fails.
3. **Environment** — Ensure `YOUTUBE_API_KEY` is set where the app runs (including `.env.prod` on servers).

---

## Getting API keys

### YouTube Data API v3

1. [Google Cloud Console](https://console.cloud.google.com/apis/credentials) → enable **YouTube Data API v3** → create an API key.

### xAI / Grok

1. [xAI Console](https://console.x.ai/) → create an API key.

### OpenAI (Whisper + images)

1. [OpenAI Platform](https://platform.openai.com/api-keys) → create an API key.
