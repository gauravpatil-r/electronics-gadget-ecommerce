
from decimal import Decimal
from django.db import transaction
from apps.payments.models import Refund
import razorpay
from django.conf import settings
from apps.payments.models import Payment, Refund
from django.core.exceptions import ValidationError

def get_razorpay_client():
    """
    Create and return an authenticated Razorpay client.
    """
    key_id = settings.RAZORPAY_KEY_ID
    key_secret = settings.RAZORPAY_KEY_SECRET

    if not key_id or not key_secret:
        raise ValueError(
            "Razorpay API credentials are missing. Check your .env file."
        )

    return razorpay.Client(auth=(key_id, key_secret))



def create_razorpay_refund(
    payment_id,
    refund_amount,
    idempotency_key,
    notes=''
):
    refund_amount = Decimal(str(refund_amount))

    if refund_amount <= 0:
        raise ValueError('Refund amount must be greater than zero.')

    if refund_amount != refund_amount.quantize(Decimal('0.01')):
        raise ValueError(
            'Refund amount cannot have more than two decimal places.'
        )

    if not idempotency_key:
        raise ValueError('Idempotency key is required.')

    # Step 1: Create or retrieve the local refund record.
    with transaction.atomic():
        payment = (
            Payment.objects
            .select_for_update()
            .get(id=payment_id)
        )

        existing_refund = (
            Refund.objects
            .select_for_update()
            .filter(idempotency_key=idempotency_key)
            .first()
        )

        if existing_refund:
            if existing_refund.payment_id != payment.id:
                raise ValueError(
                    'This idempotency key belongs to another payment.'
                )

            if (
                existing_refund.amount != refund_amount
                or existing_refund.notes != notes
            ):
                raise ValueError(
                    'Retry must use the original refund amount and notes.'
                )

            if existing_refund.gateway_refund_id:
                return existing_refund

            refund = existing_refund

        else:
            if payment.status not in [
                'SUCCESS',
                'PARTIALLY_REFUNDED'
            ]:
                raise ValueError(
                    'Only successful payments can be refunded.'
                )

            if not payment.transaction_id:
                raise ValueError(
                    'Payment transaction ID is missing.'
                )

            existing_refunds = Refund.objects.filter(
                payment=payment,
                status__in=['PENDING', 'PROCESSED']
            )

            already_refunded = sum(
                (item.amount for item in existing_refunds),
                Decimal('0.00')
            )

            remaining_amount = payment.amount - already_refunded

            if refund_amount > remaining_amount:
                raise ValueError(
                    'Refund amount exceeds the remaining refundable amount.'
                )

            refund = Refund.objects.create(
                payment=payment,
                amount=refund_amount,
                idempotency_key=idempotency_key,
                status='PENDING',
                notes=notes,
            )

    # Step 2: Send the request to Razorpay outside the DB transaction.
    client = get_razorpay_client()

    amount_in_paise = int(refund.amount * Decimal('100'))

    refund_response = client.payment.refund(
        payment.transaction_id,
        {
            'amount': amount_in_paise,
            'notes': {
                'reason': refund.notes,
                'order_number': payment.order.order_number,
            }
        },
        headers={
            'X-Refund-Idempotency': str(refund.idempotency_key)
        }
    )

    # Step 3: Save Razorpay's response.
    refund.gateway_refund_id = refund_response.get('id')
    refund.gateway_response = refund_response

    refund.save(
        update_fields=[
            'gateway_refund_id',
            'gateway_response',
            'updated_at'
        ]
    )

    return refund


def create_razorpay_order(payment):
    if payment.gateway_order_id:
        raise ValueError(
            "A Razorpay order already exists for this payment."
        )

    client = get_razorpay_client()

    amount_in_paise = int(payment.amount * Decimal("100"))

    order_data = {
        "amount": amount_in_paise,
        "currency": "INR",
        "receipt": payment.order.order_number,
        "notes": {
            "order_number": payment.order.order_number,
            "payment_id": str(payment.id),
        },
    }

    razorpay_order = client.order.create(data=order_data)

    payment.gateway_order_id = razorpay_order["id"]
    payment.gateway_response = razorpay_order

    payment.save(
        update_fields=[
            "gateway_order_id",
            "gateway_response",
        ]
    )

    return razorpay_order


def verify_razorpay_signature(
    razorpay_order_id,
    razorpay_payment_id,
    razorpay_signature,
):
    """
    Verify the payment signature using Razorpay's SDK.
    """

    client = get_razorpay_client()

    payment_data = {
        "razorpay_order_id": razorpay_order_id,
        "razorpay_payment_id": razorpay_payment_id,
        "razorpay_signature": razorpay_signature,
    }

    try:
        client.utility.verify_payment_signature(payment_data)
        return True
    except Exception:
        return False


@transaction.atomic

def create_razorpay_refund(
    payment_id,
    refund_amount,
    idempotency_key,
    notes=''
):
    refund_amount = Decimal(str(refund_amount))

    if refund_amount <= 0:
        raise ValueError('Refund amount must be greater than zero.')

    if refund_amount != refund_amount.quantize(Decimal('0.01')):
        raise ValueError(
            'Refund amount cannot have more than two decimal places.'
        )

    if not idempotency_key:
        raise ValueError('Idempotency key is required.')

    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(
            id=payment_id
        )

        refund = Refund.objects.filter(
            idempotency_key=idempotency_key
        ).first()

        if refund:
            if refund.payment_id != payment.id:
                raise ValueError('Idempotency key belongs to another payment.')

            if refund.amount != refund_amount or refund.notes != notes:
                raise ValueError('Retry must use the original amount and notes.')

            if refund.gateway_refund_id:
                return refund

        else:
            if payment.status not in ['SUCCESS', 'PARTIALLY_REFUNDED']:
                raise ValueError('Only successful payments can be refunded.')

            if not payment.transaction_id:
                raise ValueError('Payment transaction ID is missing.')

            existing_refunds = Refund.objects.filter(
                payment=payment,
                status__in=['PENDING', 'PROCESSED']
            )

            already_refunded = sum(
                (item.amount for item in existing_refunds),
                Decimal('0.00')
            )

            if refund_amount > payment.amount - already_refunded:
                raise ValueError(
                    'Refund amount exceeds the remaining refundable amount.'
                )

            refund = Refund.objects.create(
                payment=payment,
                amount=refund_amount,
                idempotency_key=idempotency_key,
                status='PENDING',
                notes=notes,
            )

    client = get_razorpay_client()

    refund_response = client.payment.refund(
        payment.transaction_id,
        {
            'amount': int(refund.amount * Decimal('100')),
            'notes': {
                'reason': refund.notes,
                'order_number': payment.order.order_number,
            }
        },
        headers={
            'X-Refund-Idempotency': str(refund.idempotency_key)
        }
    )

    refund.gateway_refund_id = refund_response.get('id')
    refund.gateway_response = refund_response

    refund.save(
        update_fields=[
            'gateway_refund_id',
            'gateway_response',
            'updated_at'
        ]
    )

    return refund
