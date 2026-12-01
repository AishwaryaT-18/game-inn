from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import RegistrationForm

User = get_user_model()


class AccountFlowTests(TestCase):
    def test_login_rate_limit_counts_failed_posts_not_page_views(self):
        cache.clear()
        self.addCleanup(cache.clear)

        for _ in range(8):
            self.assertEqual(self.client.get(reverse("login")).status_code, 200)

        for _ in range(6):
            response = self.client.post(
                reverse("login"),
                {"username": "missing-user", "password": "WrongPassword123!"},
            )
            self.assertEqual(response.status_code, 200)

        blocked_response = self.client.post(
            reverse("login"),
            {"username": "missing-user", "password": "WrongPassword123!"},
        )
        self.assertEqual(blocked_response.status_code, 302)
        self.assertRedirects(blocked_response, reverse("login"), fetch_redirect_response=False)

    def test_registration_creates_customer_profile_and_logs_user_in(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "newcustomer",
                "first_name": "New",
                "last_name": "Customer",
                "email": "newcustomer@example.com",
                "phone": "+919900000001",
                "address": "JP Nagar, Bengaluru",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="newcustomer")
        self.assertTrue(user.is_authenticated)
        self.assertTrue(hasattr(user, "customer_profile"))
        self.assertEqual(user.customer_profile.phone, "+919900000001")

    def test_login_and_logout_work(self):
        user = User.objects.create_user(
            username="customer1",
            email="customer1@example.com",
            password="StrongPass123!",
        )
        response = self.client.post(
            reverse("login"),
            {"username": "customer1", "password": "StrongPass123!"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertEqual(response.redirect_chain[-1][0], reverse("home"))
        logout_response = self.client.post(reverse("logout"), follow=True)
        self.assertFalse(logout_response.wsgi_request.user.is_authenticated)

    def test_registration_form_validation_catches_invalid_data(self):
        form = RegistrationForm(
            data={
                "username": "c",
                "first_name": "A",
                "last_name": "B",
                "email": "bad-email",
                "phone": "123",
                "address": "",
                "password1": "short",
                "password2": "short",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)
        self.assertIn("password2", form.errors)

    def test_registration_rejects_duplicate_email_case_insensitively(self):
        User.objects.create_user(
            username="existing",
            email="existing@example.com",
            password="StrongPass123!",
        )
        form = RegistrationForm(
            data={
                "username": "another",
                "first_name": "Another",
                "last_name": "Customer",
                "email": "EXISTING@example.com",
                "phone": "",
                "address": "",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        DEFAULT_FROM_EMAIL="noreply@example.com",
    )
    def test_password_reset_emails_link_to_reset_page(self):
        User.objects.create_user(
            username="reset-customer",
            email="reset@example.com",
            password="StrongPass123!",
        )
        response = self.client.post(
            reverse("password_reset"),
            {"email": "reset@example.com"},
        )
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("reset@example.com", mail.outbox[0].to)
        self.assertIn("/reset/", mail.outbox[0].body)

    def test_profile_page_displays_saved_customer_details(self):
        user = User.objects.create_user(
            username="profile-customer",
            first_name="Profile",
            last_name="Customer",
            email="profile@example.com",
            password="StrongPass123!",
        )
        user.customer_profile.phone = "+919900000002"
        user.customer_profile.address = "Bengaluru"
        user.customer_profile.save()
        self.client.force_login(user)

        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "profile@example.com")
        self.assertContains(response, "+919900000002")
        self.assertContains(response, "Bengaluru")

    def test_password_reset_page_shows_delivery_guidance(self):
        response = self.client.get(reverse("password_reset_done"))
        self.assertContains(response, "printed in the server terminal")
