# Django Ninja + Astro (SSG)

Uses the **`django-ninja-dev`** Compose profile only. WordPress does not start.

## Layout

```
django-ninja/
  backend/       Django + django-ninja API (build-time + admin)
  frontend/      Astro — fetches /api/articles during `astro build`
  Caddyfile.dev  /api, /admin, /static → Django; everything else → static dist/
```

## How SSG works

Astro frontmatter in `frontend/src/pages/index.astro` calls Django at **build time**:

```astro
---
const res = await fetch(`${process.env.SITE_DATA_API_URL}/api/articles`);
const articles = await res.json();
---
```

`django-ninja-static` runs `astro build`, copies `dist/` to a volume. Caddy serves those files on the edge path. Visitors do not hit the API for article HTML.

Rebuild after new content:

```bash
./scripts/rebuild-django-static.sh
```

Or manually:

```bash
docker compose --profile django-ninja-dev run --rm django-ninja-static
docker compose --profile django-ninja-dev up -d django-ninja-gateway
```

For Cloudflare Pages, run the same build in CI and upload `frontend/dist/`.

## Run

```bash
docker compose --profile django-ninja-dev up --build
```

- Site: `https://django-mirror.ferret-boa.ts.net` (Tailscale) or `http://localhost:9005`
- API: `http://localhost:8005/api/health` (or `/api/health` on the Tailscale site URL)
- Admin: `https://django-mirror.ferret-boa.ts.net/admin/` (create superuser first; see below)

Create an admin login:

```bash
docker compose --profile django-ninja-dev exec django-ninja-api python manage.py createsuperuser
```

## Backend dev

`django-ninja/backend` is bind-mounted into the API container. Django `runserver` reloads on save — edit Python, refresh the browser, no rebuild and no `docker compose` restart.

- **Schema change:** `docker compose --profile django-ninja-dev exec django-ninja-api python manage.py migrate`
- **New pip dependency:** `docker compose --profile django-ninja-dev up -d --build django-ninja-api`
- **Data refresh:** import command + `./scripts/rebuild-django-static.sh` (frontend only)

## Local Astro dev (UI only)

**HTTP (direct — no Caddy):**

```bash
cd django-ninja/frontend
npm install
SITE_DATA_API_URL=http://localhost:8005 npm run dev -- --host
```

Open `http://<server-tailscale-ip>:4321`. Saves hot-reload; browser refresh re-fetches `/api/articles`.

**HTTPS (via Tailscale + Caddy — same URL as prod):**

1. Start Astro on the host (keep running):

```bash
cd django-ninja/frontend
SITE_DATA_API_URL=http://localhost:8005 \
DJANGO_PUBLIC_URL=https://django-mirror.ferret-boa.ts.net \
ASTRO_BEHIND_HTTPS_PROXY=1 \
npm run dev -- --host
```

2. Enable live proxy in `.env`:

```bash
DJANGO_LIVE_FRONTEND=1
DJANGO_CADDYFILE=Caddyfile.dev.live
```

3. Restart gateway:

```bash
docker compose --profile django-ninja-dev up -d --force-recreate django-ninja-gateway
```

Open `https://django-mirror.ferret-boa.ts.net` — Caddy proxies `/` to Astro dev; `/api`, `/admin` still hit Django.

Unset `DJANGO_CADDYFILE` (or set `Caddyfile.dev`) and `DJANGO_LIVE_FRONTEND=0`, then recreate gateway to switch back to the static build.

## Data migration (SQLite → Postgres)

Slice 1 imports `transcripts` and `articles` from the pipeline SQLite DB into Postgres. Full plan: [`docs/MIGRATION_PLAN.md`](../docs/MIGRATION_PLAN.md).

Backup first:

```bash
cp app/data/fr-mirror.db "app/data/backups/fr-mirror-$(date +%Y%m%d).db"
```

Dev `app/data/fr-mirror.db` is often empty. Pull from the **DigitalOcean** droplet (not SiteGround WordPress). Add to `~/.ssh/config`:

```
Host fall-river-mirror
    Hostname YOUR_DO_DROPLET_IP
    User ron
    IdentityFile ~/.ssh/id_rsa
```

Add mirror-network’s pubkey to the droplet’s `~/.ssh/authorized_keys`, then:

```bash
rsync -av fall-river-mirror:/home/ron/fall-river-mirror/app/data/fr-mirror.db app/data/fr-mirror.db
```

(`fall-river-mirror-do` in SSH config is SiteGround / WordPress — not where the SQLite DB lives.)

Import (requires `django-ninja-api` running with `./app/data` mounted at `/sqlite`):

```bash
docker compose --profile django-ninja-dev exec django-ninja-api \
  python manage.py migrate_sqlite_to_postgres --sqlite-path /sqlite/fr-mirror.db
```

Then rebuild static (see above).
