from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from payments.models import PaymentTransaction

from .forms import BookingForm
from .models import Booking


@login_required
def booking_page(request):
    initial_game = request.GET.get("game")
    form = BookingForm(request.POST or None, initial={"game": initial_game} if initial_game else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            booking = form.save(commit=False)
            booking.user = request.user
            booking.booking_code = Booking.generate_booking_code()
            booking.status = "pending"
            booking.payment_status = "unpaid"
            booking.save()
            PaymentTransaction.objects.create(
                booking=booking,
                amount=booking.total_price,
                payment_method="cash",
                status="pending",
                notes="Awaiting payment confirmation",
            )
        messages.success(request, "Your booking has been requested successfully.")
        return redirect("my_bookings")
    return render(request, "booking.html", {"form": form})


@login_required
def my_bookings(request):
    bookings = Booking.objects.filter(user=request.user).select_related("game").order_by("-booking_date", "-start_time")
    return render(request, "my_bookings.html", {"bookings": bookings})


@login_required
@require_POST
def cancel_booking(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id, user=request.user)
    booking.cancel()
    booking.save(update_fields=["status", "updated_at"])
    messages.success(request, "Your booking has been cancelled.")
    return redirect("my_bookings")
