from django.urls import path

from . import views

urlpatterns = [
    path("booking/", views.booking_page, name="booking"),
    path("my-bookings/<int:booking_id>/", views.booking_detail, name="booking_detail"),
    path("booking/<int:booking_id>/cancel/", views.cancel_booking, name="cancel_booking"),
    path("my-bookings/", views.my_bookings, name="my_bookings"),
]
