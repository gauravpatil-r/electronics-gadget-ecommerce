
import uuid
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import (
    render,
    redirect,
    get_object_or_404,
)
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Address
from apps.accounts.forms import AddressForm
from apps.cart.models import Cart
from apps.inventory.models import Stock
from apps.payments.models import Payment

from .models import Order, OrderItem
from .services import cancel_unpaid_order

@login_required
def checkout_view(request):
    cart = get_object_or_404(Cart, user=request.user)
    cart_items = list(cart.items.select_related('product'))

    if not cart_items:
        messages.warning(request, 'Your cart is empty.')
        return redirect('cart:cart_detail')

    addresses = Address.objects.filter(
        user=request.user
    ).order_by('-is_default', '-created_at')

    subtotal = sum(
        (item.product.price * item.quantity for item in cart_items),
        Decimal('0.00')
    )

    shipping_charge = Decimal('0.00')
    total_amount = subtotal + shipping_charge

    context = {
        'cart_items': cart_items,
        'addresses': addresses,
        'subtotal': subtotal,
        'shipping_charge': shipping_charge,
        'total_amount': total_amount,
    }

    return render(request, 'orders/checkout.html', context)


@login_required
@require_POST
def place_order(request):

    payment_method = request.POST.get('payment_method')

    # Validate payment method
    if payment_method not in ['COD', 'RAZORPAY']:
        messages.error(request, 'Please select a valid payment method.')
        return redirect('orders:checkout')

    address_id = request.POST.get('address_id')

    address = get_object_or_404(
        Address,
        id=address_id,
        user=request.user
    )

    try:
        with transaction.atomic():

            # Get customer cart
            cart = Cart.objects.select_for_update().get(
                user=request.user
            )

            cart_items = list(
                cart.items.select_related('product')
            )

            if not cart_items:
                messages.error(request, 'Your cart is empty.')
                return redirect('cart:cart_detail')

            # Validate products and stock
            stock_records = {}

            for item in cart_items:

                if not item.product.is_active:
                    messages.error(
                        request,
                        f'{item.product.name} is no longer available.'
                    )
                    return redirect('cart:cart_detail')

                stock = Stock.objects.select_for_update().filter(
                    product=item.product
                ).first()

                if stock is None:
                    messages.error(
                        request,
                        f'{item.product.name} is out of stock.'
                    )
                    return redirect('cart:cart_detail')

                if item.quantity > stock.available_quantity:
                    messages.error(
                        request,
                        f'Insufficient stock for {item.product.name}. '
                        f'Available quantity: {stock.available_quantity}.'
                    )
                    return redirect('cart:cart_detail')

                stock_records[item.product_id] = stock

            # Calculate totals
            subtotal = sum(
                (
                    item.product.price * item.quantity
                    for item in cart_items
                ),
                Decimal('0.00')
            )

            shipping_charge = Decimal('0.00')
            discount_amount = Decimal('0.00')

            total_amount = (
                subtotal + shipping_charge - discount_amount
            )

            # Save shipping address snapshot
            address_snapshot = {
                'full_name': address.full_name,
                'phone_number': address.phone_number,
                'address_line1': address.address_line1,
                'address_line2': address.address_line2,
                'city': address.city,
                'state': address.state,
                'postal_code': address.postal_code,
                'country': address.country,
            }

            # Generate unique order number
            order_number = (
                f"EG-{timezone.now():%Y%m%d}-"
                f"{uuid.uuid4().hex[:8].upper()}"
            )

            # Create order
            order = Order.objects.create(
                user=request.user,
                order_number=order_number,
                shipping_address=address,
                shipping_address_snapshot=address_snapshot,
                subtotal=subtotal,
                shipping_charge=shipping_charge,
                discount_amount=discount_amount,
                total_amount=total_amount,
                status='PENDING',
            )

            # Create order items and reserve stock
            for item in cart_items:

                line_total = (
                    item.product.price * item.quantity
                )

                OrderItem.objects.create(
                    order=order,
                    product=item.product,
                    product_name=item.product.name,
                    product_sku=item.product.sku,
                    unit_price=item.product.price,
                    quantity=item.quantity,
                    line_total=line_total,
                )

                stock = stock_records[item.product_id]
                stock.reserved_quantity += item.quantity

                stock.save(
                    update_fields=[
                        'reserved_quantity',
                        'updated_at',
                    ]
                )

            # Create payment record
            Payment.objects.create(
                order=order,
                payment_method=payment_method,
                amount=order.total_amount,
                status='PENDING',
            )

            # Clear cart after order creation
            cart.items.all().delete()

    except Cart.DoesNotExist:
        messages.error(
            request,
            'Your shopping cart was not found.'
        )
        return redirect('cart:cart_detail')

    # Redirect according to selected payment method
    if payment_method == 'COD':
        messages.success(
            request,
            f'Order {order.order_number} placed successfully!'
        )
    else:
        messages.info(
            request,
            'Your order has been created. Complete your online payment to confirm it.'
        )

    return redirect(
        'orders:order_detail',
        order_number=order.order_number
    )



@login_required
def add_address(request):

    if request.method == 'POST':

        form = AddressForm(request.POST)

        if form.is_valid():

            address = form.save(commit=False)
            address.user = request.user

            with transaction.atomic():

                if address.is_default:
                    Address.objects.filter(
                        user=request.user,
                        is_default=True
                    ).update(is_default=False)

                address.save()

            messages.success(
                request,
                'Shipping address added successfully.'
            )

            return redirect('orders:checkout')

        messages.error(
            request,
            'Please correct the errors in your address.'
        )

    else:
        form = AddressForm()

    return render(
        request,
        'orders/add_address.html',
        {'form': form}
    )



@login_required
def order_history(request):

    orders = Order.objects.filter(
        user=request.user
    ).order_by('-created_at')

    return render(
        request,
        'orders/order_history.html',
        {'orders': orders}
    )


@login_required
def order_detail(request, order_number):

    order = get_object_or_404(
        Order.objects.prefetch_related('items'),
        order_number=order_number,
        user=request.user
    )

    payments = Payment.objects.filter(order=order)

    return render(
        request,
        'orders/order_detail.html',
        {
            'order': order,
            'payments': payments,
        }
    )


@login_required
@require_POST
def cancel_order(request, order_number):
    order = get_object_or_404(
        Order,
        order_number=order_number,
        user=request.user
    )

    try:
        cancelled = cancel_unpaid_order(order.id)

        if cancelled:
            messages.success(
                request,
                'Your unpaid order has been cancelled successfully.'
            )
        else:
            messages.error(
                request,
                'This order cannot be cancelled. It may already be paid or processed.'
            )

    except ValueError as error:
        messages.error(request, str(error))

    return redirect('orders:order_detail', order_number=order_number)