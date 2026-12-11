
from django.db import models
from django.core.validators import MinValueValidator

from apps.catalog.models import Product


class Stock(models.Model):

    product = models.OneToOneField(
        Product,
        on_delete=models.PROTECT,
        related_name='stock'
    )

    quantity = models.PositiveIntegerField(default=0)

    reserved_quantity = models.PositiveIntegerField(default=0)

    reorder_level = models.PositiveIntegerField(default=5)

    updated_at = models.DateTimeField(auto_now=True)

    @property
    def available_quantity(self):
        return self.quantity - self.reserved_quantity

    def __str__(self):
        return f"{self.product.name} - Stock: {self.quantity}"


class StockMovement(models.Model):

    MOVEMENT_TYPES = [
        ('IN', 'Stock In'),
        ('OUT', 'Stock Out'),
        ('ADJUSTMENT', 'Stock Adjustment'),
    ]

    stock = models.ForeignKey(
        Stock,
        on_delete=models.PROTECT,
        related_name='movements'
    )

    movement_type = models.CharField(
        max_length=15,
        choices=MOVEMENT_TYPES
    )

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)]
    )

    reference = models.CharField(
        max_length=100,
        blank=True
    )

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.stock.product.name} - {self.movement_type}"
