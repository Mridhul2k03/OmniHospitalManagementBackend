"""Shared view helpers for operations."""
from rest_framework import status
from rest_framework.response import Response
from common.validators import is_valid_uuid as _is_uuid
from ..services import resolve_user_organization


def _require_org(request):
    org = resolve_user_organization(request)
    if not org:
        return None, Response({"error": "Active organization context required."}, status=status.HTTP_403_FORBIDDEN)
    return org, None
