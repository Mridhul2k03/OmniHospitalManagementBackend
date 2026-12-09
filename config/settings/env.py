"""
Centralized environment variable parsing and validation helpers for OMNI HMOS settings.
"""
import os
from typing import List
from django.core.exceptions import ImproperlyConfigured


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


def validate_production_environment(
    secret_key: str,
    db_engine: str,
    allowed_hosts: List[str],
    channel_backend: str = '',
    cache_backend: str = '',
    redis_url: str = '',
    celery_broker_url: str = '',
    celery_always_eager: bool = False,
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
    return issues
