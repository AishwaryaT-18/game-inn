from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "booking_code",
        "user",
        "created_by",
        "game",
        "booking_date",
        "start_time",
        "booking_source",
        "status",
        "payment_status",
    )
    list_filter = (
        "status",
        "payment_status",
        "booking_source",
        "booking_date",
    )
    search_fields = ("booking_code", "user__username", "user__email", "game__name")
    readonly_fields = (
        "submission_key",
        "created_by",
        "total_price",
        "created_at",
        "updated_at",
        "cancelled_by",
        "cancelled_at",
    )
