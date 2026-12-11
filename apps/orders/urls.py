
from django.urls import path
from . import views

app_name = 'orders'

urlpatterns = [
    path(
        'checkout/',
        views.checkout_view,
        name='checkout'
    ),

    path(
        'place-order/',
        views.place_order,
        name='place_order'
    ),

    path(
        'address/add/',
        views.add_address,
        name='add_address'
    ),

    path(
        'history/',
        views.order_history,
        name='order_history'
    ),

    path(
        'detail/<str:order_number>/',
        views.order_detail,
        name='order_detail'
    ),

    path(
    'cancel/<str:order_number>/',
    views.cancel_order,
    name='cancel_order'
    ),
]
