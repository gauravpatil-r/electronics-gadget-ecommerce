
from django.contrib import admin

from .models import Category, Brand, Product, ProductImage


class ProductImageInline(admin.TabularInline):

    model = ProductImage
    extra = 1


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):

    list_display = (
        'name',
        'slug',
        'parent',
        'is_active',
        'created_at',
    )

    list_filter = ('is_active',)

    search_fields = ('name', 'slug')


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):

    list_display = (
        'name',
        'slug',
        'is_active',
        'created_at',
    )

    list_filter = ('is_active',)

    search_fields = ('name', 'slug')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):

    list_display = (
        'name',
        'sku',
        'category',
        'brand',
        'price',
        'is_active',
        'is_featured',
    )

    list_filter = (
        'category',
        'brand',
        'is_active',
        'is_featured',
    )

    search_fields = (
        'name',
        'sku',
        'description',
    )

    prepopulated_fields = {
        'slug': ('name',)
    }

    inlines = [ProductImageInline]


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):

    list_display = (
        'product',
        'is_primary',
        'sort_order',
        'created_at',
    )

    list_filter = ('is_primary',)

    search_fields = ('product__name',)
