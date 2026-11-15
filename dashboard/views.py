from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import render
from django.utils import timezone

from bookings.models import Booking
from games.models import Game
from payments.models import PaymentTransaction


@staff_member_required
def dashboard_overview(request):
    today = timezone.localdate()
    bookings = Booking.objects.select_related("game", "user")
    today_bookings = bookings.filter(booking_date=today)
    successful_transactions = PaymentTransaction.objects.filter(status="successful")
    total_revenue = successful_transactions.filter(created_at__date=today).aggregate(total=Sum("amount"))["total"] or 0
    current_month_revenue = successful_transactions.filter(created_at__month=today.month, created_at__year=today.year).aggregate(total=Sum("amount"))["total"] or 0
    active_sessions = bookings.filter(status__in=["confirmed", "checked_in"]).count()
    total_tables = sum(game.equipment_units for game in Game.objects.all())
    available_tables = max(total_tables - active_sessions, 0)
    occupied_tables = max(active_sessions, 0)
    total_customers = bookings.values("user").distinct().count()
    pending_payments = bookings.filter(payment_status="unpaid").count()
    recent_bookings = bookings.order_by("-created_at")[:5]
    recent_transactions = PaymentTransaction.objects.select_related("booking__user", "booking__game").order_by("-created_at")[:5]
    popular_games = Game.objects.annotate(booking_count=Count("bookings")).order_by("-booking_count")[:5]

    context = {
        "today": today,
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
def dashboard_payments(request):
    queryset = PaymentTransaction.objects.select_related("booking__user", "booking__game").order_by("-created_at")
    search = request.GET.get("q", "")
    if search:
        queryset = queryset.filter(booking__booking_code__icontains=search)
    paginator = Paginator(queryset, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {"transactions": page_obj, "search": search}
    return render(request, "dashboard/payments.html", context)
