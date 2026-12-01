from decimal import Decimal

from django import forms
from django.utils import timezone

from games.models import Game

from .models import Booking


class BookingForm(forms.ModelForm):
    submission_key = forms.CharField(
        max_length=64,
        required=False,
        widget=forms.HiddenInput(),
    )
    units = forms.IntegerField(
        min_value=1,
        initial=1,
        required=False,
        widget=forms.NumberInput(attrs={"min": "1", "step": "1"}),
    )

    class Meta:
        model = Booking
        fields = [
            "game",
            "booking_date",
            "start_time",
            "duration_hours",
            "units",
            "players",
            "notes",
            "submission_key",
        ]
        widgets = {
            "booking_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "duration_hours": forms.NumberInput(attrs={"step": "0.5", "min": "0.5"}),
            "units": forms.NumberInput(attrs={"min": "1", "step": "1"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["game"].queryset = Game.objects.filter(status="active")

    def clean_submission_key(self):
        submission_key = self.cleaned_data.get("submission_key", "").strip()
        if (
            submission_key
            and self.user
            and Booking.objects.filter(
                user=self.user,
                submission_key=submission_key,
            ).exists()
        ):
            raise forms.ValidationError(
                "This booking request has already been submitted."
            )
        return submission_key

    def clean_booking_date(self):
        booking_date = self.cleaned_data["booking_date"]
        if booking_date < timezone.localdate():
            raise forms.ValidationError("Booking date must be today or in the future.")
        return booking_date

    def clean_players(self):
        players = self.cleaned_data.get("players")
        if players is not None and players < 1:
            raise forms.ValidationError("At least one player is required.")
        return players

    def clean_units(self):
        units = self.cleaned_data.get("units")
        return units or 1

    def clean_duration_hours(self):
        duration_hours = self.cleaned_data.get("duration_hours")
        if duration_hours is None:
            return duration_hours
        if float(duration_hours) < 0.5:
            raise forms.ValidationError("Duration must be at least 30 minutes.")
        if duration_hours % Decimal("0.5"):
            raise forms.ValidationError("Duration must use 30-minute increments.")
        return duration_hours

    def clean(self):
        cleaned_data = super().clean()
        game = cleaned_data.get("game")
        booking_date = cleaned_data.get("booking_date")
        start_time = cleaned_data.get("start_time")
        duration_hours = cleaned_data.get("duration_hours")
        units = cleaned_data.get("units")
        if game and duration_hours:
            total_minutes = float(duration_hours) * 60
            if total_minutes < game.min_duration:
                raise forms.ValidationError(
                    f"Minimum booking duration for {game.name} is {game.min_duration} minutes."
                )
            if total_minutes > game.max_duration:
                raise forms.ValidationError(
                    f"Maximum booking duration for {game.name} is {game.max_duration} minutes."
                )
        if game and booking_date and start_time and duration_hours and units:
            if not Booking.has_available_capacity(
                game.pk,
                booking_date,
                start_time,
                duration_hours,
                game.equipment_units,
                requested_units=units,
                exclude_booking_id=self.instance.pk,
            ):
                raise forms.ValidationError(
                    "There are not enough units available for this game slot."
                )
        return cleaned_data
