from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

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
        ("verification_pending", "Verification Pending"),
        ("successful", "Paid"),
        ("failed", "Failed"),
        ("refund_pending", "Refund Pending"),
        ("refunded", "Refunded"),
        ("partially_refunded", "Partially Refunded"),
    ]

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES, default="cash")
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default="pending")
    transaction_id = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_payment_transactions",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payment_transactions",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    refund_reference = models.CharField(max_length=120, blank=True)
    refunded_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    refunded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processed_payment_refunds",
    )
    refunded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["transaction_id"],
                condition=Q(payment_method="upi") & ~Q(transaction_id=""),
                name="unique_nonempty_upi_transaction_id",
            ),
            models.UniqueConstraint(
                fields=["refund_reference"],
                condition=~Q(refund_reference=""),
                name="unique_nonempty_refund_reference",
            ),
        ]

    def clean(self):
        super().clean()
        if self.amount is not None and self.amount < 0:
            raise ValidationError({"amount": "Payment amount cannot be negative."})
        if self.refunded_amount < 0 or self.refunded_amount > self.amount:
            raise ValidationError(
                {"refunded_amount": "Refund total must be between zero and the payment amount."}
            )
        if self.booking_id and self.amount > self.booking.total_price:
            raise ValidationError(
                {"amount": "Payment amount cannot exceed the server-calculated booking total."}
            )
        if self.payment_method == "upi" and self.transaction_id:
            duplicate = type(self).objects.filter(
                payment_method="upi",
                transaction_id__iexact=self.transaction_id,
            )
            if self.pk:
                duplicate = duplicate.exclude(pk=self.pk)
            if duplicate.exists():
                raise ValidationError(
                    {"transaction_id": "This UPI reference has already been submitted."}
                )
        if self.refund_reference:
            duplicate_refund = type(self).objects.filter(
                refund_reference=self.refund_reference,
            )
            if self.pk:
                duplicate_refund = duplicate_refund.exclude(pk=self.pk)
            if duplicate_refund.exists():
                raise ValidationError(
                    {"refund_reference": "This refund reference has already been recorded."}
                )
        if self.status == "verification_pending" and (
            self.payment_method == "upi" and not self.transaction_id.strip()
        ):
            raise ValidationError(
                {"transaction_id": "Enter the UPI transaction reference."}
            )
        if (
            self.status == "verification_pending"
            and self.booking_id
            and self.amount != self.booking.total_price
        ):
            raise ValidationError(
                {"amount": "Online payment submission must match the booking total."}
            )

    def save(self, *args, **kwargs):
        if self.payment_method == "upi":
            self.transaction_id = self.transaction_id.strip().upper()
        allowed_status_change = getattr(self, "_validated_status_change", False)
        if self.pk and not self._state.adding:
            current_status = type(self).objects.only("status").get(pk=self.pk).status
            if current_status != self.status and not allowed_status_change:
                raise ValidationError(
                    {"status": "Use a validated payment transition to change status."}
                )
        if self.status in {"successful", "refunded", "partially_refunded"}:
            if not allowed_status_change:
                raise ValidationError(
                    {"status": "Payment and refund confirmation requires an authorized workflow."}
                )
        self.full_clean()
        super().save(*args, **kwargs)

    @transaction.atomic
    def mark_paid(self, *, actor):
        if not actor.is_staff:
            raise PermissionDenied("Only authorized staff can verify payments.")
        payment = type(self).objects.select_for_update().get(pk=self.pk)
        if payment.status != "verification_pending" or payment.payment_method != "upi":
            raise ValidationError(
                {"status": "Only submitted UPI payments can be verified."}
            )
        from bookings.services import confirm_paid_booking

        try:
            confirm_paid_booking(payment.booking_id, transaction_record=payment)
        except ValidationError:
            payment.notes = (
                f"{payment.notes}\nManual resolution required: "
                "booking capacity or payment details need review."
            ).strip()
            payment.save(update_fields=["notes"])
            raise

        payment.status = "successful"
        payment.verified_by = actor
        payment.verified_at = timezone.now()
        payment._validated_status_change = True
        try:
            payment.save(
                update_fields=["status", "verified_by", "verified_at", "notes"]
            )
        finally:
            payment._validated_status_change = False
        self.refresh_from_db()
        return self

    @classmethod
    @transaction.atomic
    def record_offline_payment(
        cls,
        *,
        booking,
        amount,
        payment_method,
        actor,
        transaction_id="",
        notes="",
    ):
        if not actor.is_staff:
            raise PermissionDenied("Only authorized staff can record offline payments.")
        if booking.booking_source != "offline":
            raise ValidationError("Offline receipts require an offline booking.")
        locked_booking = Booking.objects.select_for_update().get(pk=booking.pk)
        amount = Decimal(str(amount))
        outstanding = locked_booking.outstanding_amount
        if amount <= 0 or amount > outstanding:
            raise ValidationError(
                {"amount": "Received amount must be greater than zero and no more than outstanding."}
            )
        payment = cls(
            booking=locked_booking,
            amount=amount,
            payment_method=payment_method,
            status="successful",
            transaction_id=(
                transaction_id.strip().upper()
                if payment_method == "upi"
                else transaction_id.strip()
            ),
            notes=notes,
            verified_by=actor,
            verified_at=timezone.now(),
            recorded_by=actor,
        )
        payment._validated_status_change = True
        try:
            payment.save()
        finally:
            payment._validated_status_change = False

        updated_received = locked_booking.total_price - outstanding + amount
        next_status = (
            "paid"
            if updated_received >= locked_booking.total_price
            else "partially_paid"
        )
        locked_booking.transition_payment_to(
            next_status,
            payment_transaction=payment,
        )
        return payment

    @transaction.atomic
    def mark_failed(self, *, actor, reason):
        if not actor.is_staff:
            raise PermissionDenied("Only authorized staff can reject payments.")
        payment = type(self).objects.select_for_update().get(pk=self.pk)
        if payment.status != "verification_pending":
            raise ValidationError(
                {"status": "Only submitted payments can be rejected."}
            )
        payment.booking.transition_payment_to(
            "failed",
            payment_transaction=payment,
        )
        payment.status = "failed"
        payment.notes = f"{payment.notes}\nRejected: {reason}".strip()
        payment._validated_status_change = True
        try:
            payment.save(update_fields=["status", "notes"])
        finally:
            payment._validated_status_change = False
        self.refresh_from_db()
        return self

    @transaction.atomic
    def request_refund(self, *, reason):
        payment = type(self).objects.select_for_update().get(pk=self.pk)
        if payment.status != "successful":
            raise ValidationError("Only a paid transaction can enter refund pending.")
        if payment.booking.status != "cancelled":
            raise ValidationError("Refunds can only be requested for cancelled bookings.")
        payment.status = "refund_pending"
        payment.notes = f"{payment.notes}\nRefund pending: {reason}".strip()
        payment._validated_status_change = True
        try:
            payment.save(update_fields=["status", "notes"])
        finally:
            payment._validated_status_change = False
        self.refresh_from_db()
        return self

    @transaction.atomic
    def mark_refunded(self, *, actor, refund_reference, reason, refund_amount):
        if not actor.is_staff:
            raise PermissionDenied("Only authorized staff can confirm a manual refund.")
        if not refund_reference.strip() or not reason.strip():
            raise ValidationError(
                "A refund reference and explanation are required to record a completed refund."
            )
        payment = type(self).objects.select_for_update().get(pk=self.pk)
        if payment.status not in {"refund_pending", "partially_refunded"}:
            raise ValidationError("Only a pending refund can be processed.")
        refund_reference = refund_reference.strip()
        if refund_reference == payment.refund_reference:
            raise ValidationError("Each refund must have a distinct transaction reference.")
        refund_amount = Decimal(str(refund_amount))
        if refund_amount <= 0 or (
            payment.refunded_amount + refund_amount > payment.amount
        ):
            raise ValidationError(
                "Refund amount must be positive and cannot exceed the unrefunded payment amount."
            )
        payment.refunded_amount += refund_amount
        payment.status = (
            "refunded"
            if payment.refunded_amount == payment.amount
            else "partially_refunded"
        )
        payment.refund_reference = refund_reference
        payment.refunded_by = actor
        payment.refunded_at = timezone.now()
        payment.notes = f"{payment.notes}\nRefund confirmed: {reason}".strip()
        payment._validated_status_change = True
        try:
            payment.save(
                update_fields=[
                    "status",
                    "refund_reference",
                    "refunded_amount",
                    "refunded_by",
                    "refunded_at",
                    "notes",
                ]
            )
        finally:
            payment._validated_status_change = False
        refunds = type(self).objects.filter(
            booking_id=payment.booking_id,
            status__in=("refund_pending", "partially_refunded", "refunded"),
        )
        totals = refunds.aggregate(
            refund_total=Sum("refunded_amount"),
            received_total=Sum("amount"),
        )
        refund_total = totals["refund_total"] or Decimal("0.00")
        received_total = totals["received_total"] or Decimal("0.00")
        unresolved = (
            refunds.filter(status="refund_pending").exists()
            or refunds.filter(
                status="partially_refunded",
                refunded_amount__lt=F("amount"),
            ).exists()
        )
        if unresolved:
            next_booking_payment_status = (
                "partially_refunded" if refund_total else "refund_pending"
            )
        else:
            next_booking_payment_status = (
                "refunded"
                if refund_total >= received_total
                else "partially_refunded"
            )
        payment.booking.transition_payment_to(
            next_booking_payment_status,
            payment_transaction=payment,
        )
        self.refresh_from_db()
        return self

    def __str__(self):
        return f"{self.booking.booking_code} - {self.amount}"
