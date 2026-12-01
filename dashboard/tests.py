from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from games.models import BusinessSettings, Game
from payments.models import PaymentTransaction

User = get_user_model()


class DashboardAnalyticsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staffuser", password="StrongPass123!", is_staff=True)
        dashboard_permissions = Permission.objects.filter(
            content_type__app_label__in=("bookings", "games", "payments"),
            codename__in=("view_booking", "view_game", "view_paymenttransaction"),
        )
        self.staff.user_permissions.add(*dashboard_permissions)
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
        booking_creation_now = timezone.make_aware(
            datetime.combine(date.today(), time(17, 0)),
            timezone.get_current_timezone(),
        )
        with patch("bookings.models.timezone.now", return_value=booking_creation_now):
            self.booking_one = Booking.objects.create(
                booking_code="GI-DASH-001",
                user=self.customer,
                game=self.game,
                booking_date=date.today(),
                start_time="18:00",
                duration_hours=2,
                players=2,
                total_price=Decimal("500.00"),
                status="pending_payment",
                payment_status="pending",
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
                booking_source="offline",
                payment_status="unpaid",
            )
        self.payment_one = PaymentTransaction.objects.create(
            booking=self.booking_one,
            amount=Decimal("500.00"),
            payment_method="upi",
            status="verification_pending",
            transaction_id="TXN-1",
        )
        self.payment_one.mark_paid(actor=self.staff)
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
        now = timezone.make_aware(
            datetime.combine(date.today(), time(20, 30)),
            timezone.get_current_timezone(),
        )
        with patch("dashboard.views.timezone.now", return_value=now):
            response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["today_revenue"], Decimal("500.00"))
        self.assertEqual(response.context["today_bookings"], 2)
        self.assertEqual(response.context["active_sessions"], 1)
        self.assertEqual(response.context["total_customers"], 2)
        self.assertEqual(response.context["pending_payments"], 1)
        self.assertEqual(response.context["monthly_revenue"], Decimal("500.00"))

    def test_bookings_dashboard_lists_records_for_authorized_staff(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("dashboard_bookings"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.booking_one.booking_code)
        self.assertContains(response, self.booking_two.booking_code)

    def test_payment_status_source_and_date_filters(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("dashboard_payments"),
            {
                "status": "successful",
                "source": "online",
                "date": self.payment_one.created_at.date().isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["transactions"]), 1)
        self.assertContains(response, "TXN-1")
        self.assertNotContains(response, "TXN-2")

    def test_session_availability_filters_by_date_game_and_time(self):
        create_now = timezone.make_aware(
            datetime.combine(date.today(), time(17, 0)),
            timezone.get_current_timezone(),
        )
        with patch("bookings.models.timezone.now", return_value=create_now):
            Booking.objects.create(
                booking_code="GI-DASH-003",
                user=self.customer,
                game=self.game,
                booking_date=date.today(),
                start_time="19:00",
                duration_hours=1,
                status="confirmed",
                booking_source="offline",
                payment_status="pending",
            )
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("dashboard_availability"),
            {
                "date": date.today().isoformat(),
                "game": str(self.game.pk),
                "time": "19:30",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["online_count"], 1)
        self.assertEqual(response.context["offline_count"], 1)
        self.assertEqual(len(response.context["sessions"]), 2)

    def test_staff_without_dashboard_view_permissions_is_denied(self):
        limited_staff = User.objects.create_user(
            username="limitedstaff",
            password="StrongPass123!",
            is_staff=True,
        )
        self.client.force_login(limited_staff)

        for route in ("dashboard", "dashboard_bookings", "dashboard_games", "dashboard_payments"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)

    def test_business_settings_page_requires_authorized_staff(self):
        BusinessSettings.objects.create(
            business_name="Game Inn",
            phone="+919876543210",
            email="old@example.com",
            whatsapp_phone="+919876543210",
        )

        self.client.force_login(self.customer)
        self.assertEqual(
            self.client.get(reverse("dashboard_business_settings")).status_code,
            403,
        )

        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(reverse("dashboard_business_settings")).status_code,
            403,
        )

    def test_business_settings_redirects_when_no_active_record_exists(self):
        BusinessSettings.objects.create(
            business_name="Inactive settings",
            is_active=False,
        )
        permission = Permission.objects.get(
            content_type__app_label="games",
            codename="change_businesssettings",
        )
        self.staff.user_permissions.add(permission)
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("dashboard_business_settings"),
            {
                "business_name": "Should not be saved",
                "phone": "+919876543210",
                "email": "hello@example.com",
                "whatsapp_phone": "+919876543210",
                "address": "Bengaluru, India",
                "map_link": "https://maps.google.com/?q=Game+Inn",
                "contact_description": "Contact us.",
            },
            follow=True,
        )

        self.assertRedirects(response, reverse("dashboard"))
        self.assertContains(response, "No active Business Settings record exists.")
        self.assertEqual(BusinessSettings.objects.count(), 1)
        self.assertFalse(BusinessSettings.objects.filter(is_active=True).exists())
        self.assertFalse(
            BusinessSettings.objects.get(business_name="Inactive settings").is_active
        )

    def test_superuser_can_access_business_settings(self):
        BusinessSettings.objects.create(business_name="Game Inn")
        superuser = User.objects.create_superuser(
            username="adminuser",
            email="admin@example.com",
            password="StrongPass123!",
        )
        self.client.force_login(superuser)

        response = self.client.get(reverse("dashboard_business_settings"))

        self.assertEqual(response.status_code, 200)

    def test_authorized_staff_updates_settings_used_by_public_pages(self):
        BusinessSettings.objects.create(
            business_name="Game Inn",
            phone="+919876543210",
            email="old@example.com",
            whatsapp_phone="+919876543210",
        )
        permission = Permission.objects.get(
            content_type__app_label="games",
            codename="change_businesssettings",
        )
        self.staff.user_permissions.add(permission)
        self.client.force_login(self.staff)

        response = self.client.post(
            reverse("dashboard_business_settings"),
            {
                "business_name": "Game Inn Bengaluru",
                "phone": "+1 415-555-0123",
                "email": "hello@example.com",
                "whatsapp_phone": "+919686944325",
                "address": "Bengaluru, India",
                "map_link": "https://maps.google.com/?q=Game+Inn",
                "contact_description": "Call us for assistance.",
            },
        )

        self.assertRedirects(response, reverse("dashboard_business_settings"))
        self.assertEqual(BusinessSettings.objects.count(), 1)
        business = BusinessSettings.objects.get(is_active=True)
        self.assertEqual(business.phone, "+1 415-555-0123")
        self.assertEqual(business.email, "hello@example.com")
        self.assertEqual(business.whatsapp_phone, "+919686944325")
        self.assertTrue(
            LogEntry.objects.filter(
                user=self.staff,
                object_id=str(business.pk),
                action_flag=CHANGE,
            ).exists()
        )

        for path in ("/", "/contact/"):
            public_response = self.client.get(path)
            self.assertContains(public_response, "Game Inn Bengaluru")
            self.assertContains(public_response, "tel:+14155550123")
            self.assertContains(public_response, "mailto:hello@example.com")
            self.assertContains(public_response, "https://wa.me/919686944325")

        self.assertContains(
            self.client.get("/contact/"),
            "Call us for assistance.",
        )
