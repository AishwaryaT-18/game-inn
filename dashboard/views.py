from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import redirect, render
from django.utils.dateparse import parse_date, parse_time
from django.utils import timezone

from accounts.models import CustomerProfile
from bookings.models import Booking
from bookings.services import get_slot_availability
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
    active_candidates = bookings.filter(
        status__in=Booking.CAPACITY_STATUSES,
        booking_date__gte=today - timedelta(days=1),
        booking_date__lte=today,
    ).filter(
        Q(booking_source="offline")
        | Q(payment_status__in=Booking.CAPACITY_PAYMENT_STATUSES)
    )
    now = timezone.now()
    active_bookings = [
        booking
        for booking in active_candidates
        if booking.start_datetime <= now < booking.end_datetime
    ]
    active_sessions = len(active_bookings)
    total_tables = sum(game.equipment_units for game in Game.objects.all())
    occupied_tables = sum(booking.units for booking in active_bookings)
    available_tables = max(total_tables - occupied_tables, 0)
    total_customers = CustomerProfile.objects.filter(
        user__is_staff=False,
        user__is_superuser=False,
    ).count()
    pending_payments = bookings.filter(
        payment_status__in=("pending", "unpaid", "verification_pending")
    ).count()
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
    payment_status = request.GET.get("payment_status", "")
    allowed_payment_statuses = {
        value for value, _ in Booking.PAYMENT_STATUS_CHOICES
    }
    if payment_status in allowed_payment_statuses:
        queryset = queryset.filter(payment_status=payment_status)
    else:
        payment_status = ""
    game_filter = request.GET.get("game", "")
    if game_filter:
        try:
            game_id = int(game_filter)
        except ValueError:
            game_filter = ""
        else:
            if Game.objects.filter(pk=game_id).exists():
                queryset = queryset.filter(game_id=game_id)
            else:
                game_filter = ""
    source = request.GET.get("source", "")
    allowed_sources = {value for value, _ in Booking.SOURCE_CHOICES}
    if source in allowed_sources:
        queryset = queryset.filter(booking_source=source)
    else:
        source = ""
    date_filter = request.GET.get("date", "")
    parsed_date = parse_date(date_filter) if date_filter else None
    if parsed_date:
        queryset = queryset.filter(booking_date=parsed_date)
    else:
        date_filter = ""
    paginator = Paginator(queryset, 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    context = {
        "bookings": page_obj,
        "search": search,
        "selected_status": status or "",
        "booking_status_choices": Booking.STATUS_CHOICES,
        "payment_status_choices": Booking.PAYMENT_STATUS_CHOICES,
        "selected_payment_status": payment_status,
        "games": Game.objects.order_by("name"),
        "selected_game": game_filter,
        "selected_source": source,
        "booking_source_choices": Booking.SOURCE_CHOICES,
        "date_filter": date_filter,
        "can_create_offline_booking": (
            request.user.has_perm("bookings.add_booking")
            and request.user.has_perm("bookings.view_booking")
        ),
        "can_manage_bookings": request.user.has_perm("bookings.change_booking"),
        "can_record_offline_payments": request.user.has_perm(
            "payments.add_paymenttransaction"
        ),
        "now": timezone.now(),
    }
    return render(request, "dashboard/bookings.html", context)


@staff_member_required
@permission_required("bookings.view_booking", raise_exception=True)
def dashboard_availability(request):
    today = timezone.localdate()
    date_filter = request.GET.get("date", "")
    selected_date = parse_date(date_filter) if date_filter else today
    if selected_date is None:
        selected_date = today
        date_filter = ""

    time_filter = request.GET.get("time", "")
    selected_time = parse_time(time_filter) if time_filter else None
    if selected_time is None:
        time_filter = ""
    else:
        selected_slot = timezone.make_aware(
            datetime.combine(selected_date, selected_time),
            timezone.get_current_timezone(),
        )

    selected_game = request.GET.get("game", "")
    game_queryset = Game.objects.filter(status="active")
    games = list(game_queryset)
    if selected_game:
        try:
            selected_game_id = int(selected_game)
        except ValueError:
            selected_game = ""
        else:
            if not game_queryset.filter(pk=selected_game_id).exists():
                selected_game = ""
            else:
                game_queryset = game_queryset.filter(pk=selected_game_id)

    sessions = list(
        Booking.objects.select_related("game", "user")
        .filter(booking_date=selected_date)
        .order_by("start_time", "game__name")
    )
    if selected_game:
        sessions = [session for session in sessions if str(session.game_id) == selected_game]
    if selected_time:
        sessions = [
            session
            for session in sessions
            if session.start_datetime <= selected_slot < session.end_datetime
        ]

    now = timezone.now()
    rows = []
    for session in sessions:
        capacity = get_slot_availability(
            game=session.game,
            booking_date=session.booking_date,
            start_time=session.start_time,
            duration_hours=session.duration_hours,
        )
        rows.append(
            {
                "booking": session,
                "capacity": capacity["capacity"],
                "occupied": capacity["occupied_units"],
                "available": capacity["available_units"],
                "is_upcoming": (
                    session.status not in {"cancelled", "expired", "completed"}
                    and session.start_datetime > now
                ),
                "is_active": (
                    session.status not in {"cancelled", "expired", "completed"}
                    and session.start_datetime <= now < session.end_datetime
                    and session.consumes_capacity
                ),
                "is_completed": (
                    session.status == "completed"
                    or (
                        session.status not in {"cancelled", "expired"}
                        and session.end_datetime <= now
                    )
                ),
                "is_pending_payment": session.payment_status
                in {"pending", "unpaid", "verification_pending"},
                "is_cancelled": session.status == "cancelled",
            }
        )

    context = {
        "selected_date": selected_date,
        "date_filter": selected_date.isoformat(),
        "time_filter": time_filter,
        "selected_game": selected_game,
        "games": games,
        "sessions": rows,
        "online_count": sum(
            row["booking"].booking_source == "online" for row in rows
        ),
        "offline_count": sum(
            row["booking"].booking_source == "offline" for row in rows
        ),
        "upcoming_count": sum(row["is_upcoming"] for row in rows),
        "active_count": sum(row["is_active"] for row in rows),
        "completed_count": sum(row["is_completed"] for row in rows),
        "pending_payment_count": sum(row["is_pending_payment"] for row in rows),
        "cancelled_count": sum(row["is_cancelled"] for row in rows),
    }
    return render(request, "dashboard/availability.html", context)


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
    queryset = PaymentTransaction.objects.select_related(
        "booking__user",
        "booking__game",
        "verified_by",
    ).order_by("-created_at")
    search = request.GET.get("q", "")
    status = request.GET.get("status", "")
    source = request.GET.get("source", "")
    date_filter = request.GET.get("date", "")
    allowed_statuses = {value for value, _ in PaymentTransaction.PAYMENT_STATUS_CHOICES}
    allowed_sources = {value for value, _ in Booking.SOURCE_CHOICES}
    if search:
        queryset = queryset.filter(booking__booking_code__icontains=search)
    if status in allowed_statuses:
        queryset = queryset.filter(status=status)
    else:
        status = ""
    if source in allowed_sources:
        queryset = queryset.filter(booking__booking_source=source)
    else:
        source = ""
    parsed_date = parse_date(date_filter) if date_filter else None
    if parsed_date:
        queryset = queryset.filter(created_at__date=parsed_date)
    else:
        date_filter = ""
    paginator = Paginator(queryset, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {
        "transactions": page_obj,
        "search": search,
        "selected_status": status,
        "selected_source": source,
        "date_filter": date_filter,
        "payment_status_choices": PaymentTransaction.PAYMENT_STATUS_CHOICES,
        "booking_source_choices": Booking.SOURCE_CHOICES,
        "can_verify_payments": request.user.has_perm(
            "payments.change_paymenttransaction"
        ),
    }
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
