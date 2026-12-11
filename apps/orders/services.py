
from django.db import transaction
from apps.orders.models import Order
from apps.payments.models import Payment
from apps.inventory.models import Stock


@transaction.atomic
def cancel_unpaid_order(order_id):
    order = Order.objects.select_for_update().get(id=order_id)

    # Only pending orders can be cancelled.
    if order.status != 'PENDING':
        return False

    # Never cancel an order with a successful payment.
    if Payment.objects.filter(
        order=order,
        status='SUCCESS'
    ).exists():
        return False

    # Release reserved stock for every order item.
    items = order.items.select_related('product').all()

    for item in items:
        if item.product is None:
            continue

        stock = Stock.objects.select_for_update().get(
            product=item.product
        )

        if stock.reserved_quantity < item.quantity:
            raise ValueError(
                f"Insufficient reserved stock for {item.product_name}."
            )

        stock.reserved_quantity -= item.quantity
        stock.save(update_fields=['reserved_quantity', 'updated_at'])

    # Mark pending payments as failed.
    Payment.objects.filter(
        order=order,
        status='PENDING'
    ).update(status='FAILED')

    # Cancel the order.
    order.status = 'CANCELLED'
    order.save(update_fields=['status', 'updated_at'])

    return True
