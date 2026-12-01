from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from games.models import Game
from payments.models import PaymentTransaction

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

    def test_booking_today_in_the_past_is_rejected_but_future_time_is_allowed(self):
        fixed_now = timezone.make_aware(
            datetime.combine(timezone.localdate(), time(14, 0)),
            timezone.get_current_timezone(),
        )
        with patch("bookings.models.timezone.now", return_value=fixed_now):
            past_form = BookingForm(
                data={
                    "game": self.game.pk,
                    "booking_date": fixed_now.date(),
                    "start_time": "08:00",
                    "duration_hours": 1,
                    "players": 2,
                }
            )
            past_is_valid = past_form.is_valid()
            future_form = BookingForm(
                data={
                    "game": self.game.pk,
                    "booking_date": fixed_now.date(),
                    "start_time": "17:00",
                    "duration_hours": 1,
                    "players": 2,
                }
            )
            future_is_valid = future_form.is_valid()

        self.assertFalse(past_is_valid)
        self.assertIn("start_time", past_form.errors)
        self.assertTrue(future_is_valid, future_form.errors)

    def test_booking_rejects_non_half_hour_duration(self):
        form = BookingForm(
            data={
                "game": self.game.pk,
                "booking_date": date.today() + timedelta(days=1),
                "start_time": "18:00",
                "duration_hours": "0.7",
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
        self.assertContains(response, 'data-business-timezone="Asia/Kolkata"')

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

    def test_overlap_check_catches_booking_starting_next_day(self):
        booking_date = date.today() + timedelta(days=2)
        Booking.objects.create(
            booking_code="GI-CROSSDAY-001",
            user=self.user,
            game=self.game,
            booking_date=booking_date + timedelta(days=1),
            start_time="00:00",
            duration_hours=1,
            status="confirmed",
            payment_status="unpaid",
        )
        crossing_booking = Booking(
            booking_code="GI-CROSSDAY-002",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="23:00",
            duration_hours=2,
            status="pending",
            payment_status="unpaid",
        )

        with self.assertRaises(ValidationError):
            crossing_booking.save()

    def test_capacity_checks_peak_concurrency_not_any_overlaps(self):
        self.game.equipment_units = 2
        self.game.save()
        booking_date = date.today() + timedelta(days=2)
        Booking.objects.create(
            booking_code="GI-CAPACITY-001",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=1,
            status="confirmed",
            payment_status="unpaid",
        )
        second_user = User.objects.create_user(username="booker2", password="StrongPass123!")
        Booking.objects.create(
            booking_code="GI-CAPACITY-002",
            user=second_user,
            game=self.game,
            booking_date=booking_date,
            start_time="11:00",
            duration_hours=1,
            status="confirmed",
            payment_status="unpaid",
        )
        candidate = Booking(
            booking_code="GI-CAPACITY-003",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=2,
            status="pending",
            payment_status="unpaid",
        )

        candidate.save()
        self.assertTrue(Booking.objects.filter(booking_code="GI-CAPACITY-003").exists())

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

    def test_past_booking_can_still_be_completed_without_changing_its_schedule(self):
        booking_date = date.today() - timedelta(days=1)
        validation_now = timezone.make_aware(
            datetime.combine(booking_date - timedelta(days=1), time(10, 0)),
            timezone.get_current_timezone(),
        )
        with patch("bookings.models.timezone.now", return_value=validation_now):
            booking = Booking.objects.create(
                booking_code="GI-COMPLETE-001",
                user=self.user,
                game=self.game,
                booking_date=booking_date,
                start_time="19:00",
                duration_hours=1,
                status="confirmed",
                payment_status="paid",
            )

        booking.status = "completed"
        booking.save(update_fields=["status", "updated_at"])
        self.assertEqual(booking.status, "completed")

    def test_customer_cannot_cancel_booking_after_it_has_started(self):
        booking = Booking.objects.create(
            booking_code="GI-PAST-CANCEL-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=1),
            start_time="19:00",
            duration_hours=1,
            status="confirmed",
            payment_status="unpaid",
        )
        booking.booking_date = date.today() - timedelta(days=1)
        Booking.objects.filter(pk=booking.pk).update(booking_date=booking.booking_date)
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("cancel_booking", args=[booking.pk]),
            follow=True,
        )

        booking.refresh_from_db()
        self.assertEqual(booking.status, "confirmed")
        self.assertContains(response, "have not started can be cancelled")

    def test_booking_lifecycle_label_uses_full_start_and_end_interval(self):
        booking = Booking.objects.create(
            booking_code="GI-LIFECYCLE-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=1),
            start_time="10:00",
            duration_hours=2,
            status="confirmed",
            payment_status="paid",
        )
        test_date = booking.booking_date
        timezone_info = timezone.get_current_timezone()
        with patch(
            "bookings.models.timezone.now",
            return_value=timezone.make_aware(
                datetime.combine(test_date, time(11, 0)),
                timezone_info,
            ),
        ):
            self.assertEqual(booking.lifecycle_label, "Active")
        with patch(
            "bookings.models.timezone.now",
            return_value=timezone.make_aware(
                datetime.combine(test_date, time(12, 0)),
                timezone_info,
            ),
        ):
            self.assertEqual(booking.lifecycle_label, "Completed")

    def test_saving_existing_booking_preserves_historical_price(self):
        booking = Booking.objects.create(
            booking_code="GI-PRICE-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=3),
            start_time="19:00",
            duration_hours=2,
            players=2,
            status="confirmed",
            payment_status="paid",
        )
        original_total = booking.total_price

        self.game.pricing_per_hour = Decimal("450.00")
        self.game.save()
        booking.notes = "Updated after game price changed"
        booking.save()

        self.assertEqual(booking.total_price, original_total)

    def test_customer_with_booking_and_payment_cannot_be_deleted(self):
        booking = Booking.objects.create(
            booking_code="GI-RETENTION-001",
            user=self.user,
            game=self.game,
            booking_date=date.today() + timedelta(days=3),
            start_time="19:00",
            duration_hours=1,
            players=2,
            status="confirmed",
            payment_status="paid",
        )
        PaymentTransaction.objects.create(
            booking=booking,
            amount=booking.total_price,
            payment_method="cash",
            status="successful",
            transaction_id="GI-RETENTION-TX",
        )

        with self.assertRaises(ProtectedError):
            self.user.delete()

        self.assertTrue(Booking.objects.filter(pk=booking.pk).exists())
        self.assertTrue(PaymentTransaction.objects.filter(booking=booking).exists())

    def test_inactive_game_booking_is_rejected_without_server_error(self):
        inactive_game = Game.objects.create(
            name="Inactive Pool Arena",
            category="pool",
            description="Not currently available.",
            image=None,
            equipment_units=1,
            pricing_per_hour=Decimal("300.00"),
            min_duration=45,
            max_duration=180,
            status="inactive",
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("booking"),
            {
                "game": inactive_game.pk,
                "booking_date": date.today() + timedelta(days=1),
                "start_time": "18:00",
                "duration_hours": 1,
                "players": 2,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("game", response.context["form"].errors)
        self.assertFalse(Booking.objects.filter(game=inactive_game).exists())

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
