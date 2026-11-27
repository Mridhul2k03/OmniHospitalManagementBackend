"""
Celery configuration for Hospitality Management Operating System (HMOS).
"""
import os
from celery import Celery

# Ensure compatibility with Redis < 6.0 (e.g. Windows local Redis) if redis-py >= 6 defaults to RESP3
try:
    import redis.connection
    if getattr(redis.connection.AbstractConnection.__init__, '__defaults__', None):
        _orig_init = redis.connection.AbstractConnection.__init__
        if not getattr(_orig_init, '_resp2_patched', False):
            def _resp2_init(self, *args, **kwargs):
                kwargs.setdefault('protocol', 2)
                return _orig_init(self, *args, **kwargs)
            _resp2_init._resp2_patched = True
            redis.connection.AbstractConnection.__init__ = _resp2_init
except Exception:
    pass

# Set default Django settings module for celery
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')

app = Celery('omni_hospitality')

# Load configuration from Django settings, namespace='CELERY'
app.config_from_object('django.conf:settings', namespace='CELERY')

# Auto-discover tasks across all installed apps
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')
