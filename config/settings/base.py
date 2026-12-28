"""
Base Django settings for Hospitality Management Operating System (HMOS).
"""
import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
from .env import get_env_bool, get_env_int, get_env_list, get_env_str

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load environment variables from .env
load_dotenv(BASE_DIR / '.env')

# Security settings
SECRET_KEY = get_env_str('DJANGO_SECRET_KEY', 'django-insecure-dev-key-change-in-production')
DEBUG = get_env_bool('DJANGO_DEBUG', False)
ALLOWED_HOSTS = get_env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1')

# Application definition
INSTALLED_APPS = [
    # Django Unfold Admin Theme (must be before django.contrib.admin)
    'unfold',
    'unfold.contrib.filters',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third party packages
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    'drf_spectacular',
    'channels',

    # Domain apps (Phase 1 Foundation)
    'apps.accounts',
    'apps.organizations',
    'apps.corporate',
    'apps.properties',
    'apps.rooms',
    'apps.availability',
    'apps.guests',
    'apps.reservations',
    'apps.billing',
    'apps.payments',
    'apps.frontoffice',
    'apps.operations',
    'apps.platform_admin',
    'apps.pricing',
    'apps.loyalty',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'common.exceptions.middleware.CorrelationIdMiddleware',
    'common.tenancy.middleware.TenantMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Database configuration
from urllib.parse import urlparse, parse_qs, unquote

DATABASE_URL = get_env_str('DATABASE_URL', '')
DB_ENGINE = get_env_str('DB_ENGINE', 'django.db.backends.sqlite3')
DB_NAME = get_env_str('DB_NAME', 'db.sqlite3')

if DATABASE_URL.startswith(('postgres://', 'postgresql://')):
    parsed_db = urlparse(DATABASE_URL)
    DB_ENGINE = 'django.db.backends.postgresql'
    db_host = parsed_db.hostname or 'localhost'
    query_ssl = parse_qs(parsed_db.query).get('sslmode', [''])[0]
    db_sslmode = get_env_str('DB_SSLMODE', query_ssl)
    if not db_sslmode and db_host.endswith(('.supabase.co', '.supabase.com')):
        db_sslmode = 'require'
    pg_config = {
        'ENGINE': DB_ENGINE,
        'NAME': unquote(parsed_db.path.lstrip('/')) or 'postgres',
        'USER': unquote(parsed_db.username or 'postgres'),
        'PASSWORD': unquote(parsed_db.password or ''),
        'HOST': db_host,
        'PORT': str(parsed_db.port or 5432),
        'CONN_MAX_AGE': get_env_int('DB_CONN_MAX_AGE', 600, min_value=0),
    }
    if db_sslmode:
        pg_config['OPTIONS'] = {'sslmode': db_sslmode}
    if get_env_bool('DB_DISABLE_SERVER_SIDE_CURSORS', False):
        pg_config['DISABLE_SERVER_SIDE_CURSORS'] = True
    DATABASES = {'default': pg_config}
elif 'postgresql' in DB_ENGINE:
    db_host = get_env_str('DB_HOST', 'localhost')
    db_sslmode = get_env_str('DB_SSLMODE', '')
    if not db_sslmode and db_host.endswith(('.supabase.co', '.supabase.com')):
        db_sslmode = 'require'
    pg_config = {
        'ENGINE': DB_ENGINE,
        'NAME': DB_NAME,
        'USER': get_env_str('DB_USER', 'postgres'),
        'PASSWORD': get_env_str('DB_PASSWORD', ''),
        'HOST': db_host,
        'PORT': get_env_str('DB_PORT', '5432'),
        'CONN_MAX_AGE': get_env_int('DB_CONN_MAX_AGE', 600, min_value=0),
    }
    if db_sslmode:
        pg_config['OPTIONS'] = {'sslmode': db_sslmode}
    if get_env_bool('DB_DISABLE_SERVER_SIDE_CURSORS', False):
        pg_config['DISABLE_SERVER_SIDE_CURSORS'] = True
    DATABASES = {'default': pg_config}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / DB_NAME,
        }
    }

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static and Media files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# WhiteNoise for static file serving in production
if not DEBUG:
    STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# REST Framework configuration
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'apps.accounts.authentication.CookieOrBearerJWTAuthentication',
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_PAGINATION_CLASS': 'common.pagination.StandardResultsSetPagination',
    'PAGE_SIZE': 20,
    'EXCEPTION_HANDLER': 'common.exceptions.handler.custom_exception_handler',
    'DEFAULT_SCHEMA_CLASS': 'common.openapi.HMOSAutoSchema',
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
        'rest_framework.throttling.ScopedRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'anon': get_env_str('THROTTLE_RATE_ANON', '120/min'),
        'user': get_env_str('THROTTLE_RATE_USER', '600/min'),
        'auth_otp': get_env_str('THROTTLE_RATE_OTP', '10/min'),
        'auth_login': get_env_str('THROTTLE_RATE_LOGIN', '20/min'),
    },
    'DATETIME_FORMAT': 'iso-8601',
    'DATE_FORMAT': 'iso-8601',
}

# SimpleJWT configuration
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(days=get_env_int('JWT_ACCESS_TOKEN_LIFETIME_MINUTES', 60, min_value=1)),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=get_env_int('JWT_REFRESH_TOKEN_LIFETIME_DAYS', 7, min_value=1)),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
}

# OpenAPI / Swagger via drf-spectacular
SPECTACULAR_SETTINGS = {
    'TITLE': 'Hospitality Management Operating System (HMOS) API',
    'DESCRIPTION': (
        'Enterprise multi-tenant hospitality management SaaS REST API covering authentication, '
        'PMS, billing & folios, F&B POS, KDS, housekeeping, maintenance, transport, security, '
        'inventory, spa, banquets, corporate governance, shareholder portal, dynamic pricing, and loyalty.'
    ),
    'VERSION': '1.0.0',
    'SCHEMA_PATH_PREFIX': r'/api/v1',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SWAGGER_UI_SETTINGS': {
        'deepLinking': True,
        'persistAuthorization': True,
        'displayOperationId': True,
    },
}

# CORS & Cookie Security Configuration
from corsheaders.defaults import default_headers

CORS_ALLOWED_ORIGINS = get_env_list(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:3000,http://localhost:5173,http://localhost:5174'
)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = list(default_headers) + [
    'x-tenant-id',
    'x-property-id',
    'x-correlation-id',
]

CSRF_TRUSTED_ORIGINS = list(CORS_ALLOWED_ORIGINS)
CSRF_COOKIE_HTTPONLY = False  # Allows SPA JS double-submit X-CSRFToken header
CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
AUTH_COOKIE_SAMESITE = get_env_str('AUTH_COOKIE_SAMESITE', 'Lax' if DEBUG else 'Strict')

# Redis & Channels configuration
REDIS_URL = get_env_str('REDIS_URL', 'redis://127.0.0.1:6379/0')
WS_ALLOW_QUERY_TOKEN = get_env_bool('WS_ALLOW_QUERY_TOKEN', True)
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {
            'hosts': [REDIS_URL],
        },
    } if 'redis' in REDIS_URL and not DEBUG else {
        'BACKEND': 'channels.layers.InMemoryChannelLayer'
    }
}

# Celery configuration
CELERY_BROKER_URL = get_env_str('CELERY_BROKER_URL', 'redis://127.0.0.1:6379/1')
CELERY_RESULT_BACKEND = get_env_str('CELERY_RESULT_BACKEND', 'redis://127.0.0.1:6379/2')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_DEFAULT_RETRY_DELAY = 10
CELERY_TASK_ALWAYS_EAGER = get_env_bool('CELERY_TASK_ALWAYS_EAGER', False)

# Email backend
EMAIL_BACKEND = get_env_str('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = get_env_str('EMAIL_HOST', 'localhost')
EMAIL_PORT = get_env_int('EMAIL_PORT', 587, min_value=1)
EMAIL_HOST_USER = get_env_str('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = get_env_str('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = get_env_bool('EMAIL_USE_TLS', False)
EMAIL_USE_SSL = get_env_bool('EMAIL_USE_SSL', False)
EMAIL_TIMEOUT = get_env_int('EMAIL_TIMEOUT', 15, min_value=1)
DEFAULT_FROM_EMAIL = get_env_str('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'no-reply@omnihospitality.com')

# OTP configuration
OTP_EXPIRY_SECONDS = get_env_int('OTP_EXPIRY_SECONDS', 600, min_value=60)
OTP_VERIFICATION_TOKEN_TTL_SECONDS = get_env_int('OTP_VERIFICATION_TOKEN_TTL_SECONDS', 900, min_value=60)
OTP_RESEND_COOLDOWN_SECONDS = get_env_int('OTP_RESEND_COOLDOWN_SECONDS', 30, min_value=0)

# Structured Logging
LOG_LEVEL = get_env_str('DJANGO_LOG_LEVEL', 'INFO').upper()
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'request_context': {
            '()': 'common.logging.RequestContextFilter',
        },
    },
    'formatters': {
        'structured_console': {
            'format': '%(asctime)s %(levelname)s [%(name)s] [req=%(request_id)s tenant=%(tenant_code)s] %(message)s',
        },
        'json': {
            '()': 'common.logging.StructuredJsonFormatter',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['request_context'],
            'formatter': 'structured_console' if DEBUG else 'json',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        'hmos.audit': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}


# Django Unfold Admin Dashboard Configuration
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

UNFOLD = {
    "SITE_TITLE": "HMOS Platform Admin",
    "SITE_HEADER": "HMOS — Hospitality Management OS",
    "SITE_SUBHEADER": "Enterprise Multi-Tenant Control Plane",
    "THEME": "light",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "DASHBOARD_CALLBACK": "config.admin_dashboard.dashboard_callback",
    "COLORS": {
        "primary": {
            "50": "255 251 235",
            "100": "254 243 199",
            "200": "253 230 138",
            "300": "252 211 77",
            "400": "251 191 36",
            "500": "245 158 11",
            "600": "217 119 6",
            "700": "180 83 9",
            "800": "146 64 14",
            "900": "120 53 15",
            "950": "69 26 3",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": _("Overview"),
                "separator": True,
                "items": [
                    {
                        "title": _("Dashboard"),
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                ],
            },
            {
                "title": _("Tenancy & Users"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Organizations"),
                        "icon": "apartment",
                        "link": reverse_lazy("admin:organizations_organization_changelist"),
                    },
                    {
                        "title": _("Users"),
                        "icon": "group",
                        "link": reverse_lazy("admin:accounts_user_changelist"),
                    },
                    {
                        "title": _("Properties"),
                        "icon": "domain",
                        "link": reverse_lazy("admin:properties_property_changelist"),
                    },
                ],
            },
            {
                "title": _("PMS & Front Office"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Rooms"),
                        "icon": "bed",
                        "link": reverse_lazy("admin:rooms_room_changelist"),
                    },
                    {
                        "title": _("Reservations"),
                        "icon": "event_available",
                        "link": reverse_lazy("admin:reservations_reservation_changelist"),
                    },
                    {
                        "title": _("Guests"),
                        "icon": "person",
                        "link": reverse_lazy("admin:guests_guestprofile_changelist"),
                    },
                    {
                        "title": _("Stay Logs"),
                        "icon": "key",
                        "link": reverse_lazy("admin:frontoffice_staylog_changelist"),
                    },
                ],
            },
            {
                "title": _("Billing & Payments"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("Folios"),
                        "icon": "receipt_long",
                        "link": reverse_lazy("admin:billing_folio_changelist"),
                    },
                    {
                        "title": _("Charge Events"),
                        "icon": "point_of_sale",
                        "link": reverse_lazy("admin:billing_chargeevent_changelist"),
                    },
                    {
                        "title": _("Payments"),
                        "icon": "payments",
                        "link": reverse_lazy("admin:payments_payment_changelist"),
                    },
                    {
                        "title": _("Refunds"),
                        "icon": "currency_exchange",
                        "link": reverse_lazy("admin:payments_paymentrefund_changelist"),
                    },
                ],
            },
            {
                "title": _("Operations & ERP"),
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": _("KOT Tickets"),
                        "icon": "restaurant",
                        "link": reverse_lazy("admin:operations_kotticket_changelist"),
                    },
                    {
                        "title": _("Housekeeping Tasks"),
                        "icon": "cleaning_services",
                        "link": reverse_lazy("admin:operations_housekeepingtask_changelist"),
                    },
                    {
                        "title": _("Maintenance Tickets"),
                        "icon": "build",
                        "link": reverse_lazy("admin:operations_maintenanceticket_changelist"),
                    },
                    {
                        "title": _("Stock Items"),
                        "icon": "inventory_2",
                        "link": reverse_lazy("admin:operations_stockitem_changelist"),
                    },
                ],
            },
        ],
    },
}
