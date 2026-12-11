
from django.contrib import admin
from .models import Stock, StockMovement


class StockMovementInline(admin.TabularInline):
    model = StockMovement
    extra = 0


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = (
        'product',
        'quantity',
        'reserved_quantity',
        'available_quantity',
        'reorder_level',
        'updated_at',
    )

    search_fields = ('product__name', 'product__sku')
    inlines = [StockMovementInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        'stock',
        'movement_type',
        'quantity',
        'reference',
        'created_at',
    )

    list_filter = ('movement_type', 'created_at')
    search_fields = ('stock__product__name', 'reference')
    readonly_fields = ('created_at',)
