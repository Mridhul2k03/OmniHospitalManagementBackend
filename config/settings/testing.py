"""
Dedicated test settings for deterministic, fast, isolated automated test runs.
"""
from .base import *

DEBUG = False

# Deterministic in-memory channel layer, synchronous Celery, and email outbox
WS_ALLOW_QUERY_TOKEN = True
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    }
}

EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

# Fast password hashing for test user fixtures
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.MD5PasswordHasher',
]

# Keep DRF throttling pipeline active with high test ceilings (explicitly tightened in security tests)
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    'DEFAULT_THROTTLE_RATES': {
        'anon': '10000/min',
        'user': '10000/min',
        'auth_otp': '10000/min',
        'auth_login': '10000/min',
    },
}

# Explicit SQLite test database isolation (prevent .env remote DBs from being touched by tests)
# Set TEST_USE_POSTGRES=1 in CI to run tests against a dedicated PostgreSQL instance.
if not (get_env_bool('TEST_USE_POSTGRES', False) and 'postgresql' in DB_ENGINE):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'test_db.sqlite3',
            'OPTIONS': {'timeout': 30},
        }
    }
