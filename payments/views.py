from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from bookings.models import Booking

from .forms import ManualRefundForm, UPISubmissionForm
from .models import PaymentTransaction
from bookings.staff_forms import OfflinePaymentForm


@login_required
def submit_upi_payment(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.select_related("game"),
        pk=booking_id,
        user=request.user,
    )
    if not settings.UPI_TEST_MODE_ENABLED or not settings.UPI_ID:
        messages.error(
            request,
            "Manual UPI testing is disabled or its merchant UPI ID is not configured.",
        )
        return redirect("my_bookings")
    if booking.status not in {"pending_payment", "pending"}:
        messages.error(request, "This booking is no longer awaiting payment.")
        return redirect("my_bookings")

    existing_submission = PaymentTransaction.objects.filter(
        booking=booking,
        status__in=("verification_pending", "successful"),
    ).exists()
    if existing_submission:
        messages.info(request, "A UPI submission already exists for this booking.")
        return redirect("my_bookings")

    form = UPISubmissionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                locked_booking = Booking.objects.select_for_update().get(
                    pk=booking.pk,
                    user=request.user,
                )
                if locked_booking.status not in {"pending_payment", "pending"}:
                    raise ValidationError("This booking is no longer awaiting payment.")
                if PaymentTransaction.objects.filter(
                    booking=locked_booking,
                    status__in=("verification_pending", "successful"),
                ).exists():
                    raise ValidationError(
                        "A UPI submission already exists for this booking."
                    )
                payment = PaymentTransaction.objects.create(
                    booking=locked_booking,
                    amount=locked_booking.total_price,
                    payment_method="upi",
                    status="verification_pending",
                    transaction_id=form.cleaned_data["transaction_id"],
                    notes="Manual UPI testing submission; staff verification required.",
                )
                locked_booking.transition_payment_to(
                    "verification_pending",
                    payment_transaction=payment,
                )
        except ValidationError as error:
            form.add_error(None, error.messages[0])
        except IntegrityError:
            form.add_error(
                "transaction_id",
                "This UPI reference has already been submitted.",
            )
        else:
            messages.success(
                request,
                "UPI reference submitted for staff verification. "
                "This is not an automated payment confirmation.",
            )
            return redirect("my_bookings")

    return render(
        request,
        "payments/submit_upi.html",
        {
            "booking": booking,
            "form": form,
            "upi_id": settings.UPI_ID,
            "merchant_name": settings.UPI_MERCHANT_NAME,
            "payment_instructions": settings.UPI_PAYMENT_INSTRUCTIONS,
            "manual_testing": True,
            "upi_payment_uri": (
                "upi://pay?"
                + urlencode(
                    {
                        "pa": settings.UPI_ID,
                        "pn": settings.UPI_MERCHANT_NAME,
                        "am": f"{booking.total_price:.2f}",
                        "cu": "INR",
                        "tn": booking.booking_code,
                    }
                )
            ),
        },
    )


@staff_member_required
@permission_required("payments.change_paymenttransaction", raise_exception=True)
@require_POST
def verify_upi_payment(request, payment_id):
    payment = get_object_or_404(
        PaymentTransaction.objects.select_related("booking__game", "booking__user"),
        pk=payment_id,
    )
    if payment.status != "verification_pending" or payment.payment_method != "upi":
        raise PermissionDenied("This payment is not awaiting UPI verification.")

    action = request.POST.get("action")
    try:
        if action == "verify":
            payment.mark_paid(actor=request.user)
            message = "Payment verified and booking confirmed."
        elif action == "reject":
            reason = request.POST.get("reason", "").strip()
            if not reason:
                raise ValidationError("A rejection reason is required.")
            payment.mark_failed(actor=request.user, reason=reason)
            message = "Payment submission rejected."
        else:
            raise ValidationError("Choose a valid payment action.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("dashboard_payments")

    LogEntry.objects.create(
        user_id=request.user.pk,
        content_type=ContentType.objects.get_for_model(payment),
        object_id=str(payment.pk),
        object_repr=str(payment),
        action_flag=CHANGE,
        change_message=message,
    )
    messages.success(request, message)
    return redirect("dashboard_payments")


@staff_member_required
@permission_required("payments.change_paymenttransaction", raise_exception=True)
@require_POST
def confirm_manual_refund(request, payment_id):
    payment = get_object_or_404(
        PaymentTransaction.objects.select_related("booking__game", "booking__user"),
        pk=payment_id,
        status__in=("refund_pending", "partially_refunded"),
    )
    form = ManualRefundForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors.as_text())
        return redirect("dashboard_payments")
    try:
        payment.mark_refunded(
            actor=request.user,
            refund_reference=form.cleaned_data["refund_reference"],
            reason=form.cleaned_data["reason"],
            refund_amount=form.cleaned_data["refund_amount"],
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("dashboard_payments")

    LogEntry.objects.create(
        user_id=request.user.pk,
        content_type=ContentType.objects.get_for_model(payment),
        object_id=str(payment.pk),
        object_repr=str(payment),
        action_flag=CHANGE,
        change_message=(
            f"Recorded manual refund {payment.refunded_amount} "
            f"({payment.refund_reference}): {form.cleaned_data['reason']}"
        ),
    )
    messages.success(request, "Manual refund recorded as completed.")
    return redirect("dashboard_payments")


@staff_member_required
@permission_required("payments.add_paymenttransaction", raise_exception=True)
def record_offline_payment(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.select_related("game", "user"),
        pk=booking_id,
        booking_source="offline",
    )
    if booking.status in {"cancelled", "expired"} or booking.outstanding_amount <= 0:
        messages.error(request, "This booking has no outstanding balance to record.")
        return redirect("dashboard_bookings")

    form = OfflinePaymentForm(
        request.POST or None,
        outstanding_amount=booking.outstanding_amount,
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                locked_booking = Booking.objects.select_for_update().get(
                    pk=booking.pk,
                    booking_source="offline",
                )
                PaymentTransaction.record_offline_payment(
                    booking=locked_booking,
                    amount=form.cleaned_data["amount"],
                    payment_method=form.cleaned_data["payment_method"],
                    actor=request.user,
                    transaction_id=form.cleaned_data["transaction_reference"],
                    notes=form.cleaned_data["notes"],
                )
        except ValidationError as error:
            if hasattr(error, "message_dict"):
                for field, errors in error.message_dict.items():
                    form.add_error(field if field in form.fields else None, errors)
            else:
                form.add_error(None, error.messages[0])
        else:
            messages.success(request, "Offline payment receipt recorded.")
            return redirect("dashboard_bookings")

    return render(
        request,
        "payments/offline_payment_form.html",
        {
            "booking": booking,
            "form": form,
        },
    )
