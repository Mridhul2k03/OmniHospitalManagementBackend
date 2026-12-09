"""Guest CRM serializers with identity document protection."""
from rest_framework import serializers
from .models import GuestProfile

FULL_ID_DOC_ROLES = frozenset({
    'SUPER_ADMIN', 'ORG_ADMIN', 'OPERATIONS_DIRECTOR', 'PROPERTY_MANAGER', 'FRONT_DESK',
})


def _mask_document_number(value: str) -> str:
    raw = str(value or '').strip()
    if not raw:
        return ''
    if len(raw) <= 4:
        return '*' * len(raw)
    return f"{'*' * (len(raw) - 4)}{raw[-4:]}"


class GuestProfileSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source='organization.name', read_only=True)
    masked_id_document = serializers.SerializerMethodField()

    class Meta:
        model = GuestProfile
        fields = '__all__'
        read_only_fields = ('id', 'organization', 'created_at', 'updated_at')

    def get_masked_id_document(self, obj) -> str:
        return _mask_document_number(getattr(obj, 'id_document_number', ''))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user and getattr(user, 'is_authenticated', False):
            if not (getattr(user, 'is_superuser', False) or getattr(user, 'role', '') in FULL_ID_DOC_ROLES):
                data['id_document_number'] = _mask_document_number(data.get('id_document_number', ''))
        return data
