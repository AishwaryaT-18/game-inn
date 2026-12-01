from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.core.cache import cache
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import RegistrationForm
from .models import CustomerProfile


def _safe_next_url(request, fallback_url):
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host(), *getattr(settings, "ALLOWED_HOSTS", [])}):
        return next_url
    return fallback_url


def _rate_limited(request, key_prefix, limit=5, window_seconds=300, *, increment=False):
    client_ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "unknown")).split(",")[0].strip()
    cache_key = f"auth:{key_prefix}:{client_ip}"
    tries = cache.get(cache_key, 0)
    if tries >= limit:
        return True
    if increment and not cache.add(cache_key, 1, window_seconds):
        try:
            cache.incr(cache_key)
        except ValueError:
            cache.add(cache_key, 1, window_seconds)
    return False


class LoginView(DjangoLoginView):
    template_name = "registration/login.html"

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST" and _rate_limited(
            request, "login", limit=6, window_seconds=300
        ):
            messages.error(request, "Too many failed login attempts. Please try again later.")
            return redirect("login")
        return super().dispatch(request, *args, **kwargs)

    def form_invalid(self, form):
        _rate_limited(
            self.request,
            "login",
            limit=6,
            window_seconds=300,
            increment=True,
        )
        response = super().form_invalid(form)
        if self.request.method == "POST":
            messages.error(self.request, "Invalid username or password.")
        return response

    def get_success_url(self):
        return _safe_next_url(self.request, super().get_success_url())


def register_view(request):
    if request.method == "POST":
        if _rate_limited(
            request,
            "register",
            limit=5,
            window_seconds=600,
            increment=True,
        ):
            messages.error(request, "Too many registrations from this device. Please try again later.")
            return redirect("register")
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome to Game Inn! Your account has been created.")
            return redirect(_safe_next_url(request, "home"))
    else:
        form = RegistrationForm()
    return render(request, "registration/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect("login")


@login_required
def profile_view(request):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    return render(
        request,
        "registration/profile.html",
        {"user": request.user, "customer_profile": profile},
    )
