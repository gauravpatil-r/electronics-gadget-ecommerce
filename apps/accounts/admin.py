
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User, CustomerProfile, Address


@admin.register(User)
class CustomUserAdmin(UserAdmin):

    list_display = (
        'username',
        'email',
        'first_name',
        'last_name',
        'is_staff',
        'is_active',
    )

    list_filter = (
        'is_staff',
        'is_active',
        'is_superuser',
    )

    search_fields = (
        'username',
        'email',
        'first_name',
        'last_name',
    )


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):

    list_display = (
        'user',
        'phone_number',
        'created_at',
    )

    search_fields = (
        'user__username',
        'user__email',
        'phone_number',
    )


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):

    list_display = (
        'full_name',
        'user',
        'city',
        'state',
        'address_type',
        'is_default',
    )

    list_filter = (
        'address_type',
        'is_default',
        'state',
        'country',
    )

    search_fields = (
        'full_name',
        'phone_number',
        'city',
        'user__username',
    )
