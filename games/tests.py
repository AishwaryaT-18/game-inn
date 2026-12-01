from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import BusinessSettingsForm
from .models import BusinessSettings, ContactMessage, Game


class GameModelTests(TestCase):
    def test_business_settings_form_validates_contact_fields(self):
        form = BusinessSettingsForm(
            data={
                "business_name": "Game Inn",
                "phone": "not a phone",
                "email": "not-an-email",
                "whatsapp_phone": "9876543210",
                "address": "Bengaluru",
                "map_link": "not-a-url",
                "contact_description": "Contact us.",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("phone", form.errors)
        self.assertIn("email", form.errors)
        self.assertIn("whatsapp_phone", form.errors)
        self.assertIn("map_link", form.errors)

    def test_public_pages_use_saved_business_contact_details(self):
        BusinessSettings.objects.create(
            business_name="Game Inn Bengaluru",
            phone="+91 98765-43210",
            email="contact@example.com",
            whatsapp_phone="+919876543210",
            address="Bengaluru",
            map_link="https://maps.google.com/?q=Game+Inn",
            contact_description="We are happy to help.",
        )

        for path in ("/", "/about/", "/contact/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Game Inn Bengaluru")
            self.assertContains(response, "tel:+919876543210")
            self.assertContains(response, "mailto:contact@example.com")
            self.assertContains(response, "https://wa.me/919876543210")

        contact_response = self.client.get("/contact/")
        self.assertContains(contact_response, "We are happy to help.")
        self.assertContains(contact_response, "https://maps.google.com/?q=Game+Inn")

    def test_public_pages_do_not_create_settings_when_none_exist(self):
        for path in ("/", "/about/", "/contact/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(BusinessSettings.objects.count(), 0)

    def test_only_one_active_business_settings_record_is_allowed(self):
        BusinessSettings.objects.create(business_name="Active settings")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BusinessSettings.objects.create(business_name="Duplicate active settings")

        inactive = BusinessSettings.objects.create(
            business_name="Retained inactive settings",
            is_active=False,
        )
        self.assertFalse(inactive.is_active)
        self.assertEqual(BusinessSettings.objects.filter(is_active=True).count(), 1)

    def test_game_creation_uses_slug_and_active_status(self):
        image = SimpleUploadedFile("snooker.jpg", b"fake-image-content", content_type="image/jpeg")
        game = Game.objects.create(
            name="Snooker Pro",
            category="snooker",
            description="Premium tournament-grade tables.",
            image=image,
            equipment_units=3,
            pricing_per_hour=Decimal("350.00"),
            min_duration=60,
            max_duration=180,
            status="active",
            is_featured=True,
        )
        self.assertEqual(game.slug, "snooker-pro")
        self.assertTrue(game.is_featured)
        self.assertEqual(game.status, "active")

    def test_game_validation_rejects_negative_price_and_invalid_durations(self):
        image = SimpleUploadedFile("pool.jpg", b"fake-image-content", content_type="image/jpeg")
        with self.assertRaises(Exception):
            Game.objects.create(
                name="Pool Deluxe",
                category="pool",
                description="Bad pricing.",
                image=image,
                equipment_units=1,
                pricing_per_hour=Decimal("-10.00"),
                min_duration=20,
                max_duration=60,
            )

    def test_public_pages_resolve_without_url_errors(self):
        routes = [
            "/",
            "/about/",
            "/games/",
            "/gallery/",
            "/contact/",
            "/login/",
            "/register/",
        ]
        for path in routes:
            response = self.client.get(path)
            self.assertIn(response.status_code, [200, 302])

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        EMAIL_HOST="smtp.gmail.com",
        EMAIL_HOST_USER="sender@gmail.com",
        EMAIL_HOST_PASSWORD="test-app-password",
        CONTACT_NOTIFICATION_EMAIL="notifications@gmail.com",
    )
    def test_contact_form_rejects_invalid_email_and_saves_valid_message(self):
        mail.outbox = []
        invalid_response = self.client.post(
            "/contact/",
            {
                "name": "Test Customer",
                "email": "not-an-email",
                "phone": "",
                "message": "Please call me back.",
            },
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertIn("email", invalid_response.context["form"].errors)
        self.assertEqual(ContactMessage.objects.count(), 0)

        valid_response = self.client.post(
            "/contact/",
            {
                "name": "Test Customer",
                "email": "test@example.com",
                "phone": "+919900000003",
                "message": "Please call me back.",
            },
            follow=True,
        )
        self.assertEqual(valid_response.status_code, 200)
        self.assertContains(valid_response, "Your message has been received.")
        self.assertEqual(ContactMessage.objects.count(), 1)

    def test_inactive_game_detail_is_not_publicly_available(self):
        game = Game.objects.create(
            name="Inactive Game",
            category="pool",
            description="Not currently available.",
            image=None,
            equipment_units=1,
            pricing_per_hour=Decimal("100.00"),
            min_duration=30,
            max_duration=120,
            status="inactive",
        )

        response = self.client.get(reverse("game_detail", args=[game.slug]))

        self.assertEqual(response.status_code, 404)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_HOST_USER="sender@gmail.com",
    EMAIL_HOST_PASSWORD="test-app-password",
    CONTACT_NOTIFICATION_EMAIL="notifications@gmail.com",
)
class ContactFormEmailTests(TestCase):
    def setUp(self):
        mail.outbox = []
        self.form_data = {
            "name": "Test Customer",
            "email": "test@example.com",
            "phone": "+919900000003",
            "message": "Please call me back.",
        }

    def test_valid_submission_saves_message_and_sends_notification(self):
        response = self.client.post("/contact/", self.form_data, follow=True)

        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        notification = mail.outbox[0]
        self.assertEqual(notification.to, ["notifications@gmail.com"])
        self.assertEqual(notification.from_email, "sender@gmail.com")
        self.assertEqual(notification.reply_to, ["test@example.com"])
        for detail in self.form_data.values():
            self.assertIn(detail, notification.body)
        self.assertContains(response, "Your message has been received.")

    def test_invalid_submission_does_not_save_or_send_notification(self):
        invalid_data = {**self.form_data, "email": "not-an-email"}

        response = self.client.post("/contact/", invalid_data)

        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(ContactMessage.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_get_does_not_send_notification(self):
        response = self.client.get("/contact/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    @patch("games.views.EmailMessage.send", side_effect=OSError("SMTP unavailable"))
    def test_email_failure_keeps_message_and_does_not_report_success(
        self,
        send_email,
    ):
        response = self.client.post("/contact/", self.form_data, follow=True)

        self.assertEqual(ContactMessage.objects.count(), 1)
        send_email.assert_called_once_with(fail_silently=False)
        self.assertContains(
            response,
            "Your message has been received, but we could not send the email notification.",
        )
        self.assertNotContains(
            response,
            "Your message has been received. We will get back to you soon.",
        )
