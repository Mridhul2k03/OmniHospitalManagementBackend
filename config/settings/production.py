"""
Production settings for Hospitality Management Operating System (HMOS).
"""
from .base import *

DEBUG = False

# Strict Security Headers
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = 'Lax'
AUTH_COOKIE_SAMESITE = get_env_str('AUTH_COOKIE_SAMESITE', 'Strict')
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# Behind nginx proxy - trust X-Forwarded-Proto header
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Production Redis Channels & Cache (never silently use in-memory backends)
if not REDIS_URL or not REDIS_URL.startswith(('redis://', 'rediss://')):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured("REDIS_URL must be configured with redis:// or rediss:// in production.")

WS_ALLOW_QUERY_TOKEN = get_env_bool('WS_ALLOW_QUERY_TOKEN', False)

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [REDIS_URL],
        },
    }
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': REDIS_URL,
    }
}

# CSRF trusted origins for cookie auth
CSRF_TRUSTED_ORIGINS = [
    origin for origin in CORS_ALLOWED_ORIGINS
]

from django.core.checks import Warning as CheckWarning, Tags, register as register_check
from .env import validate_production_environment


@register_check(Tags.security, deploy=True)
def check_production_environment(app_configs, **kwargs):
    warnings_list = []
    channel_backend = CHANNEL_LAYERS.get('default', {}).get('BACKEND', '')
    cache_backend = CACHES.get('default', {}).get('BACKEND', '')
    issues = validate_production_environment(
        SECRET_KEY,
        DB_ENGINE,
        ALLOWED_HOSTS,
        channel_backend=channel_backend,
        cache_backend=cache_backend,
        redis_url=REDIS_URL,
        celery_broker_url=CELERY_BROKER_URL,
        celery_always_eager=CELERY_TASK_ALWAYS_EAGER,
    )
    for idx, msg in enumerate(issues, start=1):
        warnings_list.append(CheckWarning(msg, id=f'hmos.W{idx:03d}'))
    return warnings_list
