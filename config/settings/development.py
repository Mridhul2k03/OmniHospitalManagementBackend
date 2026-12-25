"""
Development settings for local development.
"""
from .base import *

DEBUG = True

# Allow all hosts in local development
ALLOWED_HOSTS = ['*']

# Ensure CORS allows all local ports in development
CORS_ALLOW_ALL_ORIGINS = True
CSRF_TRUSTED_ORIGINS = [
    'http://localhost:5175',
    'http://127.0.0.1:5175',
    'https://3lrrk4tb-5173.inc1.devtunnels.ms',
    'https://3lrrk4tb-5175.inc1.devtunnels.ms',
    'https://3lrrk4tb-8004.inc1.devtunnels.ms',
]

# Channels fallback to in-memory for local testing if Redis is not running
CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer'
    }
}
