from django.contrib import admin
from unfold.admin import ModelAdmin
from .models import Folio, ChargeEvent, Invoice


@admin.register(Folio)
class FolioAdmin(ModelAdmin):
    list_display = ('folio_number', 'guest', 'property', 'status', 'total_charges', 'total_payments', 'balance')
    list_filter = ('status', 'property')
    search_fields = ('folio_number', 'guest__email')


@admin.register(ChargeEvent)
class ChargeEventAdmin(ModelAdmin):
    list_display = ('event_id', 'folio', 'source', 'description', 'total_amount', 'status', 'created_at')
    list_filter = ('source', 'status', 'property')
    search_fields = ('event_id', 'description', 'folio__folio_number')


@admin.register(Invoice)
class InvoiceAdmin(ModelAdmin):
    list_display = ('invoice_number', 'folio', 'property', 'total', 'issue_date')
    list_filter = ('property',)
    search_fields = ('invoice_number', 'folio__folio_number')
