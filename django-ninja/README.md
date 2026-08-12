# Django Ninja + Astro (SSG)

Two Compose profiles — WordPress does not start.

```bash
# Dev — Postgres + Django API (:8005) + Astro dev (:4321)
docker compose --profile django-ninja-dev up -d

# Prod simulation — static build + site on Tailscale / :9005
docker compose --profile django-ninja-prod up --build
```

Stop everything: `docker compose --profile django-ninja-dev --profile django-ninja-prod down`

## Layout

```
django-ninja/
  backend/       Django + django-ninja API (build-time + admin)
  frontend/      Astro — fetches /api/articles during `astro build`
  Caddyfile.dev  /api, /admin, /static → Django; everything else → static dist/
```

## URLs

| Profile | Site | API | Admin |
|--------|------|-----|-------|
| **dev** | `http://localhost:4321` (Astro dev) | `http://localhost:8005/api/health` | `http://localhost:8005/admin/` |
| **prod sim** | `http://localhost:9005` or Tailscale | same via gateway `/api` | `/admin/` on site URL |

Create an admin login:

```bash
docker compose --profile django-ninja-dev exec django-ninja-api python manage.py createsuperuser
```

## How SSG works

Astro calls Django at **build time** (`astro build`), not on each page view. `django-ninja-static` copies `dist/` to a volume; Caddy serves those files.

Rebuild after new content:

```bash
./scripts/rebuild-django-static.sh
```

For Cloudflare Pages, run the same build in CI and upload `frontend/dist/`.

## Backend dev

`django-ninja/backend` is bind-mounted. Django `runserver` reloads on save.

- **Schema change:** `docker compose --profile django-ninja-dev exec django-ninja-api python manage.py migrate`
- **New pip dependency:** `docker compose --profile django-ninja-dev up -d --build django-ninja-api`
- **Data refresh:** import command + `./scripts/rebuild-django-static.sh`

Astro dev runs in Docker via [`frontend/dev.sh`](frontend/dev.sh) (`django-ninja-frontend-dev` service). Frontend source is bind-mounted for hot reload.

## Data migration (SQLite → Postgres)

Full plan: [`docs/MIGRATION_PLAN.md`](../docs/MIGRATION_PLAN.md).

Import (requires dev profile up with `./app/data` mounted at `/sqlite`):

```bash
docker compose --profile django-ninja-dev exec django-ninja-api \
  python manage.py migrate_sqlite_to_postgres --sqlite-path /sqlite/fr-mirror.db
```

Then `./scripts/rebuild-django-static.sh`.

Pull SQLite from the DO droplet (`fall-river-mirror` SSH host) if local `app/data/fr-mirror.db` is empty — see [`docs/MIGRATION_PLAN.md`](../docs/MIGRATION_PLAN.md).
