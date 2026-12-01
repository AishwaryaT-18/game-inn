from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.urls import reverse

from bookings.models import Booking
from games.models import Game
from .models import PaymentTransaction

User = get_user_model()


class PaymentTransactionTests(TestCase):
    def test_paid_status_cannot_be_set_by_direct_model_save(self):
        user = User.objects.create_user(username="direct-pay", password="StrongPass123!")
        game = Game.objects.create(
            name="Direct Payment Guard",
            category="arcade",
            description="Payment lifecycle test.",
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
        )
        booking = Booking.objects.create(
            booking_code="GI-DIRECT-PAY-01",
            user=user,
            game=game,
            booking_date=date.today() + timedelta(days=1),
            start_time="19:00",
            duration_hours=1,
        )

        with self.assertRaises(ValidationError):
            PaymentTransaction.objects.create(
                booking=booking,
                amount=booking.total_price,
                payment_method="upi",
                status="successful",
                transaction_id="UNVERIFIED-REFERENCE",
            )

    def test_online_booking_cannot_be_created_as_confirmed_without_verification(self):
        user = User.objects.create_user(username="direct-booking", password="StrongPass123!")
        game = Game.objects.create(
            name="Direct Booking Guard",
            category="arcade",
            description="Booking lifecycle test.",
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
        )

        with self.assertRaises(ValidationError):
            Booking.objects.create(
                booking_code="GI-DIRECT-BOOK-01",
                user=user,
                game=game,
                booking_date=date.today() + timedelta(days=1),
                start_time="19:00",
                duration_hours=1,
                status="confirmed",
                payment_status="paid",
            )

    def test_payment_amount_matches_booking_total_and_invoice_logic(self):
        user = User.objects.create_user(username="payuser", email="pay@example.com", password="StrongPass123!")
        game = Game.objects.create(
            name="Arcade Rush",
            category="arcade",
            description="Arcade lounge.",
            image=None,
            equipment_units=2,
            pricing_per_hour=Decimal("180.00"),
            min_duration=30,
            max_duration=120,
            status="active",
        )
        booking = Booking.objects.create(
            booking_code="GI-PAY-001",
            user=user,
            game=game,
            booking_date=date.today() + timedelta(days=1),
            start_time="19:00",
            duration_hours=2,
            players=2,
            total_price=Decimal("360.00"),
            status="pending_payment",
            payment_status="pending",
        )
        payment = PaymentTransaction.objects.create(
            booking=booking,
            amount=booking.total_price,
            payment_method="upi",
            status="verification_pending",
            transaction_id="TXN-SUCCESS-01",
        )
        staff = User.objects.create_user(
            username="paymentstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        payment.mark_paid(actor=staff)
        booking.refresh_from_db()

        self.assertEqual(payment.amount, Decimal("360.00"))
        self.assertEqual(payment.amount, booking.total_price)
        self.assertEqual(payment.booking.total_price, Decimal("360.00"))
        self.assertEqual(payment.status, "successful")
        self.assertEqual(booking.status, "confirmed")
        self.assertEqual(booking.payment_status, "paid")
        self.assertEqual(payment.verified_by, staff)

    def test_manual_refund_requires_staff_and_reference_after_cancellation(self):
        user = User.objects.create_user(username="refunduser", password="StrongPass123!")
        game = Game.objects.create(
            name="Refund Test Game",
            category="arcade",
            description="Test game.",
            image=None,
            equipment_units=1,
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
        )
        booking = Booking.objects.create(
            booking_code="GI-REFUND-001",
            user=user,
            game=game,
            booking_date=date.today() + timedelta(days=1),
            start_time="19:00",
            duration_hours=1,
            total_price=Decimal("100.00"),
            status="pending_payment",
            payment_status="pending",
        )
        payment = PaymentTransaction.objects.create(
            booking=booking,
            amount=Decimal("100.00"),
            payment_method="upi",
            status="verification_pending",
            transaction_id="PAYMENT-ORIGINAL",
        )
        staff = User.objects.create_user(
            username="refundstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        payment.mark_paid(actor=staff)
        booking.refresh_from_db()
        booking.cancel()
        payment.request_refund(reason="Customer cancelled booking.")

        with self.assertRaises(ValidationError):
            payment.mark_refunded(
                actor=staff,
                refund_reference="",
                reason="Customer cancellation",
                refund_amount=Decimal("25.00"),
            )

        payment.refresh_from_db()
        payment.mark_refunded(
            actor=staff,
            refund_reference="REFUND-001",
            reason="First partial refund processed and reconciled.",
            refund_amount=Decimal("25.00"),
        )
        booking.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(payment.status, "partially_refunded")
        self.assertEqual(booking.payment_status, "partially_refunded")
        self.assertEqual(payment.refunded_amount, Decimal("25.00"))

        payment.mark_refunded(
            actor=staff,
            refund_reference="REFUND-002",
            reason="Remaining refund processed and reconciled.",
            refund_amount=Decimal("75.00"),
        )
        booking.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(payment.status, "refunded")
        self.assertEqual(booking.payment_status, "refunded")
        self.assertEqual(payment.refund_reference, "REFUND-002")
        self.assertEqual(payment.transaction_id, "PAYMENT-ORIGINAL")

    def test_booking_with_payment_history_cannot_be_deleted(self):
        user = User.objects.create_user(username="historyuser", password="StrongPass123!")
        game = Game.objects.create(
            name="History Test Game",
            category="arcade",
            description="Test game.",
            image=None,
            equipment_units=1,
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
        )
        booking = Booking.objects.create(
            booking_code="GI-HIST-DEL-01",
            user=user,
            game=game,
            booking_date=date.today() + timedelta(days=1),
            start_time="19:00",
            duration_hours=1,
            total_price=Decimal("100.00"),
        )
        payment = PaymentTransaction.objects.create(
            booking=booking,
            amount=Decimal("100.00"),
            payment_method="cash",
            status="pending",
            transaction_id="GI-HISTORY-DELETE-TX",
        )

        with self.assertRaises(ProtectedError):
            booking.delete()

        self.assertTrue(Booking.objects.filter(pk=booking.pk).exists())
        self.assertTrue(PaymentTransaction.objects.filter(pk=payment.pk).exists())


@override_settings(
    UPI_TEST_MODE_ENABLED=True,
    UPI_ID="gameinn@example",
    UPI_MERCHANT_NAME="Game Inn Testing",
)
class BookingAndPaymentAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="operations_admin",
            email="admin@example.com",
            password="StrongPass123!",
        )
        self.customer = User.objects.create_user(
            username="operations_customer",
            password="StrongPass123!",
        )
        self.game = Game.objects.create(
            name="Operations Admin Game",
            category="arcade",
            description="Admin list regression test.",
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
        )
        self.booking = Booking.objects.create(
            booking_code="GI-ADMIN-LIST-01",
            user=self.customer,
            game=self.game,
            booking_date=date.today() + timedelta(days=1),
            start_time="18:00",
            duration_hours=1,
        )
        self.payment = PaymentTransaction.objects.create(
            booking=self.booking,
            amount=self.booking.total_price,
            payment_method="cash",
            status="pending",
        )
        self.client.force_login(self.admin)

    def test_booking_and_payment_admin_lists_render(self):
        booking_response = self.client.get(
            reverse("admin:bookings_booking_changelist")
        )
        payment_response = self.client.get(
            reverse("admin:payments_paymenttransaction_changelist")
        )

        self.assertEqual(booking_response.status_code, 200)
        self.assertContains(booking_response, self.booking.booking_code)
        self.assertEqual(payment_response.status_code, 200)
        self.assertContains(payment_response, self.booking.booking_code)
        self.assertContains(payment_response, self.payment.get_status_display())


@override_settings(
    UPI_TEST_MODE_ENABLED=True,
    UPI_ID="gameinn@example",
    UPI_MERCHANT_NAME="Game Inn Testing",
)
class ManualUPIFlowTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="upi_customer",
            password="StrongPass123!",
        )
        self.staff = User.objects.create_user(
            username="upi_staff",
            password="StrongPass123!",
            is_staff=True,
        )
        self.staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="payments",
                codename="change_paymenttransaction",
            )
        )
        self.staff.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label__in=("bookings", "payments"),
                codename__in=("view_booking", "view_paymenttransaction"),
            )
        )
        self.game = Game.objects.create(
            name="UPI Test Game",
            category="arcade",
            description="UPI test sessions.",
            equipment_units=1,
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
        )

    def _booking(self, code, start="18:00"):
        return Booking.objects.create(
            booking_code=code,
            user=self.customer,
            game=self.game,
            booking_date=date.today() + timedelta(days=1),
            start_time=start,
            duration_hours=1,
            status="pending_payment",
            payment_status="pending",
        )

    def _submit(self, booking, reference):
        self.client.force_login(self.customer)
        return self.client.post(
            reverse("submit_upi_payment", args=[booking.pk]),
            {"transaction_id": reference},
        )

    def test_upi_reference_requires_staff_verification_and_is_unique(self):
        booking = self._booking("GI-UPI-001")
        response = self._submit(booking, "UPI-REFERENCE-001")
        self.assertRedirects(response, reverse("my_bookings"))
        payment = PaymentTransaction.objects.get(booking=booking)
        booking.refresh_from_db()
        self.assertEqual(payment.status, "verification_pending")
        self.assertEqual(payment.transaction_id, "UPI-REFERENCE-001")
        self.assertEqual(booking.payment_status, "verification_pending")

        duplicate_booking = self._booking("GI-UPI-002", start="20:00")
        duplicate_response = self._submit(duplicate_booking, "upi-reference-001")
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertContains(duplicate_response, "already been submitted")
        self.assertFalse(
            PaymentTransaction.objects.filter(booking=duplicate_booking).exists()
        )

        self.client.force_login(self.staff)
        verify_response = self.client.post(
            reverse("verify_upi_payment", args=[payment.pk]),
            {"action": "verify"},
        )
        self.assertRedirects(verify_response, reverse("dashboard_payments"))
        payment.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual(payment.status, "successful")
        self.assertEqual(payment.verified_by, self.staff)
        self.assertEqual(booking.status, "confirmed")
        self.assertEqual(booking.payment_status, "paid")

    def test_capacity_is_rechecked_before_payment_confirmation(self):
        first = self._booking("GI-UPI-CAP-001")
        second = self._booking("GI-UPI-CAP-002")
        self._submit(first, "UPI-CAP-001")
        first_payment = PaymentTransaction.objects.get(booking=first)
        self._submit(second, "UPI-CAP-002")
        second_payment = PaymentTransaction.objects.get(booking=second)

        self.client.force_login(self.staff)
        self.client.post(
            reverse("verify_upi_payment", args=[first_payment.pk]),
            {"action": "verify"},
        )
        response = self.client.post(
            reverse("verify_upi_payment", args=[second_payment.pk]),
            {"action": "verify"},
            follow=True,
        )

        first.refresh_from_db()
        second.refresh_from_db()
        second_payment.refresh_from_db()
        self.assertEqual(first.status, "confirmed")
        self.assertEqual(second.status, "pending_payment")
        self.assertEqual(second.payment_status, "verification_pending")
        self.assertEqual(second_payment.status, "verification_pending")
        self.assertContains(response, "Capacity is no longer available")

    def test_staff_can_reject_submission_with_reason(self):
        booking = self._booking("GI-UPI-REJECT-001")
        self._submit(booking, "UPI-REJECT-001")
        payment = PaymentTransaction.objects.get(booking=booking)
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("verify_upi_payment", args=[payment.pk]),
            {"action": "reject", "reason": "Reference not found in merchant records."},
        )

        payment.refresh_from_db()
        booking.refresh_from_db()
        self.assertRedirects(response, reverse("dashboard_payments"))
        self.assertEqual(payment.status, "failed")
        self.assertEqual(booking.payment_status, "failed")
