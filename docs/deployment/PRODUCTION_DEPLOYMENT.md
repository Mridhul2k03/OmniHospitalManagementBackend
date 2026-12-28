# OMNI HMOS — Production Deployment & Operations Guide

---

## 1. Container & Runtime Topology (`Dockerfile` & `docker-compose.yml`)

| Service | Image / Entrypoint | Purpose | Health / Readiness Probe |
| :--- | :--- | :--- | :--- |
| `web` | `Dockerfile` (`python:3.12-slim` + `libpq5`, non-root user `omnihospitality`), `gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3` | Serves HTTP REST APIs (WSGI) | `GET /api/v1/health/` (liveness), `GET /api/v1/ready/` (DB + Redis + Channels) |
| `db` | `postgres:16-alpine` | Primary transactional store with row-level `FOR UPDATE` locking | `pg_isready` |
| `redis` | `redis:7-alpine --appendonly yes` | Django cache, Channels PubSub (`channels_redis`), Celery broker/backend | `redis-cli ping` |
| `celery-worker` | `celery -A config worker -l info --concurrency=4` | Outbox retries, KPI refresh, async tenant tasks (`tenant_task_context`) | `celery inspect ping` |
| `celery-beat` | `celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler` | Periodic Celery Beat schedules | Process supervision |

---

## 2. Mandatory Production Environment Variables

Configure `.env` (based on `.env.example`) before booting `config.settings.production`:

- `DJANGO_SETTINGS_MODULE=config.settings.production`
- `DJANGO_SECRET_KEY`: 50+ character cryptographic secret (never `django-insecure-*` or dev defaults)
- `DJANGO_DEBUG=False`
- `DJANGO_ALLOWED_HOSTS`: Comma-separated production hostnames (never `*`)
- `CORS_ALLOWED_ORIGINS`: Comma-separated HTTPS frontend origins (also feeds `CSRF_TRUSTED_ORIGINS`)
- `DB_ENGINE=django.db.backends.postgresql`
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_CONN_MAX_AGE=600`
- `REDIS_URL=redis://<redis-host>:6379/0` (raises `ImproperlyConfigured` if missing or non-Redis in `production.py`)
- `CELERY_BROKER_URL=redis://<redis-host>:6379/1`, `CELERY_RESULT_BACKEND=redis://<redis-host>:6379/2`
- `CELERY_TASK_ALWAYS_EAGER=False`
- `WS_ALLOW_QUERY_TOKEN=False` (enforced default in `production.py`)
- `AUTH_COOKIE_SAMESITE=Strict` (or `Lax` if cross-subdomain)

---

## 3. Production Security & Settings Invariants (`config/settings/production.py`)

- `DEBUG = False`
- `SECURE_SSL_REDIRECT = True`, `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')`
- `SESSION_COOKIE_SECURE = True`, `SESSION_COOKIE_HTTPONLY = True`
- `CSRF_COOKIE_SECURE = True`, `CSRF_COOKIE_SAMESITE = 'Lax'`
- `X_FRAME_OPTIONS = 'DENY'`, `SECURE_CONTENT_TYPE_NOSNIFF = True`
- `SECURE_HSTS_SECONDS = 31536000`, `SECURE_HSTS_INCLUDE_SUBDOMAINS = True`, `SECURE_HSTS_PRELOAD = True`
- Structured JSON logs (`common.logging.StructuredJsonFormatter`) emitting `request_id` (`X-Correlation-ID`) and `tenant_code` on `stdout`
- Static assets collected via `python manage.py collectstatic --noinput` and served by WhiteNoise (`CompressedManifestStaticFilesStorage`); media uploads isolated per tenant/property (`tenants/<org_id>/properties/<prop_id>/...`)

---

## 4. Pre-Deploy Verification Commands

```bash
python manage.py check --deploy --settings=config.settings.production
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py spectacular --validate --file schema.yml
```

## 5. Backup & Recovery Procedures

1. **Pre-Release Snapshot**:
   ```bash
   pg_dump -Fc --no-owner --no-acl -h "$DB_HOST" -U "$DB_USER" "$DB_NAME" > "omni_hmos_$(date +%Y%m%d_%H%M%S).dump"
   ```
2. **Redis AOF Persistence**: Enabled via `--appendonly yes` on the `redis` container volume (`redis_data`).
3. **Database Restore Drill**:
   ```bash
   pg_restore --clean --if-exists --no-owner -h "$DB_HOST" -U "$DB_USER" -d "$DB_NAME" omni_hmos_backup.dump
   ```
4. **Pending Pre-Go-Live Verification**: Live PostgreSQL row-locking concurrency tests and live Redis multi-worker pubsub/Celery smoke tests were not executed on the Windows development host due to missing local `psycopg_binary`/`libpq`; run the pytest suite against the containerized `db` + `redis` services in staging prior to production cutover.

---

## 6. Vercel Serverless Deployment & CI/CD Automation

- **Configuration**: [vercel.json](../../vercel.json) routes HTTP traffic to `config/wsgi.py` via `@vercel/python` (Python 3.12), and [.vercelignore](../../.vercelignore) excludes local virtualenvs, SQLite DBs, caches, and `.env` files.
- **GitHub Actions Workflow**: [.github/workflows/vercel-deploy.yml](../../.github/workflows/vercel-deploy.yml) runs `python manage.py check` and `pytest` first, then deploys preview builds on pull requests to `main` and production builds on pushes to `main` (or manual `workflow_dispatch`).
- **Required GitHub Secrets**:
  - `VERCEL_TOKEN`
  - `VERCEL_ORG_ID`
  - `VERCEL_PROJECT_ID`
- **Required Vercel Environment Variables**:
  - `DJANGO_SETTINGS_MODULE=config.settings.production`
  - `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` (include your Vercel domain / `.vercel.app`), `CORS_ALLOWED_ORIGINS`
  - External managed PostgreSQL (`DB_ENGINE=django.db.backends.postgresql`, `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_PORT`) and managed Redis (`REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`)
- **Runtime Scope Note**: Vercel Functions serve stateless HTTP WSGI (`config.wsgi:application`). Daphne has been removed; if live WebSockets (`config.asgi:application`) are needed in production, run an ASGI server (e.g., `uvicorn`) on persistent container infrastructure alongside Celery worker/beat processes.
