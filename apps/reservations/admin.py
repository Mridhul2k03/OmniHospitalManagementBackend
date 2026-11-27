from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import Reservation, ReservationRoom


@admin.register(Reservation)
class ReservationAdmin(ModelAdmin):
    list_display = ('confirmation_code', 'guest', 'property', 'status', 'check_in_date', 'check_out_date', 'total_amount')
    list_filter = ('status', 'source', 'property')
    search_fields = ('confirmation_code', 'guest__first_name', 'guest__last_name', 'guest__email')


@admin.register(ReservationRoom)
class ReservationRoomAdmin(ModelAdmin):
    list_display = ('reservation', 'room_type', 'allocated_room', 'nightly_rate')
