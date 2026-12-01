from datetime import timedelta

from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.models import CustomerProfile
from bookings.models import Booking
from games.forms import BusinessSettingsForm
from games.models import BusinessSettings, Game
from payments.models import PaymentTransaction


@staff_member_required
@permission_required(
    ("bookings.view_booking", "payments.view_paymenttransaction", "games.view_game"),
    raise_exception=True,
)
def dashboard_overview(request):
    today = timezone.localdate()
    bookings = Booking.objects.select_related("game", "user")
    today_bookings = bookings.filter(booking_date=today)
    successful_transactions = PaymentTransaction.objects.filter(status="successful")
    total_revenue = successful_transactions.filter(created_at__date=today).aggregate(total=Sum("amount"))["total"] or 0
    current_month_revenue = successful_transactions.filter(created_at__month=today.month, created_at__year=today.year).aggregate(total=Sum("amount"))["total"] or 0
    max_duration = Game.objects.aggregate(max_duration=Max("max_duration"))["max_duration"] or 0
    active_candidates = bookings.filter(
        status__in=["confirmed", "checked_in"],
        booking_date__gte=today - timedelta(minutes=max_duration),
        booking_date__lte=today,
    )
    now = timezone.now()
    active_sessions = sum(
        booking.start_datetime <= now < booking.end_datetime
        for booking in active_candidates
    )
    total_tables = sum(game.equipment_units for game in Game.objects.all())
    available_tables = max(total_tables - active_sessions, 0)
    occupied_tables = max(active_sessions, 0)
    total_customers = CustomerProfile.objects.filter(
        user__is_staff=False,
        user__is_superuser=False,
    ).count()
    pending_payments = bookings.filter(payment_status="unpaid").count()
    recent_bookings = bookings.order_by("-created_at")[:5]
    recent_transactions = PaymentTransaction.objects.select_related("booking__user", "booking__game").order_by("-created_at")[:5]
    popular_games = Game.objects.annotate(booking_count=Count("bookings")).order_by("-booking_count")[:5]

    context = {
        "today": today,
        "can_manage_business_settings": (
            request.user.is_superuser
            or request.user.has_perm("games.change_businesssettings")
        ),
        "today_revenue": total_revenue,
        "today_bookings": today_bookings.count(),
        "active_sessions": active_sessions,
        "available_tables": available_tables,
        "occupied_tables": occupied_tables,
        "total_customers": total_customers,
        "pending_payments": pending_payments,
        "monthly_revenue": current_month_revenue,
        "recent_bookings": recent_bookings,
        "recent_transactions": recent_transactions,
        "popular_games": popular_games,
    }
    return render(request, "dashboard/dashboard.html", context)


@staff_member_required
@permission_required("bookings.view_booking", raise_exception=True)
def dashboard_bookings(request):
    queryset = Booking.objects.select_related("game", "user").order_by("-created_at")
    search = request.GET.get("q", "")
    status = request.GET.get("status")
    allowed_statuses = {choice[0] for choice in Booking.STATUS_CHOICES}
    if status and status not in allowed_statuses:
        status = None
    if search:
        queryset = queryset.filter(Q(booking_code__icontains=search) | Q(game__name__icontains=search))
    if status:
        queryset = queryset.filter(status=status)
    paginator = Paginator(queryset, 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    context = {
        "bookings": page_obj,
        "search": search,
        "selected_status": status or "",
        "booking_status_choices": Booking.STATUS_CHOICES,
    }
    return render(request, "dashboard/bookings.html", context)


@staff_member_required
@permission_required("games.view_game", raise_exception=True)
def dashboard_games(request):
    queryset = Game.objects.all().order_by("-created_at")
    search = request.GET.get("q", "")
    status = request.GET.get("status")
    allowed_statuses = {choice[0] for choice in Game.STATUS_CHOICES}
    if status and status not in allowed_statuses:
        status = None
    if search:
        queryset = queryset.filter(name__icontains=search)
    if status:
        queryset = queryset.filter(status=status)
    paginator = Paginator(queryset, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {"games": page_obj, "search": search, "selected_status": status or ""}
    return render(request, "dashboard/games.html", context)


@staff_member_required
@permission_required(
    ("payments.view_paymenttransaction", "bookings.view_booking"),
    raise_exception=True,
)
def dashboard_payments(request):
    queryset = PaymentTransaction.objects.select_related("booking__user", "booking__game").order_by("-created_at")
    search = request.GET.get("q", "")
    if search:
        queryset = queryset.filter(booking__booking_code__icontains=search)
    paginator = Paginator(queryset, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {"transactions": page_obj, "search": search}
    return render(request, "dashboard/payments.html", context)


@login_required
def dashboard_business_settings(request):
    if not (
        request.user.is_superuser
        or (
            request.user.is_staff
            and request.user.has_perm("games.change_businesssettings")
        )
    ):
        raise PermissionDenied

    business = BusinessSettings.objects.filter(is_active=True).first()
    if business is None:
        messages.error(
            request,
            "No active Business Settings record exists. Create one in Django admin before editing.",
        )
        return redirect("dashboard")

    if request.method == "POST":
        form = BusinessSettingsForm(request.POST, instance=business)
        if form.is_valid():
            with transaction.atomic():
                business = form.save()
                LogEntry.objects.create(
                    user_id=request.user.pk,
                    content_type=ContentType.objects.get_for_model(business),
                    object_id=str(business.pk),
                    object_repr=str(business),
                    action_flag=CHANGE,
                    change_message="Updated Business Settings from the dashboard.",
                )
            messages.success(request, "Business settings have been updated.")
            return redirect("dashboard_business_settings")
    else:
        form = BusinessSettingsForm(instance=business)

    return render(request, "dashboard/business_settings.html", {"form": form})
