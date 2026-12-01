from django.urls import path

from . import views


urlpatterns = [
    path(
        "booking/<int:booking_id>/pay/upi/",
        views.submit_upi_payment,
        name="submit_upi_payment",
    ),
    path(
        "dashboard/payments/<int:payment_id>/verify/",
        views.verify_upi_payment,
        name="verify_upi_payment",
    ),
    path(
        "dashboard/payments/<int:payment_id>/refund/",
        views.confirm_manual_refund,
        name="confirm_manual_refund",
    ),
    path(
        "dashboard/bookings/<int:booking_id>/payments/add/",
        views.record_offline_payment,
        name="record_offline_payment",
    ),
]
