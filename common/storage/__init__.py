"""
Tenant-aware and property-aware file storage paths, traversal guards, and upload validation.
"""
import os
import posixpath
import uuid
from django.core.exceptions import PermissionDenied, ValidationError

ALLOWED_UPLOAD_EXTENSIONS = frozenset({'.png', '.jpg', '.jpeg', '.webp', '.pdf', '.csv'})
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def sanitize_filename(filename: str) -> str:
    base = os.path.basename(str(filename or 'file')).strip()
    cleaned = ''.join(ch if ch.isalnum() or ch in ('-', '_', '.') else '_' for ch in base)
    return cleaned or f"upload_{uuid.uuid4().hex[:8]}"


def validate_uploaded_file(
    uploaded_file,
    allowed_extensions=ALLOWED_UPLOAD_EXTENSIONS,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> str:
    """Validate uploaded filename, allowed extension, non-empty payload, and size ceiling."""
    if uploaded_file is None:
        raise ValidationError("No file provided.")

    raw_name = getattr(uploaded_file, 'name', '') or ''
    if '..' in raw_name or '/' in raw_name.replace('\\', '/').lstrip('/'):
        base_only = os.path.basename(raw_name.replace('\\', '/'))
        if not base_only or '..' in raw_name:
            raise ValidationError("Invalid uploaded filename.")

    _, ext = os.path.splitext(raw_name)
    if ext.lower() not in allowed_extensions:
        raise ValidationError(f"Unsupported file extension '{ext or 'none'}'.")

    size = getattr(uploaded_file, 'size', None)
    if size is not None:
        if size <= 0:
            raise ValidationError("Uploaded file is empty.")
        if size > max_bytes:
            raise ValidationError(f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes.")

    return sanitize_filename(raw_name)


def tenant_upload_path(instance, filename: str, category: str = 'uploads') -> str:
    """
    Generate an isolated storage path scoped by organization (and property if present).
    Fails closed if organization context cannot be resolved.
    """
    org_id = getattr(instance, 'organization_id', None)
    if not org_id and hasattr(instance, 'property') and instance.property is not None:
        org_id = instance.property.organization_id
    if not org_id:
        raise ValidationError("Cannot store file without an organization scope.")

    safe_name = f"{uuid.uuid4().hex[:8]}_{sanitize_filename(filename)}"
    prop_id = getattr(instance, 'property_id', None)
    if prop_id:
        return posixpath.join('tenants', str(org_id), 'properties', str(prop_id), category, safe_name)
    return posixpath.join('tenants', str(org_id), category, safe_name)


def assert_tenant_storage_path(relative_path: str, organization_id, property_id=None) -> str:
    """Validate that a relative media path stays strictly within the tenant/property prefix."""
    normalized = posixpath.normpath(str(relative_path or '').replace('\\', '/')).lstrip('/')
    if not normalized or normalized.startswith('..') or '/../' in f"/{normalized}/":
        raise PermissionDenied("Invalid storage path.")

    expected_prefix = f"tenants/{organization_id}/"
    if property_id:
        expected_prefix = f"tenants/{organization_id}/properties/{property_id}/"

    if not normalized.startswith(expected_prefix):
        raise PermissionDenied("Cross-tenant or unauthorized property storage access denied.")
    return normalized
