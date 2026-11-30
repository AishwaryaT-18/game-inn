from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/", views.dashboard_overview, name="dashboard"),
    path("dashboard/bookings/", views.dashboard_bookings, name="dashboard_bookings"),
    path("dashboard/games/", views.dashboard_games, name="dashboard_games"),
    path("dashboard/payments/", views.dashboard_payments, name="dashboard_payments"),
    path(
        "dashboard/business-settings/",
        views.dashboard_business_settings,
        name="dashboard_business_settings",
    ),
]
