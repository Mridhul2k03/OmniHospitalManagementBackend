"""
Centralized environment variable parsing and validation helpers for OMNI HMOS settings.
"""
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse
from django.core.exceptions import ImproperlyConfigured

_DIRECT_SUPABASE_HOST_RE = re.compile(r'^db\.[a-z0-9]+\.supabase\.co$', re.IGNORECASE)
_PLACEHOLDER_PASSWORDS = {'[YOUR-DATABASE-PASSWORD]', 'YOUR-DATABASE-PASSWORD', 'YOUR_PASSWORD', 'PASSWORD'}


def get_env_str(name: str, default: str = '', required: bool = False) -> str:
    value = os.environ.get(name, default)
    if value is None:
        value = default
    value = str(value).strip()
    if required and not value:
        raise ImproperlyConfigured(f"Missing required environment variable: {name}")
    return value


def get_env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == '':
        return default
    val = str(raw).strip().lower()
    if val in ('true', '1', 'yes', 'on'):
        return True
    if val in ('false', '0', 'no', 'off'):
        return False
    raise ImproperlyConfigured(f"Invalid boolean value for {name}: {raw!r}")


def get_env_int(name: str, default: int, min_value: int = None, max_value: int = None) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == '':
        val = default
    else:
        try:
            val = int(str(raw).strip())
        except ValueError as exc:
            raise ImproperlyConfigured(f"Invalid integer value for {name}: {raw!r}") from exc
    if min_value is not None and val < min_value:
        raise ImproperlyConfigured(f"{name} must be >= {min_value} (got {val}).")
    if max_value is not None and val > max_value:
        raise ImproperlyConfigured(f"{name} must be <= {max_value} (got {val}).")
    return val


def get_env_list(name: str, default: str = '') -> List[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in str(raw).split(',') if item.strip()]


def build_database_config(base_dir: Path, is_vercel: bool = False) -> Tuple[str, Dict]:
    """
    Build Django's default DATABASES['default'] dict without opening a connection.

    Precedence:
    1. DATABASE_URL (postgres:// or postgresql://)
    2. Separate DB_ENGINE / DB_NAME / DB_USER / DB_PASSWORD / DB_HOST / DB_PORT
    3. Local SQLite fallback (rejected in production settings)
    """
    database_url = get_env_str('DATABASE_URL', '')
    db_engine = get_env_str('DB_ENGINE', 'django.db.backends.sqlite3')
    db_name = get_env_str('DB_NAME', 'db.sqlite3')

    if database_url:
        if not database_url.startswith(('postgres://', 'postgresql://')):
            raise ImproperlyConfigured(
                "DATABASE_URL must start with 'postgresql://' or 'postgres://'."
            )
        parsed = urlparse(database_url)
        db_engine = 'django.db.backends.postgresql'
        host = parsed.hostname or ''
        port = str(parsed.port or 5432)
        name = unquote(parsed.path.lstrip('/')) or 'postgres'
        user = unquote(parsed.username or '')
        password = unquote(parsed.password or '')
        query_params = parse_qs(parsed.query)
        query_sslmode = query_params.get('sslmode', [''])[0].strip()
        sslmode = get_env_str('DB_SSLMODE', query_sslmode)
        return db_engine, _build_postgres_dict(
            engine=db_engine,
            name=name,
            user=user,
            password=password,
            host=host,
            port=port,
            sslmode=sslmode,
            is_vercel=is_vercel,
        )

    if 'postgresql' in db_engine:
        host = get_env_str('DB_HOST', 'localhost')
        port = get_env_str('DB_PORT', '5432')
        user = get_env_str('DB_USER', 'postgres')
        password = get_env_str('DB_PASSWORD', '')
        sslmode = get_env_str('DB_SSLMODE', '')
        return db_engine, _build_postgres_dict(
            engine=db_engine,
            name=db_name,
            user=user,
            password=password,
            host=host,
            port=port,
            sslmode=sslmode,
            is_vercel=is_vercel,
        )

    return db_engine, {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': base_dir / db_name,
    }


def _build_postgres_dict(
    *,
    engine: str,
    name: str,
    user: str,
    password: str,
    host: str,
    port: str,
    sslmode: str,
    is_vercel: bool,
) -> Dict:
    is_transaction_pooler = port == '6543'
    disable_cursors = get_env_bool('DB_DISABLE_SERVER_SIDE_CURSORS', is_transaction_pooler)
    default_conn_max_age = 0 if (is_vercel or is_transaction_pooler) else 600
    conn_max_age = get_env_int('DB_CONN_MAX_AGE', default_conn_max_age, min_value=0)
    if is_transaction_pooler:
        conn_max_age = 0

    if not sslmode and host.endswith(('.supabase.co', '.supabase.com')):
        sslmode = 'require'

    options: Dict = {
        'connect_timeout': get_env_int('DB_CONNECT_TIMEOUT', 10, min_value=1),
    }
    if sslmode:
        options['sslmode'] = sslmode
    if is_transaction_pooler or disable_cursors:
        # psycopg v3 compatibility with Supavisor/PgBouncer transaction pooling
        options['prepare_threshold'] = None

    config: Dict = {
        'ENGINE': engine,
        'NAME': name,
        'USER': user,
        'PASSWORD': password,
        'HOST': host,
        'PORT': port,
        'CONN_MAX_AGE': conn_max_age,
        'OPTIONS': options,
    }
    if disable_cursors:
        config['DISABLE_SERVER_SIDE_CURSORS'] = True
    return config


def validate_production_environment(
    secret_key: str,
    db_engine: str,
    allowed_hosts: List[str],
    channel_backend: str = '',
    cache_backend: str = '',
    redis_url: str = '',
    celery_broker_url: str = '',
    celery_always_eager: bool = False,
    db_config: Optional[Dict] = None,
    is_vercel: bool = False,
) -> List[str]:
    """
    Validate critical production configuration values.
    Returns a list of configuration warning/error strings.
    """
    issues = []
    if not secret_key or secret_key.startswith('django-insecure-') or 'dev-secret-key' in secret_key:
        issues.append("DJANGO_SECRET_KEY is using a development/insecure value in production.")
    if 'sqlite3' in db_engine:
        issues.append("DB_ENGINE uses SQLite in production; PostgreSQL is recommended for concurrency and row locking.")
    if not allowed_hosts or '*' in allowed_hosts:
        issues.append("DJANGO_ALLOWED_HOSTS should explicitly list allowed hostnames in production.")
    if channel_backend and 'InMemoryChannelLayer' in channel_backend:
        issues.append("CHANNEL_LAYERS uses InMemoryChannelLayer in production; configure RedisChannelLayer via REDIS_URL.")
    if cache_backend and 'LocMemCache' in cache_backend:
        issues.append("CACHES uses LocMemCache in production; configure RedisCache via REDIS_URL.")
    if redis_url and any(loc in redis_url for loc in ('localhost', '127.0.0.1')):
        issues.append("REDIS_URL points to loopback (localhost/127.0.0.1) in production; verify external Redis service.")
    if celery_broker_url and ('memory://' in celery_broker_url or any(loc in celery_broker_url for loc in ('localhost', '127.0.0.1'))):
        issues.append("CELERY_BROKER_URL uses in-memory or loopback broker in production; configure durable Redis/AMQP broker.")
    if celery_always_eager:
        issues.append("CELERY_TASK_ALWAYS_EAGER is True in production; background tasks must run asynchronously via Celery workers.")
    if db_config and 'postgresql' in db_config.get('ENGINE', ''):
        host = str(db_config.get('HOST') or '')
        port = str(db_config.get('PORT') or '')
        password = str(db_config.get('PASSWORD') or '')
        conn_max_age = db_config.get('CONN_MAX_AGE', 0)
        sslmode = str((db_config.get('OPTIONS') or {}).get('sslmode') or '').lower()
        if _DIRECT_SUPABASE_HOST_RE.match(host):
            issues.append(
                "DB host uses Supabase's direct endpoint (db.<ref>.supabase.co), which is IPv6-only on newer projects "
                "and fails on IPv4-only environments like Vercel. Use the IPv4-compatible Supabase Shared Pooler host "
                "(*.pooler.supabase.com) with username 'postgres.<project-ref>'."
            )
        if password in _PLACEHOLDER_PASSWORDS:
            issues.append("Database password is still set to a placeholder value.")
        if sslmode != 'require' and sslmode not in ('verify-ca', 'verify-full'):
            issues.append("PostgreSQL SSL should be enforced (sslmode=require) in production.")
        if (is_vercel or port == '6543') and conn_max_age:
            issues.append("CONN_MAX_AGE should be 0 on Vercel serverless and transaction pooler (port 6543) deployments.")
    return issues
