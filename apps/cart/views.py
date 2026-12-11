
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalog.models import Product
from apps.inventory.models import Stock

from .models import Cart, CartItem


@login_required
def cart_detail(request):

    cart, created = Cart.objects.get_or_create(
        user=request.user
    )

    items = cart.items.select_related(
        'product',
        'product__brand'
    ).prefetch_related('product__images')

    cart_items = []
    subtotal = Decimal('0.00')

    for item in items:
        line_total = item.product.price * item.quantity
        subtotal += line_total

        cart_items.append({
            'item': item,
            'line_total': line_total,
        })

    context = {
        'cart_items': cart_items,
        'subtotal': subtotal,
    }

    return render(request, 'cart/cart_detail.html', context)


@login_required
@require_POST
def add_to_cart(request, product_id):

    quantity = request.POST.get('quantity', '1')

    try:
        quantity = int(quantity)
        if quantity < 1:
            raise ValueError
    except (ValueError, TypeError):
        messages.error(request, 'Please enter a valid quantity.')
        return redirect('catalog:product_list')

    product = get_object_or_404(
        Product,
        id=product_id,
        is_active=True
    )

    with transaction.atomic():

        stock = Stock.objects.select_for_update().filter(
            product=product
        ).first()

        if stock is None:
            messages.error(request, 'This product is currently out of stock.')
            return redirect('catalog:product_detail', slug=product.slug)

        cart, created = Cart.objects.get_or_create(
            user=request.user
        )

        cart_item = CartItem.objects.filter(
            cart=cart,
            product=product
        ).first()

        current_quantity = (
            cart_item.quantity if cart_item else 0
        )

        new_quantity = current_quantity + quantity

        if new_quantity > stock.available_quantity:
            messages.error(
                request,
                f'Only {stock.available_quantity} units are currently available.'
            )
            return redirect('catalog:product_detail', slug=product.slug)

        if cart_item:
            cart_item.quantity = new_quantity
            cart_item.save(update_fields=['quantity', 'updated_at'])
        else:
            CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=quantity
            )

    messages.success(request, 'Product added to your cart!')
    return redirect('cart:cart_detail')


@login_required
@require_POST
def update_cart_item(request, item_id):

    try:
        quantity = int(request.POST.get('quantity', '1'))
        if quantity < 1:
            raise ValueError
    except (ValueError, TypeError):
        messages.error(request, 'Invalid quantity.')
        return redirect('cart:cart_detail')

    with transaction.atomic():

        cart = get_object_or_404(
            Cart,
            user=request.user
        )

        item = get_object_or_404(
            CartItem.objects.select_related('product'),
            id=item_id,
            cart=cart
        )

        stock = Stock.objects.select_for_update().filter(
            product=item.product
        ).first()

        if stock is None or quantity > stock.available_quantity:
            available = stock.available_quantity if stock else 0

            messages.error(
                request,
                f'Only {available} units are available.'
            )
            return redirect('cart:cart_detail')

        item.quantity = quantity
        item.save(update_fields=['quantity', 'updated_at'])

    messages.success(request, 'Cart quantity updated.')
    return redirect('cart:cart_detail')


@login_required
@require_POST
def remove_cart_item(request, item_id):

    cart = get_object_or_404(
        Cart,
        user=request.user
    )

    item = get_object_or_404(
        CartItem,
        id=item_id,
        cart=cart
    )

    item.delete()

    messages.success(request, 'Product removed from your cart.')
    return redirect('cart:cart_detail')
