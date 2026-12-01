from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from games.models import Game
from accounts.models import CustomerProfile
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

    def test_duplicate_customer_post_creates_only_one_booking(self):
        self.client.force_login(self.user)
        form_response = self.client.get(reverse("booking"))
        submission_key = form_response.context["form"]["submission_key"].value()
        data = {
            "game": self.game.pk,
            "booking_date": date.today() + timedelta(days=1),
            "start_time": "18:00",
            "duration_hours": "1",
            "units": "1",
            "players": "2",
            "notes": "",
            "submission_key": submission_key,
        }

        first_response = self.client.post(reverse("booking"), data)
        second_response = self.client.post(reverse("booking"), data)

        self.assertRedirects(first_response, reverse("my_bookings"))
        self.assertEqual(second_response.status_code, 200)
        self.assertContains(second_response, "already been submitted")
        self.assertEqual(Booking.objects.filter(user=self.user).count(), 1)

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
            booking_source="offline",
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
            status="confirmed",
            booking_source="offline",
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
            booking_source="offline",
            payment_status="unpaid",
        )
        crossing_booking = Booking(
            booking_code="GI-CROSSDAY-002",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="23:00",
            duration_hours=2,
            status="confirmed",
            booking_source="offline",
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
            booking_source="offline",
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
            booking_source="offline",
            payment_status="unpaid",
        )
        candidate = Booking(
            booking_code="GI-CAPACITY-003",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=2,
            status="confirmed",
            booking_source="offline",
            payment_status="unpaid",
        )

        candidate.save()
        self.assertTrue(Booking.objects.filter(booking_code="GI-CAPACITY-003").exists())

    def test_unpaid_online_requests_do_not_reserve_walk_in_capacity(self):
        booking_date = date.today() + timedelta(days=5)
        Booking.objects.create(
            booking_code="GI-CAPACITY-PENDING",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=1,
            status="pending_payment",
            payment_status="pending",
        )
        walk_in = Booking.objects.create(
            booking_code="GI-CAPACITY-WALKIN",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=1,
            status="confirmed",
            booking_source="offline",
            payment_status="pending",
        )

        self.assertFalse(
            Booking.objects.get(booking_code="GI-CAPACITY-PENDING").consumes_capacity
        )
        self.assertTrue(walk_in.consumes_capacity)

    def test_requested_units_cannot_exceed_remaining_capacity(self):
        self.game.equipment_units = 2
        self.game.save()
        booking_date = date.today() + timedelta(days=5)
        Booking.objects.create(
            booking_code="GI-UNIT-CAPACITY-001",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=1,
            units=1,
            status="confirmed",
            booking_source="offline",
            payment_status="pending",
        )

        self.assertFalse(
            Booking.has_available_capacity(
                self.game.pk,
                booking_date,
                time(10, 0),
                Decimal("1.0"),
                self.game.equipment_units,
                requested_units=2,
            )
        )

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
        booking.refresh_from_db()
        self.assertEqual(booking.status, "cancelled")
        self.assertEqual(booking.payment_status, "refund_pending")

    def test_cancelling_unpaid_booking_releases_its_capacity(self):
        booking_date = date.today() + timedelta(days=2)
        booking = Booking.objects.create(
            booking_code="GI-CAN-CAP-001",
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time="10:00",
            duration_hours=1,
            status="confirmed",
            booking_source="offline",
            payment_status="pending",
        )

        self.assertFalse(
            Booking.has_available_capacity(
                self.game.pk,
                booking_date,
                time(10, 0),
                Decimal("1.0"),
                self.game.equipment_units,
            )
        )
        booking.cancel()
        self.assertTrue(
            Booking.has_available_capacity(
                self.game.pk,
                booking_date,
                time(10, 0),
                Decimal("1.0"),
                self.game.equipment_units,
            )
        )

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
                booking_source="offline",
                payment_status="paid",
            )

        booking.transition_to("completed")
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
            booking_source="offline",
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
            booking_source="offline",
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
            self.assertEqual(booking.lifecycle_label, "Playing")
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
            booking_source="offline",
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
            booking_source="offline",
            payment_status="paid",
        )
        PaymentTransaction.objects.create(
            booking=booking,
            amount=booking.total_price,
            payment_method="cash",
            status="pending",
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
            booking_source="offline",
            payment_status="paid",
        )
        response = self.client.get(reverse("my_bookings"))
        detail_response = self.client.get(
            reverse("booking_detail", args=[booking.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, booking.booking_code)
        self.assertContains(response, "View Details")
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, booking.game.name)

    def test_customer_cannot_view_or_cancel_another_customers_booking(self):
        other_user = User.objects.create_user(
            username="otherbooker",
            password="StrongPass123!",
        )
        other_booking = Booking.objects.create(
            booking_code="GI-OTHER-BOOKER-01",
            user=other_user,
            game=self.game,
            booking_date=date.today() + timedelta(days=4),
            start_time="20:00",
            duration_hours=1,
            booking_source="offline",
            status="confirmed",
            payment_status="pending",
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("my_bookings"))
        detail_response = self.client.get(
            reverse("booking_detail", args=[other_booking.pk])
        )
        cancel_response = self.client.post(
            reverse("cancel_booking", args=[other_booking.pk]),
        )

        self.assertNotContains(response, other_booking.booking_code)
        self.assertEqual(detail_response.status_code, 404)
        self.assertEqual(cancel_response.status_code, 404)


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
            status="confirmed",
            booking_source="offline",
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
            status="confirmed",
            booking_source="offline",
            payment_status="unpaid",
        )
        with self.assertRaises(ValidationError):
            with transaction.atomic():
                self.game = Game.objects.select_for_update().get(pk=self.game.pk)
                second.save()

        self.assertEqual(Booking.objects.filter(game=self.game).count(), 1)


class OfflineBookingOperationsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="walkinstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        self.staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="bookings",
                codename="add_booking",
            )
        )
        self.staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="bookings",
                codename="view_booking",
            )
        )
        self.staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="payments",
                codename="add_paymenttransaction",
            )
        )
        self.game = Game.objects.create(
            name="Walk-in Pool",
            category="pool",
            description="Walk-in sessions.",
            equipment_units=2,
            pricing_per_hour=Decimal("300.00"),
            min_duration=30,
            max_duration=180,
        )

    def _submit_guest_booking(self, **overrides):
        data = {
            "customer": "",
            "customer_name": "Walk In",
            "mobile": "+919900000010",
            "email": "",
            "game": self.game.pk,
            "booking_date": date.today() + timedelta(days=1),
            "start_time": "18:00",
            "duration_hours": "1",
            "units": "1",
            "payment_method": "cash",
            "amount_received": "100.00",
            "transaction_reference": "",
            "notes": "Front desk",
        }
        data.update(overrides)
        self.client.force_login(self.staff)
        return self.client.post(reverse("create_offline_booking"), data)

    def test_offline_booking_form_loads_for_authorized_staff(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("create_offline_booking"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Book a walk-in session")

    def test_guest_booking_records_partial_payment_and_reuses_phone(self):
        response = self._submit_guest_booking()
        self.assertRedirects(response, reverse("dashboard_bookings"))
        booking = Booking.objects.get(booking_source="offline")
        guest = booking.user
        self.assertFalse(guest.is_active)
        self.assertEqual(booking.created_by, self.staff)
        self.assertEqual(booking.status, "confirmed")
        self.assertEqual(booking.payment_status, "partially_paid")
        self.assertEqual(booking.total_price, Decimal("300.00"))
        self.assertEqual(booking.amount_received, Decimal("100.00"))
        self.assertEqual(booking.outstanding_amount, Decimal("200.00"))
        self.assertEqual(
            PaymentTransaction.objects.get(booking=booking).recorded_by,
            self.staff,
        )

        self._submit_guest_booking(
            booking_date=date.today() + timedelta(days=2),
            amount_received="0.00",
        )
        second_booking = Booking.objects.order_by("-created_at").first()
        self.assertEqual(second_booking.user_id, guest.pk)
        self.assertEqual(
            CustomerProfile.objects.filter(phone="+919900000010").count(),
            1,
        )

    def test_staff_can_record_remaining_offline_balance(self):
        self._submit_guest_booking()
        booking = Booking.objects.get(booking_source="offline")
        response = self.client.post(
            reverse("record_offline_payment", args=[booking.pk]),
            {
                "amount": "200.00",
                "payment_method": "cash",
                "transaction_reference": "",
                "notes": "Balance received.",
            },
        )

        booking.refresh_from_db()
        self.assertRedirects(response, reverse("dashboard_bookings"))
        self.assertEqual(booking.payment_status, "paid")
        self.assertEqual(booking.amount_received, Decimal("300.00"))
        self.assertEqual(booking.outstanding_amount, Decimal("0.00"))
        self.assertEqual(PaymentTransaction.objects.filter(booking=booking).count(), 2)

    def test_walk_in_booking_requires_add_permission(self):
        unprivileged_staff = User.objects.create_user(
            username="unprivileged",
            password="StrongPass123!",
            is_staff=True,
        )
        self.client.force_login(unprivileged_staff)
        response = self.client.get(reverse("create_offline_booking"))
        self.assertEqual(response.status_code, 403)


class BookingLifecycleCommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="lifecycleuser",
            password="StrongPass123!",
        )
        self.game = Game.objects.create(
            name="Lifecycle Game",
            category="pool",
            description="Lifecycle sessions.",
            equipment_units=2,
            pricing_per_hour=Decimal("200.00"),
            min_duration=30,
            max_duration=180,
        )

    def _create_at(self, booking_code, booking_date, start_time, status, payment_status, *, source="online", duration=1):
        return Booking.objects.create(
            booking_code=booking_code,
            user=self.user,
            game=self.game,
            booking_date=booking_date,
            start_time=start_time,
            duration_hours=duration,
            status=status,
            payment_status=payment_status,
            booking_source=source,
        )

    def test_lifecycle_command_expires_unpaid_and_advances_sessions_idempotently(self):
        today = timezone.localdate()
        current = timezone.make_aware(
            datetime.combine(today, time(12, 0)),
            timezone.get_current_timezone(),
        )
        validation_time = current - timedelta(days=2)
        with patch("bookings.models.timezone.now", return_value=validation_time):
            unpaid = self._create_at(
                "GI-CMD-EXPIRE",
                today - timedelta(days=1),
                time(10, 0),
                "pending_payment",
                "pending",
            )
            active = self._create_at(
                "GI-CMD-ACTIVE",
                today,
                time(11, 0),
                "confirmed",
                "pending",
                source="offline",
                duration=2,
            )
            completed = self._create_at(
                "GI-CMD-DONE",
                today,
                time(8, 0),
                "confirmed",
                "paid",
                source="offline",
                duration=2,
            )

        with patch(
            "bookings.management.commands.process_booking_lifecycle.timezone.now",
            return_value=current,
        ):
            call_command("process_booking_lifecycle", verbosity=0)
            call_command("process_booking_lifecycle", verbosity=0)

        unpaid.refresh_from_db()
        active.refresh_from_db()
        completed.refresh_from_db()
        self.assertEqual(unpaid.status, "expired")
        self.assertEqual(active.status, "in_progress")
        self.assertEqual(completed.status, "completed")
