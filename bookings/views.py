import secrets

from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.contenttypes.models import ContentType
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import CustomerProfile
from games.models import Game
from payments.models import PaymentTransaction

from .forms import BookingForm
from .models import Booking
from .staff_forms import OfflineBookingForm


User = get_user_model()


@login_required
def booking_page(request):
    initial_game = request.GET.get("game")
    initial = {"submission_key": secrets.token_urlsafe(32)}
    if initial_game:
        initial["game"] = initial_game
    form = BookingForm(
        request.POST or None,
        initial=initial,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        submission_key = form.cleaned_data["submission_key"]
        if not submission_key:
            form.add_error("submission_key", "Refresh the booking form and try again.")
        else:
            try:
                with transaction.atomic():
                    booking = form.save(commit=False)
                    booking.user = request.user
                    booking.created_by = request.user
                    booking.booking_code = Booking.generate_booking_code()
                    booking.submission_key = submission_key
                    booking.booking_source = "online"
                    booking.status = "pending_payment"
                    booking.payment_status = "pending"
                    booking.save()
            except ValidationError as error:
                for field, field_errors in error.message_dict.items():
                    form.add_error(
                        field if field in form.fields else None,
                        field_errors,
                    )
            except IntegrityError:
                if Booking.objects.filter(
                    user=request.user,
                    submission_key=submission_key,
                ).exists():
                    form.add_error(
                        "submission_key",
                        "This booking request has already been submitted.",
                    )
                else:
                    raise
            else:
                messages.success(request, "Your booking has been requested successfully.")
                return redirect("my_bookings")
    return render(
        request,
        "booking.html",
        {
            "form": form,
            "business_timezone": timezone.get_current_timezone_name(),
        },
    )


@login_required
def my_bookings(request):
    bookings = (
        Booking.objects.filter(user=request.user)
        .select_related("game")
        .prefetch_related("payments")
        .order_by("-booking_date", "-start_time")
    )
    return render(
        request,
        "my_bookings.html",
        {
            "bookings": bookings,
            "upi_test_mode_enabled": (
                settings.UPI_TEST_MODE_ENABLED and bool(settings.UPI_ID)
            ),
        },
    )


@login_required
def booking_detail(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.filter(user=request.user)
        .select_related("game")
        .prefetch_related("payments"),
        pk=booking_id,
    )
    return render(request, "booking_detail.html", {"booking": booking})


@login_required
@require_POST
def cancel_booking(request, booking_id):
    with transaction.atomic():
        booking = get_object_or_404(
            Booking.objects.select_for_update(),
            pk=booking_id,
            user=request.user,
        )
        try:
            booking.cancel(actor=request.user)
            if booking.payment_status == "refund_pending":
                paid_payments = PaymentTransaction.objects.filter(
                    booking=booking,
                    status="successful",
                )
                for paid_payment in paid_payments:
                    paid_payment.request_refund(reason="Customer cancelled booking.")
        except ValidationError as error:
            messages.error(request, error.messages[0])
            return redirect("my_bookings")
    messages.success(request, "Your booking has been cancelled.")
    return redirect("my_bookings")


@staff_member_required
@permission_required(
    ("bookings.add_booking", "bookings.view_booking"),
    raise_exception=True,
)
def create_offline_booking(request):
    form = OfflineBookingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                game = Game.objects.select_for_update().get(
                    pk=form.cleaned_data["game"].pk,
                    status="active",
                )
                customer = form.cleaned_data["customer"]
                if customer is None:
                    mobile = form.cleaned_data["mobile"].strip()
                    profile = (
                        CustomerProfile.objects.select_related("user")
                        .filter(
                            phone=mobile,
                            user__is_staff=False,
                            user__is_superuser=False,
                        )
                        .first()
                    )
                    if profile:
                        customer = profile.user
                    else:
                        customer = User(
                            username=f"walkin_{secrets.token_hex(8)}",
                            first_name=form.cleaned_data["customer_name"].strip(),
                            email=form.cleaned_data["email"].strip(),
                            is_active=False,
                        )
                        customer.set_unusable_password()
                        customer.save()
                        profile, _ = CustomerProfile.objects.get_or_create(
                            user=customer,
                            defaults={"phone": mobile},
                        )
                        if not profile.phone:
                            profile.phone = mobile
                            profile.save(update_fields=["phone"])

                booking = Booking(
                    booking_code=Booking.generate_booking_code(),
                    user=customer,
                    created_by=request.user,
                    game=game,
                    booking_source="offline",
                    booking_date=form.cleaned_data["booking_date"],
                    start_time=form.cleaned_data["start_time"],
                    duration_hours=form.cleaned_data["duration_hours"],
                    units=form.cleaned_data["units"],
                    status="confirmed",
                    payment_status="pending",
                    notes=form.cleaned_data["notes"],
                )
                booking.save()
                amount_received = form.cleaned_data["amount_received"]
                if amount_received > 0:
                    PaymentTransaction.record_offline_payment(
                        booking=booking,
                        amount=amount_received,
                        payment_method=form.cleaned_data["payment_method"],
                        actor=request.user,
                        transaction_id=form.cleaned_data[
                            "transaction_reference"
                        ],
                        notes=form.cleaned_data["notes"],
                    )
        except ValidationError as error:
            if hasattr(error, "message_dict"):
                for field, errors in error.message_dict.items():
                    form.add_error(field if field in form.fields else None, errors)
            else:
                form.add_error(None, error.messages[0])
        else:
            messages.success(
                request,
                f"Walk-in booking {booking.booking_code} was created.",
            )
            return redirect("dashboard_bookings")

    cleaned_data = getattr(form, "cleaned_data", {})
    return render(
        request,
        "dashboard/offline_booking_form.html",
        {
            "form": form,
            "calculated_price": cleaned_data.get("calculated_price"),
            "price_calculated": "calculated_price" in cleaned_data,
        },
    )


@staff_member_required
@permission_required("bookings.change_booking", raise_exception=True)
@require_POST
def manage_booking_session(request, booking_id):
    with transaction.atomic():
        booking = get_object_or_404(
            Booking.objects.select_for_update().select_related("game", "user"),
            pk=booking_id,
        )
        action = request.POST.get("action")
        try:
            if action == "start":
                booking.transition_to("in_progress")
                audit_message = "Session started by staff."
            elif action == "complete":
                booking.transition_to("completed")
                audit_message = "Session completed by staff."
            elif action == "cancel":
                reason = request.POST.get("reason", "").strip()
                if not reason:
                    raise ValidationError("A cancellation reason is required.")
                booking.cancel(actor=request.user, reason=reason)
                if booking.payment_status == "refund_pending":
                    for payment in PaymentTransaction.objects.filter(
                        booking=booking,
                        status="successful",
                    ):
                        payment.request_refund(reason=reason)
                audit_message = f"Cancelled by staff: {reason}"
            else:
                raise ValidationError("Choose a valid booking operation.")
        except ValidationError as error:
            messages.error(request, error.messages[0])
            return redirect("dashboard_bookings")

        LogEntry.objects.create(
            user_id=request.user.pk,
            content_type=ContentType.objects.get_for_model(booking),
            object_id=str(booking.pk),
            object_repr=str(booking),
            action_flag=CHANGE,
            change_message=audit_message,
        )
    messages.success(request, "Booking operation recorded.")
    return redirect("dashboard_bookings")
