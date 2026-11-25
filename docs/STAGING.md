# Staging and Production Deployment Guide

This document describes how to deploy the Fall River Mirror Django application in staging (home tailnet) and production (DigitalOcean VPS) environments.

## Overview

- **Staging**: Runs on home tailnet via Tailscale with MagicDNS, served over HTTPS by `tailscale serve`
- **Production**: Runs on DigitalOcean VPS at `fallrivermirror.com` with Caddy auto-HTTPS (Let's Encrypt)
- Both environments use identical stack: Django API + PostgreSQL + Astro static site + Typesense + Caddy gateway

## Prerequisites

- Docker and Docker Compose installed
- For staging: Tailscale account and auth key
- For production: DigitalOcean VPS with Docker, domain DNS pointed to VPS IP

## Staging Deployment (Home Tailnet)

### 1. Initial Setup

Clone the repository and prepare the environment file:

```bash
git clone https://github.com/yourusername/fall-river-mirror-django.git
cd fall-river-mirror-django
cp .env.staging.example .env
```

### 2. Configure Environment Variables

Edit `.env` and set the following (at minimum):

```bash
# Django
DJANGO_SECRET_KEY=<generate-random-50-char-string>
DJANGO_PUBLIC_URL=https://django-mirror.your-tailnet.ts.net
DJANGO_ALLOWED_HOSTS=django-mirror.your-tailnet.ts.net,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://django-mirror.your-tailnet.ts.net

# Database
DJANGO_DB_PASSWORD=<secure-random-password>

# Tailscale
TAILSCALE_MAGICDNS_HOSTNAME=django-mirror
TAILNET_DNS_SUFFIX=your-tailnet.ts.net
TS_AUTHKEY=<your-tailscale-auth-key>

# Typesense
TYPESENSE_API_KEY=<generate-random-64-char-string>

# AI API Keys (if using AI features)
GEMINI_API_KEY=<your-key>
XAI_API_KEY=<your-key>
OPENAI_API_KEY=<your-key>
ANTHROPIC_API_KEY=<your-key>

# Caddy
CADDYFILE_PATH=./django-ninja/Caddyfile.staging
```

**Note**: Staging Serve uses `tailscale/serve/serve-staging.json` (must match `TAILSCALE_MAGICDNS_HOSTNAME`). Dev prod-sim uses `serve-dev.json` and `django-mirror-dev` — a separate Tailscale node.

### 3. Start the Stack

```bash
docker compose --profile django-ninja-prod up -d --build
```

This will:
- Build the Django API and frontend images
- Start PostgreSQL, Django API, Typesense
- Build the Astro static site
- Start Tailscale sidecar and Caddy gateway
- Run migrations and collect static files automatically

### 4. Verify Deployment

```bash
./scripts/verify-stack.sh
```

This checks:
- Container health
- Database migrations applied
- API endpoints responding
- Admin panel accessible
- Static files served
- Typesense health

### 5. Access the Site

Visit `https://django-mirror.your-tailnet.ts.net` (or your configured MagicDNS name) from any device on your tailnet.

### 6. Create Admin User (First Time Only)

```bash
docker exec -it $(docker ps -q -f name=django-ninja-api) python manage.py createsuperuser
```

## Production Deployment (DigitalOcean VPS)

### 1. VPS Setup

SSH into your VPS:

```bash
ssh root@fallrivermirror.com
```

Install Docker and Docker Compose:

```bash
# Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sh get-docker.sh

# Install Docker Compose plugin
apt-get update
apt-get install -y docker-compose-plugin

# Verify
docker compose version
```

### 2. Clone and Configure

```bash
cd /opt
git clone https://github.com/yourusername/fall-river-mirror-django.git
cd fall-river-mirror-django
cp .env.prod.example .env
```

### 3. Configure Environment Variables

Edit `.env` with production values:

```bash
# Django
DJANGO_SECRET_KEY=<generate-random-50-char-string>
DJANGO_DEBUG=0
DJANGO_PUBLIC_URL=https://fallrivermirror.com
DJANGO_ALLOWED_HOSTS=fallrivermirror.com,www.fallrivermirror.com,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://fallrivermirror.com,https://www.fallrivermirror.com

# Database
DJANGO_DB_PASSWORD=<secure-random-password>

# Typesense
TYPESENSE_API_KEY=<generate-random-64-char-string>

# AI API Keys
GEMINI_API_KEY=<your-key>
XAI_API_KEY=<your-key>
OPENAI_API_KEY=<your-key>
ANTHROPIC_API_KEY=<your-key>

# Caddy
CADDYFILE_PATH=./django-ninja/Caddyfile.prod

# Other services (YouTube, Webshare, etc.)
# Fill in as needed
```

### 4. DNS Configuration

Ensure your domain DNS is pointing to the VPS IP:

```
A    fallrivermirror.com      -> <VPS-IP>
A    www.fallrivermirror.com  -> <VPS-IP>
```

Wait for DNS propagation (can take up to 24 hours, usually much faster).

### 5. Start the Production Stack

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile django-ninja-prod up -d --build
```

The production override (`docker-compose.prod.yml`):
- Removes Tailscale network mode
- Binds Caddy directly to ports 80/443
- Uses `Caddyfile.prod` for automatic Let's Encrypt HTTPS

### 6. Verify Deployment

```bash
./scripts/verify-stack.sh
```

### 7. Create Admin User (First Time Only)

```bash
docker exec -it $(docker ps -q -f name=django-ninja-api) python manage.py createsuperuser
```

### 8. Access the Site

Visit `https://fallrivermirror.com`

Caddy will automatically obtain and renew Let's Encrypt certificates.

## Manual Configuration Steps

The following must be set manually by the owner in their environment:

### Staging
1. Tailscale auth key (`TS_AUTHKEY`) - Generate from Tailscale admin console
2. AI API keys (if using AI features)
3. Django secret key - Generate with `python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'`
4. Database password

### Production
1. All staging items above (except Tailscale)
2. Domain DNS must point to VPS IP
3. Firewall rules: ensure ports 80 and 443 are open
4. YouTube API credentials (if using YouTube features)
5. Webshare proxy credentials (if using proxy features)

## Maintenance

### Updating the Application

```bash
cd /path/to/fall-river-mirror-django
git pull
docker compose --profile django-ninja-prod up -d --build
```

### Viewing Logs

```bash
# All services
docker compose logs -f

# Specific service
docker compose logs -f django-ninja-api
docker compose logs -f django-ninja-gateway
docker compose logs -f typesense
```

### Database Backup

```bash
# Backup
docker exec $(docker ps -q -f name=django-ninja-db) pg_dump -U django django_mirror > backup_$(date +%Y%m%d_%H%M%S).sql

# Restore
docker exec -i $(docker ps -q -f name=django-ninja-db) psql -U django django_mirror < backup.sql
```

### Stopping the Stack

```bash
# Staging or production
docker compose --profile django-ninja-prod down

# With production override
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile django-ninja-prod down
```

## Troubleshooting

### Containers not starting
```bash
docker compose logs django-ninja-api
docker compose ps -a
```

### Migrations not applied
```bash
docker exec -it $(docker ps -q -f name=django-ninja-api) python manage.py migrate
```

### Static files not loading
```bash
# Check STATIC_ROOT collection
docker exec -it $(docker ps -q -f name=django-ninja-api) python manage.py collectstatic --noinput

# Check Caddy config
docker exec -it $(docker ps -q -f name=django-ninja-gateway) cat /etc/caddy/Caddyfile
```

### Caddy certificate issues (Production)
```bash
# Check Caddy logs
docker compose logs django-ninja-gateway

# Verify DNS is pointing to the server
dig fallrivermirror.com

# Verify ports 80/443 are accessible
curl -I http://fallrivermirror.com
curl -I https://fallrivermirror.com
```

### Typesense not accessible
```bash
# Check Typesense health
docker exec $(docker ps -q -f name=typesense) wget -q -O- http://localhost:8108/health

# Verify API key in .env matches
docker compose config | grep TYPESENSE_API_KEY
```

## Architecture Differences

| Component | Staging | Production |
|-----------|---------|------------|
| TLS Termination | Tailscale serve | Caddy (Let's Encrypt) |
| Network | Tailscale MagicDNS | Public internet |
| Domain | `*.your-tailnet.ts.net` | `fallrivermirror.com` |
| Caddy | Plain HTTP (:80) behind Tailscale | HTTPS (:80, :443) direct |
| Gateway network | `service:tailscale-django` | Bridge (ports mapped) |

Everything else (Django, PostgreSQL, Typesense, static build) is identical between environments.
