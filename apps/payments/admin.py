
from django.contrib import admin
from .models import Payment, WebhookEvent, Refund

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'order',
        'payment_method',
        'amount',
        'status',
        'transaction_id',
        'created_at',
    )

    list_filter = ('payment_method', 'status', 'created_at')

    search_fields = (
        'order__order_number',
        'transaction_id',
    )

    readonly_fields = ('created_at', 'updated_at')

    ordering = ('-created_at',)

@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ('event_id', 'event_type', 'received_at')
    search_fields = ('event_id', 'event_type')
    readonly_fields = ('event_id', 'event_type', 'received_at')
    ordering = ('-received_at',)

@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'payment',
        'amount',
        'gateway_refund_id',
        'status',
        'created_at',
    )

    list_filter = (
        'status',
        'created_at',
    )

    search_fields = (
        'gateway_refund_id',
        'payment__transaction_id',
        'payment__order__order_number',
    )

    readonly_fields = (
        'gateway_refund_id',
        'gateway_response',
        'created_at',
        'updated_at',
    )

    ordering = ('-created_at',)