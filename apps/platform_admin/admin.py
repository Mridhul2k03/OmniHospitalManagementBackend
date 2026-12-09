from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import PlatformAuditLog


@admin.register(PlatformAuditLog)
class PlatformAuditLogAdmin(ModelAdmin):
    list_display = ('timestamp', 'action', 'resource_type', 'resource_id', 'actor_email', 'organization')
    list_filter = ('action', 'resource_type')
    search_fields = ('actor_email', 'resource_id', 'request_id')
    readonly_fields = ('id', 'timestamp', 'request_id', 'organization', 'actor', 'actor_email', 'action', 'resource_type', 'resource_id', 'ip_address', 'metadata')
