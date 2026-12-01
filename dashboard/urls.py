from django.urls import path

from bookings.views import create_offline_booking, manage_booking_session

from . import views

urlpatterns = [
    path("dashboard/", views.dashboard_overview, name="dashboard"),
    path("dashboard/bookings/", views.dashboard_bookings, name="dashboard_bookings"),
    path(
        "dashboard/availability/",
        views.dashboard_availability,
        name="dashboard_availability",
    ),
    path(
        "dashboard/bookings/offline/new/",
        create_offline_booking,
        name="create_offline_booking",
    ),
    path(
        "dashboard/bookings/<int:booking_id>/session/",
        manage_booking_session,
        name="manage_booking_session",
    ),
    path("dashboard/games/", views.dashboard_games, name="dashboard_games"),
    path("dashboard/payments/", views.dashboard_payments, name="dashboard_payments"),
    path(
        "dashboard/business-settings/",
        views.dashboard_business_settings,
        name="dashboard_business_settings",
    ),
]
