from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import StayLog


@admin.register(StayLog)
class StayLogAdmin(ModelAdmin):
    list_display = ('reservation', 'guest', 'room', 'property', 'check_in_time', 'check_out_time', 'is_id_verified')
    list_filter = ('property', 'is_id_verified')
    search_fields = ('reservation__confirmation_code', 'guest__email', 'room__room_number')
