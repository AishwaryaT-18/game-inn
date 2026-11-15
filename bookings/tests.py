from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from games.models import Game

from .forms import BookingForm
from .models import Booking

User = get_user_model()


class BookingFormAndModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="booker", email="booker@example.com", password="StrongPass123!")
        self.game = Game.objects.create(
            name="Pool Arena",
            category="pool",
            description="Pool tables.",
            image=None,
            equipment_units=1,
            pricing_per_hour=Decimal("300.00"),
            min_duration=45,
            max_duration=180,
        )

    def test_booking_form_validates_pricing_and_duration(self):
        form = BookingForm(
            data={
                "game": self.game.pk,
                "booking_date": date.today() + timedelta(days=1),
                "start_time": "18:00",
                "duration_hours": 1,
                "players": 2,
                "notes": "Friendly match",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        booking = form.save(commit=False)
        booking.user = self.user
        booking.booking_code = "GI-TEST-001"
        booking.status = "pending"
        booking.payment_status = "unpaid"
        booking.total_price = booking.game.pricing_per_hour * Decimal(booking.duration_hours)
        booking.save()
        self.assertEqual(booking.total_price, Decimal("300.00"))

    def test_booking_validation_rejects_short_duration(self):
        form = BookingForm(
            data={
                "game": self.game.pk,
                "booking_date": date.today() + timedelta(days=1),
                "start_time": "18:00",
                "duration_hours": 0,
                "players": 2,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("duration_hours", form.errors)

    def test_incomplete_booking_form_does_not_500(self):
        form = BookingForm(
            data={
                "game": self.game.pk,
                "start_time": "18:00",
                "duration_hours": 1,
                "players": 2,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("booking_date", form.errors)

    def test_booking_page_renders_validation_for_missing_date(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("booking"),
            {
                "game": self.game.pk,
                "start_time": "18:00",
                "duration_hours": 1,
                "players": 2,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("booking_date", response.context["form"].errors)

    def test_overlapping_booking_for_same_game_is_rejected(self):
        Booking.objects.create(
            booking_code="GI-OVERLAP-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=2),
            start_time="18:00",
            duration_hours=2,
            players=2,
            total_price=Decimal("600.00"),
            status="confirmed",
            payment_status="unpaid",
        )
        second = Booking(
            booking_code="GI-OVERLAP-002",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=2),
            start_time="18:30",
            duration_hours=2,
            players=2,
            total_price=Decimal("600.00"),
            status="pending",
            payment_status="unpaid",
        )
        with self.assertRaises(ValidationError):
            second.save()

    def test_booking_cancellation_updates_status(self):
        booking = Booking.objects.create(
            booking_code="GI-CANCEL-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=3),
            start_time="19:00",
            duration_hours=2,
            players=2,
            total_price=Decimal("600.00"),
            status="pending",
            payment_status="paid",
        )
        booking.cancel()
        booking.save(update_fields=["status", "updated_at"])
        self.assertEqual(booking.status, "cancelled")
        self.assertEqual(booking.payment_status, "paid")

    def test_my_bookings_page_lists_customer_bookings(self):
        self.client.force_login(self.user)
        booking = Booking.objects.create(
            booking_code="GI-HISTORY-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=4),
            start_time="20:00",
            duration_hours=1,
            players=2,
            total_price=Decimal("300.00"),
            status="confirmed",
            payment_status="paid",
        )
        response = self.client.get(reverse("my_bookings"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, booking.booking_code)


class BookingConcurrencyProtectionTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="booker2", email="booker2@example.com", password="StrongPass123!")
        self.game = Game.objects.create(
            name="Snooker Pro",
            category="snooker",
            description="Premium tables.",
            image=None,
            equipment_units=1,
            pricing_per_hour=Decimal("350.00"),
            min_duration=60,
            max_duration=180,
            status="active",
        )

    def test_transactional_lock_and_validation_protect_overlap(self):
        booking_date = date.today() + timedelta(days=1)
        first = Booking(
            booking_code="GI-LCK-001",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=2,
            players=2,
            total_price=Decimal("700.00"),
            status="pending",
            payment_status="unpaid",
        )
        first.save()

        second = Booking(
            booking_code="GI-LCK-002",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:30",
            duration_hours=2,
            players=2,
            total_price=Decimal("700.00"),
            status="pending",
            payment_status="unpaid",
        )
        with self.assertRaises(ValidationError):
            with transaction.atomic():
                self.game = Game.objects.select_for_update().get(pk=self.game.pk)
                second.save()

        self.assertEqual(Booking.objects.filter(game=self.game).count(), 1)
