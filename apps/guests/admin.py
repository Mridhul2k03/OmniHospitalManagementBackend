from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import GuestProfile


@admin.register(GuestProfile)
class GuestProfileAdmin(ModelAdmin):
    list_display = ('first_name', 'last_name', 'email', 'phone_number', 'vip_status', 'organization')
    list_filter = ('vip_status', 'organization')
    search_fields = ('first_name', 'last_name', 'email', 'phone_number')
