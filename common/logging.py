"""
Structured logging filters and formatters injecting request correlation IDs and tenant context.
"""
import json
import logging
import re
from datetime import datetime, timezone
from common.context import get_current_request_id, get_current_tenant

_URL_SECRET_RE = re.compile(
    r'(?P<scheme>(?:postgres(?:ql)?|amqps?|rediss?)://)(?P<user>[^:@/\s]*):(?P<pass>[^@/\s]+)@',
    re.IGNORECASE,
)


def redact_sensitive_text(text: str) -> str:
    """Redact embedded credentials in database and broker URLs before logging."""
    if not text:
        return text
    return _URL_SECRET_RE.sub(r'\g<scheme>\g<user>:***@', text)


class RequestContextFilter(logging.Filter):
    """Injects `request_id` and `tenant_id` into every log record."""

    def filter(self, record):
        record.request_id = get_current_request_id() or '-'
        tenant = get_current_tenant()
        record.tenant_id = str(getattr(tenant, 'id', '-')) if tenant else '-'
        record.tenant_code = getattr(tenant, 'code', '-') if tenant else '-'
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON for production log aggregators."""

    def format(self, record):
        payload = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': redact_sensitive_text(record.getMessage()),
            'request_id': getattr(record, 'request_id', '-'),
            'tenant_id': getattr(record, 'tenant_id', '-'),
            'tenant_code': getattr(record, 'tenant_code', '-'),
        }
        if record.exc_info:
            payload['exception'] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)
