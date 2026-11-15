from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from .models import ContactMessage, Game


class GameModelTests(TestCase):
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

    def test_contact_form_rejects_invalid_email_and_saves_valid_message(self):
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
        self.assertEqual(ContactMessage.objects.count(), 1)
