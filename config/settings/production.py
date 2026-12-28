"""
Production settings for Hospitality Management Operating System (HMOS).
"""
from .base import *

DEBUG = False

# Always enable WhiteNoise in production (even if DJANGO_DEBUG was set in env before overriding DEBUG=False)
if 'whitenoise.middleware.WhiteNoiseMiddleware' not in MIDDLEWARE:
    _sec_idx = MIDDLEWARE.index('django.middleware.security.SecurityMiddleware') + 1 if 'django.middleware.security.SecurityMiddleware' in MIDDLEWARE else 0
    MIDDLEWARE.insert(_sec_idx, 'whitenoise.middleware.WhiteNoiseMiddleware')

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}
# Serve static assets from installed packages (Django Admin, Unfold, DRF, Swagger UI)
# even on serverless deployments where collectstatic output (staticfiles/) is gitignored.
WHITENOISE_USE_FINDERS = True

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

from django.core.exceptions import ImproperlyConfigured

# Production database hardening: never silently fall back to SQLite in production
_active_settings_module = os.environ.get('DJANGO_SETTINGS_MODULE', '')
_is_live_production = (_active_settings_module == 'config.settings.production') or IS_VERCEL
_db = DATABASES['default']

if 'postgresql' in _db.get('ENGINE', ''):
    _db_options = dict(_db.get('OPTIONS') or {})
    _explicit_ssl = get_env_str('DB_SSLMODE', '')
    _db_options['sslmode'] = _explicit_ssl or _db_options.get('sslmode') or 'require'
    _db_options.setdefault('connect_timeout', get_env_int('DB_CONNECT_TIMEOUT', 10, min_value=1))
    _db['OPTIONS'] = _db_options
    if IS_VERCEL or str(_db.get('PORT', '')) == '6543':
        _db['CONN_MAX_AGE'] = 0

if _is_live_production:
    if 'postgresql' not in _db.get('ENGINE', ''):
        raise ImproperlyConfigured(
            "Production requires PostgreSQL (set DATABASE_URL or DB_ENGINE=django.db.backends.postgresql). "
            "Silent fallback to SQLite is disabled in production."
        )
    _missing_db_fields = [k for k in ('HOST', 'NAME', 'USER') if not str(_db.get(k) or '').strip()]
    if _missing_db_fields:
        raise ImproperlyConfigured(
            f"Missing required PostgreSQL configuration field(s) in production: {', '.join(_missing_db_fields)}."
        )
    if str(_db.get('PASSWORD') or '') in ('[YOUR-DATABASE-PASSWORD]', 'YOUR-DATABASE-PASSWORD', 'YOUR_PASSWORD', 'PASSWORD'):
        raise ImproperlyConfigured(
            "Database password is still set to a placeholder value in production."
        )

# Behind Vercel / nginx proxy - trust X-Forwarded-Proto header
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Production Redis Channels & Cache (never silently use in-memory backends)
if not REDIS_URL or not REDIS_URL.startswith(('redis://', 'rediss://')):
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

# CSRF trusted origins for cookie auth and Django Admin login behind HTTPS proxy
_host_origins = [
    f"https://{host}"
    for host in ALLOWED_HOSTS
    if host and '*' not in host and not host.startswith('.') and host not in ('localhost', '127.0.0.1')
]
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(
    list(CORS_ALLOWED_ORIGINS) + get_env_list('CSRF_TRUSTED_ORIGINS', '') + _host_origins
))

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
        db_config=DATABASES.get('default'),
        is_vercel=IS_VERCEL,
    )
    for idx, msg in enumerate(issues, start=1):
        warnings_list.append(CheckWarning(msg, id=f'hmos.W{idx:03d}'))
    return warnings_list
