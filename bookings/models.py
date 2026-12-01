import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from games.models import Game


User = get_user_model()


class Booking(models.Model):
    STATUS_CHOICES = [
        ("pending_payment", "Pending Payment"),
        ("pending", "Pending Payment"),
        ("confirmed", "Confirmed"),
        ("in_progress", "In Progress"),
        ("checked_in", "In Progress"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
        ("expired", "Expired"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("pending", "Pending"),
        ("verification_pending", "Awaiting Verification"),
        ("failed", "Failed"),
        ("refund_pending", "Refund Pending"),
        ("unpaid", "Pending"),
        ("partially_paid", "Partially Paid"),
        ("partial", "Partially Paid (legacy)"),
        ("paid", "Paid"),
        ("refunded", "Refunded"),
        ("partially_refunded", "Partially Refunded"),
    ]
    SOURCE_CHOICES = [
        ("online", "Online"),
        ("offline", "Booked at Game Inn"),
    ]
    ACTIVE_STATUSES = ["pending_payment", "pending", "confirmed", "in_progress", "checked_in"]
    CAPACITY_STATUSES = ["confirmed", "in_progress", "checked_in"]
    CAPACITY_PAYMENT_STATUSES = ["paid", "refund_pending", "partially_refunded"]
    TRANSITIONS = {
        "pending_payment": {"confirmed", "cancelled", "expired"},
        "pending": {"confirmed", "cancelled", "expired"},
        "confirmed": {"in_progress", "completed", "cancelled"},
        "in_progress": {"completed"},
        "checked_in": {"completed"},
    }
    PAYMENT_TRANSITIONS = {
        "pending": {"verification_pending", "partially_paid", "paid", "failed"},
        "unpaid": {"verification_pending", "partially_paid", "paid", "failed"},
        "partially_paid": {"paid", "failed", "refund_pending"},
        "partial": {"paid", "failed", "refund_pending"},
        "verification_pending": {"paid", "failed"},
        "failed": {"verification_pending"},
        "paid": {"refund_pending", "partially_refunded", "refunded"},
        "refund_pending": {"partially_refunded", "refunded"},
        "partially_refunded": {"refund_pending", "refunded"},
    }

    booking_code = models.CharField(max_length=20, unique=True)
    submission_key = models.CharField(max_length=64, blank=True)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="bookings")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_bookings",
    )
    game = models.ForeignKey(Game, on_delete=models.PROTECT, related_name="bookings")
    booking_source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="online")
    booking_date = models.DateField()
    start_time = models.TimeField()
    duration_hours = models.DecimalField(max_digits=4, decimal_places=1, default=1)
    units = models.PositiveSmallIntegerField(default=1)
    players = models.PositiveIntegerField(default=1)
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="pending_payment")
    payment_status = models.CharField(max_length=24, choices=PAYMENT_STATUS_CHOICES, default="pending")
    notes = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)
    cancelled_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cancelled_bookings",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-booking_date", "-start_time"]
        constraints = [
            models.CheckConstraint(condition=models.Q(duration_hours__gte=0.5), name="booking_duration_at_least_half_hour"),
            models.CheckConstraint(condition=models.Q(units__gte=1), name="booking_units_at_least_one"),
            models.CheckConstraint(condition=models.Q(players__gte=1), name="booking_players_at_least_one"),
            models.CheckConstraint(condition=models.Q(total_price__gte=0), name="booking_total_price_non_negative"),
            models.UniqueConstraint(
                fields=["user", "submission_key"],
                condition=~models.Q(submission_key=""),
                name="unique_booking_submission_per_user",
            ),
        ]

    @property
    def start_datetime(self):
        return timezone.make_aware(datetime.combine(self.booking_date, self.start_time), timezone.get_current_timezone())

    @property
    def end_datetime(self):
        return self.start_datetime + timedelta(hours=float(self.duration_hours))

    @property
    def total_duration_minutes(self):
        return int(float(self.duration_hours) * 60)

    @property
    def can_customer_cancel(self):
        return (
            self.status in {"pending_payment", "pending", "confirmed"}
            and self.start_datetime > timezone.now()
        )

    @property
    def lifecycle_label(self):
        if self.status == "cancelled":
            return "Cancelled"
        if self.status == "completed":
            return "Completed"
        if self.status == "expired":
            return "Expired"
        if self.status in {"in_progress", "checked_in"}:
            return "Playing"
        if self.status == "confirmed":
            now = timezone.now()
            if self.start_datetime <= now < self.end_datetime:
                return "Playing"
            if self.end_datetime <= now:
                return "Completed"
            return "Confirmed"
        if self.status in {"pending_payment", "pending"}:
            return "Pending Payment"
        return self.get_status_display()

    @property
    def consumes_capacity(self):
        if self.status not in self.CAPACITY_STATUSES:
            return False
        return (
            self.booking_source == "offline"
            or self.payment_status in self.CAPACITY_PAYMENT_STATUSES
        )

    @property
    def amount_received(self):
        return sum(
            (
                payment.amount - payment.refunded_amount
                for payment in self.payments.all()
                if payment.status
                in {"successful", "refund_pending", "partially_refunded"}
            ),
            Decimal("0.00"),
        )

    @property
    def outstanding_amount(self):
        return max(self.total_price - self.amount_received, Decimal("0.00"))

    @classmethod
    def generate_booking_code(cls):
        while True:
            code = "GI-" + secrets.token_urlsafe(8).upper().replace("-", "")[:12]
            if not cls.objects.filter(booking_code=code).exists():
                return code

    def clean(self):
        super().clean()
        existing = None
        if self.pk and not self._state.adding:
            existing = type(self).objects.filter(pk=self.pk).values(
                "game_id",
                "booking_date",
                "start_time",
                "duration_hours",
                "status",
                "payment_status",
                "booking_source",
                "units",
                "submission_key",
            ).first()

        is_new = existing is None
        date_changed = is_new or existing["booking_date"] != self.booking_date
        start_changed = is_new or existing["start_time"] != self.start_time
        duration_changed = is_new or existing["duration_hours"] != self.duration_hours
        game_changed = is_new or existing["game_id"] != self.game_id
        units_changed = is_new or existing["units"] != self.units
        source_changed = is_new or existing["booking_source"] != self.booking_source
        payment_changed = is_new or existing["payment_status"] != self.payment_status
        schedule_changed = (
            date_changed
            or start_changed
            or duration_changed
            or game_changed
            or units_changed
            or source_changed
            or payment_changed
        )
        becoming_active = (
            is_new
            or (
                existing["status"] not in self.ACTIVE_STATUSES
                and self.status in self.ACTIVE_STATUSES
            )
        )

        if date_changed and self.booking_date and self.booking_date < timezone.localdate():
            raise ValidationError({"booking_date": "Booking date must be today or in the future."})
        if self.start_time is None:
            raise ValidationError({"start_time": "Please select a start time."})
        if (date_changed or start_changed) and self.booking_date and self.start_time:
            if self.start_datetime <= timezone.now():
                raise ValidationError({"start_time": "Booking start time must be in the future."})
        if self.duration_hours is None or float(self.duration_hours) < 0.5:
            raise ValidationError({"duration_hours": "Duration must be at least 30 minutes."})
        if duration_changed and Decimal(str(self.duration_hours)) % Decimal("0.5"):
            raise ValidationError({"duration_hours": "Duration must use 30-minute increments."})
        if self.units < 1:
            raise ValidationError({"units": "At least one unit is required."})
        if self.players < 1:
            raise ValidationError({"players": "At least one player is required."})
        if (
            self.status in self.CAPACITY_STATUSES
            and self.booking_source == "online"
            and self.payment_status not in self.CAPACITY_PAYMENT_STATUSES
        ):
            raise ValidationError(
                {"status": "An online booking must be paid before confirmation."}
            )
        if (
            self._state.adding
            and self.status in self.CAPACITY_STATUSES
            and self.booking_source == "online"
        ):
            raise ValidationError(
                {"status": "Online bookings must be confirmed through payment verification."}
            )
        if self.game_id and game_changed and self.game.status != "active":
            raise ValidationError({"game": "Selected game is currently unavailable."})
        if self.game_id and (game_changed or duration_changed):
            total_minutes = float(self.duration_hours) * 60
            if total_minutes < self.game.min_duration:
                raise ValidationError({"duration_hours": f"Minimum booking duration for {self.game.name} is {self.game.min_duration} minutes."})
            if total_minutes > self.game.max_duration:
                raise ValidationError({"duration_hours": f"Maximum booking duration for {self.game.name} is {self.game.max_duration} minutes."})
        if (
            self.game_id
            and self.booking_date
            and self.start_time
            and (schedule_changed or becoming_active)
            and self.consumes_capacity
            and not self.has_available_capacity(
                self.game_id,
                self.booking_date,
                self.start_time,
                self.duration_hours,
                self.game.equipment_units,
                requested_units=self.units,
                exclude_booking_id=self.pk,
            )
        ):
            raise ValidationError({"booking_date": "This game slot is already fully booked."})

    @classmethod
    def find_overlapping_bookings(cls, game_id, booking_date, start_time, duration_hours, exclude_booking_id=None):
        if game_id is None or booking_date is None or start_time is None or duration_hours is None:
            return []
        start_dt = timezone.make_aware(datetime.combine(booking_date, start_time), timezone.get_current_timezone())
        end_dt = start_dt + timedelta(hours=float(duration_hours))
        queryset = cls.objects.filter(
            game_id=game_id,
            booking_date__range=(start_dt.date(), end_dt.date()),
            status__in=cls.CAPACITY_STATUSES,
        ).filter(
            Q(booking_source="offline")
            | Q(payment_status__in=cls.CAPACITY_PAYMENT_STATUSES)
        )
        if exclude_booking_id:
            queryset = queryset.exclude(pk=exclude_booking_id)
        overlaps = []
        for booking in queryset:
            if booking.start_datetime < end_dt and booking.end_datetime > start_dt:
                overlaps.append(booking)
        return overlaps

    @classmethod
    def has_available_capacity(
        cls,
        game_id,
        booking_date,
        start_time,
        duration_hours,
        equipment_units,
        requested_units=1,
        exclude_booking_id=None,
    ):
        from .services import has_capacity

        return has_capacity(
            game_id=game_id,
            booking_date=booking_date,
            start_time=start_time,
            duration_hours=duration_hours,
            capacity=equipment_units,
            requested_units=requested_units,
            exclude_booking_id=exclude_booking_id,
        )

    def get_overlapping_bookings(self, exclude_booking_id=None):
        return self.__class__.find_overlapping_bookings(
            self.game_id,
            self.booking_date,
            self.start_time,
            self.duration_hours,
            exclude_booking_id=exclude_booking_id,
        )

    def save(self, *args, **kwargs):
        if self.game_id:
            with transaction.atomic():
                game = Game.objects.select_for_update().get(pk=self.game_id)
                self.game = game
                if self.pk and not self._state.adding:
                    old_values = type(self).objects.only(
                        "status", "payment_status"
                    ).get(pk=self.pk)
                    if (
                        old_values.status != self.status
                        and not getattr(self, "_validated_status_transition", False)
                    ):
                        raise ValidationError(
                            {"status": "Use transition_to() to change a booking status."}
                        )
                    if (
                        old_values.payment_status != self.payment_status
                        and not getattr(self, "_validated_payment_transition", False)
                    ):
                        raise ValidationError(
                            {
                                "payment_status": (
                                    "Use transition_payment_to() to change payment status."
                                )
                            }
                        )
                if self._state.adding:
                    self.total_price = (
                        game.pricing_per_hour * Decimal(str(self.duration_hours)) * self.units
                    ).quantize(Decimal("0.01"))
                self.full_clean()
                super().save(*args, **kwargs)
                return
        self.full_clean()
        super().save(*args, **kwargs)

    def cancel(self, *, actor=None, reason=""):
        if not self.can_customer_cancel:
            raise ValidationError(
                "Only pending or confirmed bookings that have not started can be cancelled."
            )
        payment_status = (
            "refund_pending"
            if self.payment_status
            in {*self.CAPACITY_PAYMENT_STATUSES, "partially_paid", "partial"}
            else self.payment_status
        )
        self.cancellation_reason = reason or "Customer cancelled booking."
        self.cancelled_by = actor
        self.cancelled_at = timezone.now()
        return self.transition_to(
            "cancelled",
            payment_status=payment_status,
            update_fields=("cancellation_reason", "cancelled_by", "cancelled_at"),
        )

    def transition_to(
        self,
        target_status,
        *,
        payment_status=None,
        payment_transaction=None,
        update_fields=(),
    ):
        if target_status not in {value for value, _ in self.STATUS_CHOICES}:
            raise ValidationError({"status": "Unknown booking status."})
        if target_status not in self.TRANSITIONS.get(self.status, set()):
            raise ValidationError(
                {"status": f"A booking cannot move from {self.get_status_display()} to {target_status}."}
            )
        resulting_payment_status = payment_status or self.payment_status
        if (
            target_status in {"confirmed", "in_progress"}
            and self.booking_source == "online"
            and resulting_payment_status not in self.CAPACITY_PAYMENT_STATUSES
        ):
            raise ValidationError(
                {"status": "An online booking must be paid before it can be confirmed."}
            )
        if (
            target_status == "confirmed"
            and self.status in {"pending_payment", "pending"}
            and self.booking_source == "online"
            and (
                payment_transaction is None
                or payment_transaction.booking_id != self.pk
                or payment_transaction.status != "verification_pending"
                or payment_transaction.amount != self.total_price
            )
        ):
            raise ValidationError(
                {"status": "A verified payment record is required to confirm online bookings."}
            )
        if target_status == "in_progress":
            now = timezone.now()
            if not self.start_datetime <= now < self.end_datetime:
                raise ValidationError(
                    {"status": "A session can only start during its scheduled time."}
                )
        if payment_status is not None and payment_status != self.payment_status:
            if payment_status not in self.PAYMENT_TRANSITIONS.get(
                self.payment_status, set()
            ):
                raise ValidationError(
                    {
                        "payment_status": (
                            f"Payment cannot move from {self.get_payment_status_display()} "
                            f"to {payment_status}."
                        )
                    }
                )
            self._validate_payment_evidence(payment_status, payment_transaction)
        self.status = target_status
        if payment_status is not None:
            self.payment_status = payment_status
        self._validated_status_transition = True
        self._validated_payment_transition = payment_status is not None
        try:
            fields = ["status", "payment_status", "updated_at", *update_fields]
            self.save(update_fields=fields)
        finally:
            self._validated_status_transition = False
            self._validated_payment_transition = False
        return self

    def transition_payment_to(self, payment_status, *, payment_transaction=None):
        if payment_status not in {value for value, _ in self.PAYMENT_STATUS_CHOICES}:
            raise ValidationError({"payment_status": "Unknown payment status."})
        if payment_status == self.payment_status:
            return self
        if payment_status not in self.PAYMENT_TRANSITIONS.get(
            self.payment_status, set()
        ):
            raise ValidationError(
                {
                    "payment_status": (
                        f"Payment cannot move from {self.get_payment_status_display()} "
                        f"to {payment_status}."
                    )
                }
            )
        self._validate_payment_evidence(payment_status, payment_transaction)
        self.payment_status = payment_status
        self._validated_payment_transition = True
        try:
            self.save(update_fields=["payment_status", "updated_at"])
        finally:
            self._validated_payment_transition = False
        return self

    def _validate_payment_evidence(self, payment_status, payment_transaction):
        if payment_status in {"pending", "unpaid", "refund_pending"}:
            return
        if (
            payment_transaction is None
            or payment_transaction.booking_id != self.pk
        ):
            raise ValidationError(
                {"payment_status": "A related payment record is required for this transition."}
            )
        if payment_status in {"verification_pending", "failed"}:
            if (
                payment_transaction.payment_method != "upi"
                or payment_transaction.status != "verification_pending"
                or payment_transaction.amount != self.total_price
            ):
                raise ValidationError(
                    {"payment_status": "A submitted UPI payment is required."}
                )
        elif payment_status == "paid":
            if self.booking_source == "online":
                valid_payment = (
                    payment_transaction.payment_method == "upi"
                    and payment_transaction.status == "verification_pending"
                    and payment_transaction.amount == self.total_price
                )
            else:
                valid_payment = (
                    payment_transaction.status == "successful"
                    and payment_transaction.recorded_by_id is not None
                    and self.amount_received >= self.total_price
                )
            if not valid_payment:
                raise ValidationError(
                    {"payment_status": "A validated full payment is required."}
                )
        elif payment_status == "partially_paid":
            if (
                self.booking_source != "offline"
                or payment_transaction.status != "successful"
                or payment_transaction.recorded_by_id is None
                or self.amount_received <= 0
            ):
                raise ValidationError(
                    {"payment_status": "A staff-recorded offline payment is required."}
                )
        elif payment_status in {"partially_refunded", "refunded"}:
            if (
                payment_transaction.status
                not in {"partially_refunded", "refunded"}
                or payment_transaction.refunded_amount <= 0
            ):
                raise ValidationError(
                    {"payment_status": "A recorded refund transaction is required."}
                )

    def __str__(self):
        return f"{self.booking_code} - {self.game.name}"
