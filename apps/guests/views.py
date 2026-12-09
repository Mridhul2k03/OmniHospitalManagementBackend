"""
Guest serializers and viewsets.
"""
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from common.permissions import HasResourcePermission, IsShareholderReadOnly
from common.tenancy.access import resolve_effective_organization
from .models import GuestProfile
from .serializers import GuestProfileSerializer


class GuestProfileViewSet(viewsets.ModelViewSet):
    serializer_class = GuestProfileSerializer
    permission_classes = [HasResourcePermission('guests'), IsShareholderReadOnly]
    filterset_fields = ['vip_status', 'nationality']
    search_fields = ['first_name', 'last_name', 'email', 'phone_number', 'id_document_number']

    def get_queryset(self):
        return GuestProfile.objects.for_user(self.request.user)

    def perform_create(self, serializer):
        org = resolve_effective_organization(self.request.user)
        if not org:
            raise PermissionDenied("Active organization context is required.")
        if self.request.user.is_superuser or getattr(self.request.user, 'role', '') == 'SUPER_ADMIN':
            serializer.save(organization=serializer.validated_data.get('organization') or org)
        else:
            serializer.save(organization=org)

    def perform_update(self, serializer):
        if self.request.user.is_superuser or getattr(self.request.user, 'role', '') == 'SUPER_ADMIN':
            serializer.save()
        else:
            serializer.save(organization=serializer.instance.organization)
