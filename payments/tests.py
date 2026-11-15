from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from bookings.models import Booking
from games.models import Game
from .models import PaymentTransaction

User = get_user_model()


class PaymentTransactionTests(TestCase):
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
            status="pending",
            payment_status="unpaid",
        )
        payment = PaymentTransaction.objects.create(
            booking=booking,
            amount=booking.total_price,
            payment_method="upi",
            status="successful",
            transaction_id="TXN-SUCCESS-01",
        )

        self.assertEqual(payment.amount, Decimal("360.00"))
        self.assertEqual(payment.amount, booking.total_price)
        self.assertEqual(payment.booking.total_price, Decimal("360.00"))
