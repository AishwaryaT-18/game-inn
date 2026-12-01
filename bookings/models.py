import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from games.models import Game


User = get_user_model()


class Booking(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("confirmed", "Confirmed"),
        ("checked_in", "Checked In"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("unpaid", "Unpaid"),
        ("partial", "Partial"),
        ("paid", "Paid"),
        ("refunded", "Refunded"),
    ]
    ACTIVE_STATUSES = ["pending", "confirmed", "checked_in"]

    booking_code = models.CharField(max_length=20, unique=True)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="bookings")
    game = models.ForeignKey(Game, on_delete=models.PROTECT, related_name="bookings")
    booking_date = models.DateField()
    start_time = models.TimeField()
    duration_hours = models.DecimalField(max_digits=4, decimal_places=1, default=1)
    players = models.PositiveIntegerField(default=1)
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default="unpaid")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-booking_date", "-start_time"]
        constraints = [
            models.CheckConstraint(condition=models.Q(duration_hours__gte=0.5), name="booking_duration_at_least_half_hour"),
            models.CheckConstraint(condition=models.Q(players__gte=1), name="booking_players_at_least_one"),
            models.CheckConstraint(condition=models.Q(total_price__gte=0), name="booking_total_price_non_negative"),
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
            self.status in {"pending", "confirmed"}
            and self.start_datetime > timezone.now()
        )

    @property
    def lifecycle_label(self):
        if self.status == "cancelled":
            return "Cancelled"
        if self.status == "completed":
            return "Completed"
        if self.status in {"confirmed", "checked_in"}:
            now = timezone.now()
            if self.start_datetime <= now < self.end_datetime:
                return "Active"
            if self.end_datetime <= now:
                return "Completed"
            return "Upcoming"
        if self.status == "pending":
            return "Pending"
        return self.get_status_display()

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
            ).first()

        is_new = existing is None
        date_changed = is_new or existing["booking_date"] != self.booking_date
        start_changed = is_new or existing["start_time"] != self.start_time
        duration_changed = is_new or existing["duration_hours"] != self.duration_hours
        game_changed = is_new or existing["game_id"] != self.game_id
        schedule_changed = date_changed or start_changed or duration_changed or game_changed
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
        if self.players < 1:
            raise ValidationError({"players": "At least one player is required."})
        if self.game_id and game_changed and self.game.status != "active":
            raise ValidationError({"game": "Selected game is currently unavailable."})
        if self.game_id and (game_changed or duration_changed):
            total_minutes = float(self.duration_hours) * 60
            if total_minutes < self.game.min_duration:
                raise ValidationError({"duration_hours": f"Minimum booking duration for {self.game.name} is {self.game.min_duration} minutes."})
            if total_minutes > self.game.max_duration:
                raise ValidationError({"duration_hours": f"Maximum booking duration for {self.game.name} is {self.game.max_duration} minutes."})
        if self.game_id and self.booking_date and self.start_time and (schedule_changed or becoming_active):
            if not self.has_available_capacity(
                self.game_id,
                self.booking_date,
                self.start_time,
                self.duration_hours,
                self.game.equipment_units,
                exclude_booking_id=self.pk,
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
            status__in=cls.ACTIVE_STATUSES,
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
        exclude_booking_id=None,
    ):
        start_dt = timezone.make_aware(
            datetime.combine(booking_date, start_time),
            timezone.get_current_timezone(),
        )
        end_dt = start_dt + timedelta(hours=float(duration_hours))
        events = []
        for booking in cls.find_overlapping_bookings(
            game_id,
            booking_date,
            start_time,
            duration_hours,
            exclude_booking_id=exclude_booking_id,
        ):
            events.extend(
                (
                    (max(start_dt, booking.start_datetime), 1),
                    (min(end_dt, booking.end_datetime), -1),
                )
            )
        occupied_units = 0
        for _, change in sorted(events):
            occupied_units += change
            if occupied_units >= equipment_units:
                return False
        return True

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
                if self._state.adding:
                    self.total_price = (
                        game.pricing_per_hour * Decimal(str(self.duration_hours))
                    ).quantize(Decimal("0.01"))
                self.full_clean()
                super().save(*args, **kwargs)
                return
        self.full_clean()
        super().save(*args, **kwargs)

    def cancel(self):
        if not self.can_customer_cancel:
            raise ValidationError(
                "Only pending or confirmed bookings that have not started can be cancelled."
            )
        self.status = "cancelled"
        return self

    def __str__(self):
        return f"{self.booking_code} - {self.game.name}"
