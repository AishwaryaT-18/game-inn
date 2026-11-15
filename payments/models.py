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

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES, default="cash")
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default="pending")
    transaction_id = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def mark_refunded(self, *, refund_transaction_id="", reason=""):
        self.status = "refunded"
        if refund_transaction_id:
            self.transaction_id = refund_transaction_id
        if reason:
            self.notes = reason
        self.save(update_fields=["status", "transaction_id", "notes"])

    def __str__(self):
        return f"{self.booking.booking_code} - {self.amount}"
