
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services import cancel_unpaid_order


class Command(BaseCommand):
    help = "Expire unpaid orders older than 30 minutes."

    def handle(self, *args, **options):
        expiry_time = timezone.now() - timedelta(minutes=30)

        expired_orders = Order.objects.filter(
            status='PENDING',
            created_at__lt=expiry_time
        ).values_list('id', flat=True)

        expired_count = 0

        for order_id in expired_orders.iterator():
            try:
                if cancel_unpaid_order(order_id):
                    expired_count += 1
            except Order.DoesNotExist:
                continue

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully expired {expired_count} unpaid orders."
            )
        )
