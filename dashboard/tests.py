from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from bookings.models import Booking
from games.models import Game
from payments.models import PaymentTransaction

User = get_user_model()


class DashboardAnalyticsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staffuser", password="StrongPass123!", is_staff=True)
        self.customer = User.objects.create_user(username="customerA", password="StrongPass123!", email="customerA@example.com")
        self.customer_b = User.objects.create_user(username="customerB", password="StrongPass123!", email="customerB@example.com")
        self.game = Game.objects.create(
            name="PoolX",
            category="pool",
            description="Premium pool space.",
            image=None,
            equipment_units=2,
            pricing_per_hour=Decimal("250.00"),
            min_duration=45,
            max_duration=180,
        )
        self.booking_one = Booking.objects.create(
            booking_code="GI-DASH-001",
            user=self.customer,
            game=self.game,
            booking_date=date.today(),
            start_time="18:00",
            duration_hours=2,
            players=2,
            total_price=Decimal("500.00"),
            status="confirmed",
            payment_status="paid",
        )
        self.booking_two = Booking.objects.create(
            booking_code="GI-DASH-002",
            user=self.customer_b,
            game=self.game,
            booking_date=date.today(),
            start_time="20:00",
            duration_hours=1,
            players=2,
            total_price=Decimal("250.00"),
            status="checked_in",
            payment_status="unpaid",
        )
        PaymentTransaction.objects.create(
            booking=self.booking_one,
            amount=Decimal("500.00"),
            payment_method="upi",
            status="successful",
            transaction_id="TXN-1",
        )
        PaymentTransaction.objects.create(
            booking=self.booking_two,
            amount=Decimal("250.00"),
            payment_method="cash",
            status="pending",
            transaction_id="TXN-2",
        )

    def test_dashboard_requires_staff_access(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_dashboard_statistics_use_actual_records(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["today_revenue"], Decimal("500.00"))
        self.assertEqual(response.context["today_bookings"], 2)
        self.assertEqual(response.context["active_sessions"], 2)
        self.assertEqual(response.context["total_customers"], 2)
        self.assertEqual(response.context["pending_payments"], 1)
        self.assertEqual(response.context["monthly_revenue"], Decimal("500.00"))
