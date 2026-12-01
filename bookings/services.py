from datetime import datetime, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from games.models import Game


def _slot_interval(booking_date, start_time, duration_hours):
    start = timezone.make_aware(
        datetime.combine(booking_date, start_time),
        timezone.get_current_timezone(),
    )
    return start, start + timedelta(hours=float(duration_hours))


def get_slot_availability(
    *,
    game,
    booking_date,
    start_time,
    duration_hours,
    exclude_booking_id=None,
):
    from .models import Booking

    start, end = _slot_interval(booking_date, start_time, duration_hours)
    bookings = Booking.find_overlapping_bookings(
        game.pk,
        booking_date,
        start_time,
        duration_hours,
        exclude_booking_id=exclude_booking_id,
    )
    events = []
    for booking in bookings:
        events.extend(
            (
                (max(start, booking.start_datetime), booking.units),
                (min(end, booking.end_datetime), -booking.units),
            )
        )

    occupied_units = 0
    peak_occupied_units = 0
    for _, change in sorted(events):
        occupied_units += change
        peak_occupied_units = max(peak_occupied_units, occupied_units)

    return {
        "capacity": game.equipment_units,
        "occupied_units": peak_occupied_units,
        "available_units": max(game.equipment_units - peak_occupied_units, 0),
    }


def has_capacity(
    *,
    game_id,
    booking_date,
    start_time,
    duration_hours,
    capacity,
    requested_units=1,
    exclude_booking_id=None,
):
    from .models import Booking

    game = Game(pk=game_id, equipment_units=capacity)
    availability = get_slot_availability(
        game=game,
        booking_date=booking_date,
        start_time=start_time,
        duration_hours=duration_hours,
        exclude_booking_id=exclude_booking_id,
    )
    return (
        requested_units >= 1
        and availability["available_units"] >= requested_units
    )


@transaction.atomic
def confirm_paid_booking(booking_id, *, transaction_record):
    from .models import Booking

    booking = (
        Booking.objects.select_for_update()
        .select_related("game")
        .get(pk=booking_id)
    )
    game = Game.objects.select_for_update().get(pk=booking.game_id)
    booking.game = game

    if transaction_record.booking_id != booking.pk:
        raise ValidationError("The payment does not belong to this booking.")
    if transaction_record.amount != booking.total_price:
        raise ValidationError("The payment amount does not match the booking total.")
    if booking.status not in {"pending_payment", "pending"}:
        raise ValidationError("This booking is no longer awaiting payment.")
    if not has_capacity(
        game_id=game.pk,
        booking_date=booking.booking_date,
        start_time=booking.start_time,
        duration_hours=booking.duration_hours,
        capacity=game.equipment_units,
        requested_units=booking.units,
        exclude_booking_id=booking.pk,
    ):
        raise ValidationError(
            "Capacity is no longer available; the payment requires staff resolution."
        )

    booking.transition_to(
        "confirmed",
        payment_status="paid",
        payment_transaction=transaction_record,
    )
    return booking


def calculate_booking_price(game, duration_hours, units=1):
    return (
        game.pricing_per_hour * Decimal(str(duration_hours)) * units
    ).quantize(Decimal("0.01"))
