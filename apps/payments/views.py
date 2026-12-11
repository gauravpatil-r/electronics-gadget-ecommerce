import hashlib
import hmac
import json

from decimal import Decimal

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import Payment, WebhookEvent, Refund
from django.contrib.admin.views.decorators import staff_member_required
from .services import create_razorpay_refund
from .services import (
    create_razorpay_order,
    get_razorpay_client,
    verify_razorpay_signature,
)
from django.shortcuts import render

@login_required
@require_POST
def create_payment_order(request, payment_id):
    """
    Create a Razorpay order for a pending payment.
    """

    payment = get_object_or_404(
        Payment.objects.select_related('order'),
        id=payment_id,
        order__user=request.user,
    )

    if payment.status != 'PENDING':
        return JsonResponse(
            {'error': 'This payment is not pending.'},
            status=400,
        )

    try:
        # Reuse an existing Razorpay order if one was already created.
        if payment.gateway_order_id:
            gateway_order_id = payment.gateway_order_id
        else:
            razorpay_order = create_razorpay_order(payment)
            gateway_order_id = razorpay_order['id']

        return JsonResponse({
            'success': True,
            'key_id': settings.RAZORPAY_KEY_ID,
            'gateway_order_id': gateway_order_id,
            'amount': int(payment.amount * Decimal('100')),
            'currency': 'INR',
            'payment_id': payment.id,
            'order_number': payment.order.order_number,
        })

    except Exception:
        return JsonResponse(
            {'error': 'Unable to create the payment order. Please try again.'},
            status=500,
        )



@login_required
@require_POST
def verify_payment(request, payment_id):
    """
    Verify Razorpay signature and gateway payment details.
    """

    payment = get_object_or_404(
        Payment.objects.select_related('order'),
        id=payment_id,
        order__user=request.user,
    )

    razorpay_order_id = request.POST.get('razorpay_order_id')
    razorpay_payment_id = request.POST.get('razorpay_payment_id')
    razorpay_signature = request.POST.get('razorpay_signature')

    # 1. Validate required information.
    if not all([
        razorpay_order_id,
        razorpay_payment_id,
        razorpay_signature,
    ]):
        return JsonResponse(
            {'error': 'Missing payment verification details.'},
            status=400,
        )

    # 2. Validate Razorpay order ID.
    if not payment.gateway_order_id:
        return JsonResponse(
            {'error': 'No Razorpay order is associated with this payment.'},
            status=400,
        )

    if razorpay_order_id != payment.gateway_order_id:
        return JsonResponse(
            {'error': 'Razorpay order ID does not match.'},
            status=400,
        )

    # 3. Handle repeated successful callbacks.
    if payment.status == 'SUCCESS':
        if payment.transaction_id == razorpay_payment_id:
            return JsonResponse({
                'success': True,
                'message': 'Payment has already been verified.',
                'order_number': payment.order.order_number,
            })

        return JsonResponse(
            {'error': 'This payment has already been completed.'},
            status=400,
        )

    if payment.status != 'PENDING':
        return JsonResponse(
            {'error': 'This payment cannot be verified.'},
            status=400,
        )

    # 4. Verify Razorpay signature.
    if not verify_razorpay_signature(
        razorpay_order_id,
        razorpay_payment_id,
        razorpay_signature,
    ):
        return JsonResponse(
            {'error': 'Payment signature verification failed.'},
            status=400,
        )

    try:
        client = get_razorpay_client()

        # 5. Fetch payment details directly from Razorpay.
        gateway_payment = client.payment.fetch(
            razorpay_payment_id
        )

        expected_amount = int(
            payment.amount * Decimal('100')
        )

        if gateway_payment.get('order_id') != payment.gateway_order_id:
            return JsonResponse(
                {'error': 'Gateway order verification failed.'},
                status=400,
            )

        if gateway_payment.get('amount') != expected_amount:
            return JsonResponse(
                {'error': 'Payment amount does not match the order.'},
                status=400,
            )

        if gateway_payment.get('currency') != 'INR':
            return JsonResponse(
                {'error': 'Invalid payment currency.'},
                status=400,
            )

        if gateway_payment.get('status') != 'captured':
            return JsonResponse(
                {'error': 'Payment has not been captured yet.'},
                status=400,
            )

        # 6. Update payment and order safely.
        with transaction.atomic():

            locked_payment = Payment.objects.select_for_update().get(
                id=payment.id
            )

            # Handle duplicate callbacks.
            if locked_payment.status == 'SUCCESS':
                if locked_payment.transaction_id == razorpay_payment_id:
                    return JsonResponse({
                        'success': True,
                        'message': 'Payment has already been verified.',
                        'order_number': locked_payment.order.order_number,
                    })

                return JsonResponse(
                    {'error': 'This payment has already been completed.'},
                    status=400,
                )

            if locked_payment.status != 'PENDING':
                return JsonResponse(
                    {'error': 'This payment cannot be verified.'},
                    status=400,
                )

            # Lock the related order.
            locked_order = Order.objects.select_for_update().get(
                id=locked_payment.order_id
            )

            # 7. Verify payment amount against original order total.
            if locked_payment.amount != locked_order.total_amount:
                return JsonResponse(
                    {'error': 'Payment amount does not match the order total.'},
                    status=400,
                )

            # 8. Only pending orders can be confirmed.
            if locked_order.status != 'PENDING':
                return JsonResponse(
                    {
                        'error': (
                            'Order is no longer eligible for '
                            'payment confirmation.'
                        )
                    },
                    status=400,
                )

            # 9. Mark payment successful.
            locked_payment.transaction_id = razorpay_payment_id
            locked_payment.status = 'SUCCESS'
            locked_payment.gateway_response = dict(gateway_payment)

            locked_payment.save(
                update_fields=[
                    'transaction_id',
                    'status',
                    'gateway_response',
                    'updated_at',
                ]
            )

            # 10. Confirm order.
            locked_order.status = 'CONFIRMED'

            locked_order.save(
                update_fields=[
                    'status',
                    'updated_at',
                ]
            )

        return JsonResponse({
            'success': True,
            'message': 'Payment verified successfully.',
            'order_number': payment.order.order_number,
        })

    except Exception:
        return JsonResponse(
            {
                'error': (
                    'Unable to verify payment with Razorpay. '
                    'Please try again.'
                )
            },
            status=500,
        )





@csrf_exempt
@require_POST
def razorpay_webhook(request):
    webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET

    if not webhook_secret:
        return JsonResponse(
            {'error': 'Webhook secret is not configured.'},
            status=500
        )

    # 1. Verify webhook signature.
    received_signature = request.headers.get(
        'X-Razorpay-Signature', ''
    )

    expected_signature = hmac.new(
        webhook_secret.encode('utf-8'),
        request.body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(
        expected_signature,
        received_signature
    ):
        return JsonResponse(
            {'error': 'Invalid webhook signature.'},
            status=400
        )

    # 2. Parse JSON.
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {'error': 'Invalid JSON payload.'},
            status=400
        )

    event = payload.get('event')
    event_id = request.headers.get('X-Razorpay-Event-Id')

    if not event_id:
        return JsonResponse(
            {'error': 'Missing webhook event ID.'},
            status=400
        )

    # 3. Process supported events.
    
    supported_events = [
        'payment.captured',
        'payment.failed',
        'refund.created',
        'refund.processed',
        'refund.failed',
    ]

    if event not in supported_events:
        try:
            with transaction.atomic():
                webhook_event, created = WebhookEvent.objects.get_or_create(
                    event_id=event_id,
                    defaults={'event_type': event or 'unknown'}
                )

                if not created:
                    return JsonResponse(
                        {'status': 'Duplicate event ignored.'},
                        status=200
                    )

            return JsonResponse(
                {'status': 'Unsupported event recorded and ignored.'},
                status=200
            )

        except Exception:
            return JsonResponse(
                {'error': 'Webhook processing failed.'},
                status=500
            )

        # 4. Handle refund events separately.
    if event in [
        'refund.created',
        'refund.processed',
        'refund.failed'
    ]:
        refund_entity = (
            payload.get('payload', {})
            .get('refund', {})
            .get('entity', {})
        )

        return process_refund_webhook(
            event=event,
            event_id=event_id,
            refund_entity=refund_entity,
            payload=payload
        )
    

    # 4. Extract payment information.
    payment_entity = (
        payload.get('payload', {})
        .get('payment', {})
        .get('entity', {})
    )

    gateway_order_id = payment_entity.get('order_id')
    gateway_payment_id = payment_entity.get('id')
    gateway_amount = payment_entity.get('amount')
    gateway_currency = payment_entity.get('currency')
    gateway_status = payment_entity.get('status')

    if not all([
        gateway_order_id,
        gateway_payment_id,
        gateway_amount is not None,
        gateway_currency,
        gateway_status
    ]):
        return JsonResponse(
            {'error': 'Incomplete payment information.'},
            status=400
        )

    # 5. Validate the gateway status.
    expected_gateway_status = (
        'captured' if event == 'payment.captured' else 'failed'
    )

    if gateway_status != expected_gateway_status:
        return JsonResponse(
            {'error': 'Unexpected payment status.'},
            status=400
        )

    try:
        with transaction.atomic():

            # 6. Lock the payment.
            payment = Payment.objects.select_for_update().get(
                gateway_order_id=gateway_order_id
            )

            expected_amount = int(
                payment.amount * Decimal('100')
            )

            if (
                gateway_amount != expected_amount
                or gateway_currency != 'INR'
            ):
                return JsonResponse(
                    {'error': 'Payment amount or currency mismatch.'},
                    status=400
                )

            # 7. Record the webhook event only once.
            webhook_event, created = WebhookEvent.objects.get_or_create(
                event_id=event_id,
                defaults={'event_type': event}
            )

            if not created:
                return JsonResponse(
                    {'status': 'Duplicate event ignored.'},
                    status=200
                )

            # 8. Handle failed payment attempts.
            if event == 'payment.failed':

                if payment.status == 'SUCCESS':
                    return JsonResponse(
                        {'status': 'Payment already successful. Failure ignored.'},
                        status=200
                    )

                if payment.status == 'PENDING':
                    # Keep payment PENDING so the customer can retry.
                    payment.gateway_response = payload

                    payment.save(update_fields=[
                        'gateway_response',
                        'updated_at'
                    ])

                return JsonResponse(
                    {'status': 'Failed payment attempt recorded. Order remains pending.'},
                    status=200
                )

            # 9. Handle captured payments.
            if payment.status == 'SUCCESS':
                return JsonResponse(
                    {'status': 'Payment already processed.'},
                    status=200
                )

            if payment.status != 'PENDING':
                return JsonResponse(
                    {'status': 'Payment is not pending.'},
                    status=200
                )

            payment.status = 'SUCCESS'
            payment.transaction_id = gateway_payment_id
            payment.gateway_response = payload

            payment.save(update_fields=[
                'status',
                'transaction_id',
                'gateway_response',
                'updated_at'
            ])

            # 10. Confirm the order.
            order = payment.order

            if order.status == 'PENDING':
                order.status = 'CONFIRMED'
                order.save(update_fields=[
                    'status',
                    'updated_at'
                ])

        return JsonResponse(
            {'status': 'Payment and webhook event processed successfully.'},
            status=200
        )

    except Payment.DoesNotExist:
        return JsonResponse(
            {'error': 'Payment record not found.'},
            status=404
        )

    except Exception:
        return JsonResponse(
            {'error': 'Webhook processing failed.'},
            status=500
        )


def process_refund_webhook(event, event_id, refund_entity, payload):
    refund_id = refund_entity.get('id')
    gateway_payment_id = refund_entity.get('payment_id')
    gateway_amount = refund_entity.get('amount')
    gateway_status = refund_entity.get('status')

    expected_status = {
        'refund.created': 'pending',
        'refund.processed': 'processed',
        'refund.failed': 'failed',
    }

    if not all([
        refund_id,
        gateway_payment_id,
        gateway_amount is not None,
        gateway_status,
    ]):
        return JsonResponse(
            {'error': 'Incomplete refund information.'},
            status=400
        )

    if gateway_status != expected_status[event]:
        return JsonResponse(
            {'error': 'Unexpected refund status.'},
            status=400
        )

    try:
        # Find the related payment ID first.
        refund_info = Refund.objects.filter(
            gateway_refund_id=refund_id
        ).values('payment_id', 'amount').first()

        if not refund_info:
            # Razorpay can retry this event if our refund record
            # has not been saved yet.
            return JsonResponse(
                {'error': 'Refund record not found. Retry later.'},
                status=404
            )

        with transaction.atomic():

            payment = Payment.objects.select_for_update().get(
                id=refund_info['payment_id']
            )

            refund = Refund.objects.select_for_update().get(
                gateway_refund_id=refund_id,
                payment=payment
            )

            expected_amount = int(
                refund.amount * Decimal('100')
            )

            if (
                int(gateway_amount) != expected_amount
                or payment.transaction_id != gateway_payment_id
            ):
                return JsonResponse(
                    {'error': 'Refund amount or payment mismatch.'},
                    status=400
                )

            # Check for duplicate delivery.
            webhook_event, created = WebhookEvent.objects.get_or_create(
                event_id=event_id,
                defaults={'event_type': event}
            )

            if not created:
                return JsonResponse(
                    {'status': 'Duplicate event ignored.'},
                    status=200
                )

            # Update status without allowing an older event to
            # reverse a successfully processed refund.
            if refund.status != 'PROCESSED':
                if event == 'refund.processed':
                    refund.status = 'PROCESSED'

                elif event == 'refund.failed':
                    refund.status = 'FAILED'

                elif event == 'refund.created':
                    if refund.status == 'PENDING':
                        refund.status = 'PENDING'

                refund.gateway_response = payload
                refund.save(update_fields=[
                    'status',
                    'gateway_response',
                    'updated_at'
                ])

            # Calculate the total amount actually refunded.
            processed_total = sum(
                Refund.objects.filter(
                    payment=payment,
                    status='PROCESSED'
                ).values_list('amount', flat=True),
                Decimal('0.00')
            )

            # Update payment status using processed refunds only.
            if processed_total >= payment.amount:
                new_payment_status = 'REFUNDED'
            elif processed_total > 0:
                new_payment_status = 'PARTIALLY_REFUNDED'
            else:
                new_payment_status = 'SUCCESS'

            if payment.status in [
                'SUCCESS',
                'PARTIALLY_REFUNDED',
                'REFUNDED'
            ]:
                payment.status = new_payment_status
                payment.save(update_fields=[
                    'status',
                    'updated_at'
                ])

        return JsonResponse(
            {'status': 'Refund webhook processed successfully.'},
            status=200
        )

    except (Payment.DoesNotExist, Refund.DoesNotExist):
        return JsonResponse(
            {'error': 'Related payment or refund record not found.'},
            status=404
        )

    except Exception:
        return JsonResponse(
            {'error': 'Refund webhook processing failed.'},
            status=500
        )



import uuid


@login_required
@staff_member_required
def refund_form(request, payment_id):
    payment = get_object_or_404(
        Payment.objects.select_related('order'),
        id=payment_id
    )

    return render(
        request,
        'payments/process_refund.html',
        {'payment': payment}
    )


@staff_member_required
@require_POST
def process_refund(request, payment_id):
    refund_amount = request.POST.get('amount')
    notes = request.POST.get('notes', '').strip()
    idempotency_key = request.POST.get('idempotency_key', '').strip()
    

    if not refund_amount:
        return JsonResponse(
            {'error': 'Refund amount is required.'},
            status=400
        )

    # Generate a key for a new request if one was not supplied.
    if not idempotency_key:
        return JsonResponse({
            'error': 'Idempotency key is required.',
        }, status=400)

    try:
        idempotency_key = str(uuid.UUID(idempotency_key))
    except ValueError:
        return JsonResponse({
            'error': 'Invalid idempotency key.',
        }, status=400)

    try:
        uuid.UUID(idempotency_key)

        refund = create_razorpay_refund(
            payment_id=payment_id,
            refund_amount=refund_amount,
            idempotency_key=idempotency_key,
            notes=notes
        )

        return JsonResponse({
            'success': True,
            'message': 'Refund request submitted successfully.',
            'refund_id': refund.id,
            'gateway_refund_id': refund.gateway_refund_id,
            'idempotency_key': str(refund.idempotency_key),
            'amount': str(refund.amount),
            'status': refund.status,
        })

    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)

    except Exception:
        return JsonResponse({
            'error': 'Unable to process refund. Please retry using the same idempotency key.',
            'idempotency_key': idempotency_key,
        }, status=500)
