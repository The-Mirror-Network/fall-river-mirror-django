# Dev vs production mode

How the FastAPI Compose profiles are set up.

## Goal

- **Development**: `fr-mirror-ai` plus Typesense and Caddy. Use local URLs in `.env`.
- **Production**: the same services, with production overrides from `.env.prod`.

## Two modes

| Aspect | Development | Production |
|--------|-------------|------------|
| **What runs** | mirror-ai + Typesense + Caddy | mirror-ai + Typesense + Caddy |
| **How to start** | `docker compose --profile dev up` (or `... down`) | `docker compose --profile prod up` (or `... down`) |
| **Env file** | `.env` | `.env.prod` loaded after `.env` |

The newspaper stack is separate: `--profile django-ninja-dev` or `--profile django-ninja-prod`.

## Env / config

- **`.env`** — used by both AI profiles. Contains API keys, database settings, and ports.
- **`.env.prod`** — loaded by prod-profile services in [docker-compose.yml](../docker-compose.yml) (for example `fr-mirror-ai` and `caddy`) *after* `.env` so it overrides. Put only values that differ in production here.

Both modes use the same [docker-compose.yml](../docker-compose.yml); pass `--profile dev` or `--profile prod` so Compose starts the right services.

## Docker Compose

- **Development**: [docker-compose.yml](../docker-compose.yml) with `--profile dev` starts `fr-mirror-ai`, Typesense, and Caddy.
- **Production**: the same file with `--profile prod` starts those services and layers `.env.prod` on top of `.env`.

## Usage summary

- **Dev:** `docker compose --profile dev up` or `docker compose --profile dev down` (from the directory containing `docker-compose.yml` and `.env`).
- **Prod:** `docker compose --profile prod up` or `docker compose --profile prod down` (same directory; keep `.env.prod` with production values).
