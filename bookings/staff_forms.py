from datetime import datetime
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from games.models import Game, business_phone_validator
from payments.models import PaymentTransaction

from .models import Booking


User = get_user_model()


class OfflineBookingForm(forms.Form):
    customer = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        empty_label="New walk-in customer",
    )
    customer_name = forms.CharField(max_length=150, required=False)
    mobile = forms.CharField(
        max_length=20,
        required=False,
        validators=[business_phone_validator],
    )
    email = forms.EmailField(required=False)
    game = forms.ModelChoiceField(queryset=Game.objects.none())
    booking_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    start_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}))
    duration_hours = forms.DecimalField(
        min_value=Decimal("0.5"),
        max_digits=4,
        decimal_places=1,
        widget=forms.NumberInput(attrs={"min": "0.5", "step": "0.5"}),
    )
    units = forms.IntegerField(min_value=1, initial=1)
    payment_method = forms.ChoiceField(choices=PaymentTransaction.PAYMENT_METHOD_CHOICES)
    amount_received = forms.DecimalField(
        min_value=Decimal("0.00"),
        max_digits=10,
        decimal_places=2,
        initial=Decimal("0.00"),
    )
    transaction_reference = forms.CharField(max_length=120, required=False)
    notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = User.objects.filter(
            is_active=True,
            is_staff=False,
            is_superuser=False,
        ).order_by("username")
        self.fields["game"].queryset = Game.objects.filter(status="active")

    def clean(self):
        cleaned_data = super().clean()
        customer = cleaned_data.get("customer")
        customer_name = cleaned_data.get("customer_name", "").strip()
        mobile = cleaned_data.get("mobile", "").strip()
        game = cleaned_data.get("game")
        booking_date = cleaned_data.get("booking_date")
        start_time = cleaned_data.get("start_time")
        duration_hours = cleaned_data.get("duration_hours")
        units = cleaned_data.get("units")
        amount_received = cleaned_data.get("amount_received")

        if not customer and (not customer_name or not mobile):
            self.add_error(
                None,
                "Select an existing customer or enter a customer name and mobile number.",
            )
        if booking_date and booking_date < timezone.localdate():
            self.add_error("booking_date", "Booking date must be today or in the future.")
        if booking_date and start_time:
            start_datetime = timezone.make_aware(
                datetime.combine(booking_date, start_time),
                timezone.get_current_timezone(),
            )
            if start_datetime <= timezone.now():
                self.add_error("start_time", "Booking start time must be in the future.")

        if game and duration_hours is not None:
            if duration_hours % Decimal("0.5"):
                self.add_error(
                    "duration_hours",
                    "Duration must use 30-minute increments.",
                )
            minutes = duration_hours * 60
            if minutes < game.min_duration or minutes > game.max_duration:
                self.add_error(
                    "duration_hours",
                    f"Choose a duration between {game.min_duration} and {game.max_duration} minutes.",
                )
        if game and units is not None and units > game.equipment_units:
            self.add_error("units", "Requested units exceed this game's capacity.")
        if (
            game
            and booking_date
            and start_time
            and duration_hours
            and units
            and not Booking.has_available_capacity(
                game.pk,
                booking_date,
                start_time,
                duration_hours,
                game.equipment_units,
                requested_units=units,
            )
        ):
            self.add_error(
                "booking_date",
                "There are not enough units available for this game slot.",
            )
        if game and duration_hours and units and amount_received is not None:
            total = (
                game.pricing_per_hour * duration_hours * units
            ).quantize(Decimal("0.01"))
            cleaned_data["calculated_price"] = total
            if amount_received > total:
                self.add_error(
                    "amount_received",
                    "Amount received cannot exceed the calculated booking price.",
                )
        if (
            amount_received
            and amount_received > 0
            and cleaned_data.get("payment_method") == "upi"
            and not cleaned_data.get("transaction_reference", "").strip()
        ):
            self.add_error(
                "transaction_reference",
                "Enter the UPI reference for a payment received.",
            )
        return cleaned_data


class OfflinePaymentForm(forms.Form):
    amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
    )
    payment_method = forms.ChoiceField(choices=PaymentTransaction.PAYMENT_METHOD_CHOICES)
    transaction_reference = forms.CharField(max_length=120, required=False)
    notes = forms.CharField(required=False, max_length=500)

    def __init__(self, *args, outstanding_amount, **kwargs):
        super().__init__(*args, **kwargs)
        self.outstanding_amount = outstanding_amount

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")
        if amount is not None and amount > self.outstanding_amount:
            self.add_error("amount", "Amount received cannot exceed the outstanding balance.")
        if (
            amount
            and amount > 0
            and cleaned_data.get("payment_method") == "upi"
            and not cleaned_data.get("transaction_reference", "").strip()
        ):
            self.add_error(
                "transaction_reference",
                "Enter the UPI transaction reference.",
            )
        return cleaned_data
