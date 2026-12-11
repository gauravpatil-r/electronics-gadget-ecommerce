
from django.urls import path

from . import views


app_name = 'payments'

urlpatterns = [
    path(
        'create/<int:payment_id>/',
        views.create_payment_order,
        name='create_payment_order',
    ),
    path(
        'verify/<int:payment_id>/',
        views.verify_payment,
        name='verify_payment',
    ),
    path(
        'webhook/razorpay/',
        views.razorpay_webhook,
        name='razorpay_webhook'
    ),
    path(
        'refund/<int:payment_id>/',
        views.process_refund,
        name='process_refund'
    ),
    path(
        'refund/form/<int:payment_id>/',
        views.refund_form,
        name='refund_form',
    ),
]
