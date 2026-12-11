
from django.shortcuts import render, get_object_or_404
from django.db.models import Q

from .models import Product, Category


def home(request):
    categories = Category.objects.filter(
        is_active=True,
        parent__isnull=True
    )

    featured_products = Product.objects.filter(
        is_active=True,
        is_featured=True
    ).select_related(
        'category', 'brand'
    ).prefetch_related('images')[:8]

    context = {
        'categories': categories,
        'featured_products': featured_products,
    }

    return render(request, 'pages/home.html', context)


def product_list(request):
    products = Product.objects.filter(
        is_active=True
    ).select_related(
        'category', 'brand'
    ).prefetch_related('images')

    categories = Category.objects.filter(is_active=True)

    # Search
    search_query = request.GET.get('q', '').strip()

    if search_query:
        products = products.filter(
            Q(name__icontains=search_query) |
            Q(description__icontains=search_query) |
            Q(sku__icontains=search_query) |
            Q(brand__name__icontains=search_query)
        )

    # Category filter
    selected_category = request.GET.get('category', '').strip()

    if selected_category:
        products = products.filter(
            category__slug=selected_category
        )

    # Sorting
    sort_by = request.GET.get('sort', 'newest')

    if sort_by == 'price_low':
        products = products.order_by('price')

    elif sort_by == 'price_high':
        products = products.order_by('-price')

    elif sort_by == 'name':
        products = products.order_by('name')

    else:
        products = products.order_by('-created_at')

    context = {
        'products': products,
        'categories': categories,
        'search_query': search_query,
        'selected_category': selected_category,
        'sort_by': sort_by,
    }

    return render(request, 'pages/product_list.html', context)


def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.select_related(
            'category', 'brand'
        ).prefetch_related('images'),
        slug=slug,
        is_active=True
    )

    context = {
        'product': product,
        'product_images': product.images.all(),
    }

    return render(request, 'pages/product_detail.html', context)
