from django.contrib import admin

from .models import PaymentTransaction


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "booking",
        "amount",
        "payment_method",
        "status",
        "transaction_id",
        "verified_by",
        "verified_at",
        "created_at",
    )
    list_filter = ("status", "payment_method", "booking__booking_source", "created_at")
    search_fields = (
        "booking__booking_code",
        "booking__user__username",
        "transaction_id",
        "refund_reference",
    )
    readonly_fields = (
        "verified_by",
        "verified_at",
        "recorded_by",
        "refund_reference",
        "refunded_amount",
        "refunded_by",
        "refunded_at",
        "created_at",
    )
