from django.core.exceptions import ValidationError
from django.db import models

from bookings.models import Booking


class PaymentTransaction(models.Model):
    PAYMENT_METHOD_CHOICES = [
        ("cash", "Cash"),
        ("upi", "UPI"),
        ("card", "Card"),
        ("bank_transfer", "Bank Transfer"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("pending", "Pending"),
        ("successful", "Successful"),
        ("failed", "Failed"),
        ("refunded", "Refunded"),
    ]

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES, default="cash")
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default="pending")
    transaction_id = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def _refund_status_is_unconfirmed(self):
        if self.status != "refunded":
            return False
        if not self.pk or self._state.adding:
            return True
        current_status = (
            type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
        )
        return current_status != "refunded"

    def clean(self):
        super().clean()
        if self._refund_status_is_unconfirmed():
            raise ValidationError(
                {
                    "status": (
                        "Refund status cannot be set until a gateway-confirmed "
                        "refund workflow is configured."
                    )
                }
            )

    def save(self, *args, **kwargs):
        if self._refund_status_is_unconfirmed():
            raise ValidationError(
                {
                    "status": (
                        "Refund status cannot be set until a gateway-confirmed "
                        "refund workflow is configured."
                    )
                }
            )
        super().save(*args, **kwargs)

    def mark_refunded(self, *, refund_transaction_id="", reason=""):
        raise ValidationError(
            "Refund status cannot be changed until a gateway-confirmed refund workflow is configured."
        )

    def __str__(self):
        return f"{self.booking.booking_code} - {self.amount}"
