import json
import logging
import re
import smtplib
import urllib.error
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ContactForm
from .models import BusinessSettings, Game, GalleryImage


logger = logging.getLogger(__name__)

RESEND_EMAILS_URL = "https://api.resend.com/emails"


def _redact_resend_error_detail(detail, contact_message):
    sensitive_values = (
        contact_message.name,
        contact_message.email,
        contact_message.phone,
        contact_message.message,
        settings.RESEND_API_KEY,
        f"Bearer {settings.RESEND_API_KEY}" if settings.RESEND_API_KEY else "",
    )
    for value in sorted(
        (value for value in sensitive_values if value),
        key=len,
        reverse=True,
    ):
        detail = detail.replace(value, "[REDACTED]")
    detail = re.sub(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        "[REDACTED_EMAIL]",
        detail,
        flags=re.IGNORECASE,
    )
    detail = re.sub(
        r"(?<!\w)\+?\d[\d\s().-]{5,}\d(?!\w)",
        "[REDACTED_PHONE]",
        detail,
    )
    return " ".join(detail.split())[:500] or "Empty response body"


def _resend_http_error_detail(error, contact_message):
    try:
        response_body = error.read().decode("utf-8", errors="replace")
    except OSError:
        return "Response body unavailable"

    try:
        response_data = json.loads(response_body)
    except json.JSONDecodeError:
        response_data = None

    if isinstance(response_data, dict):
        safe_fields = {}
        for field in ("name", "message", "error", "statusCode", "code"):
            value = response_data.get(field)
            if isinstance(value, (str, int, float, bool)):
                safe_fields[field] = (
                    _redact_resend_error_detail(value, contact_message)
                    if isinstance(value, str)
                    else value
                )
        response_body = json.dumps(safe_fields, ensure_ascii=True)
        if not safe_fields:
            response_body = "No standard error fields in Resend response"

    return _redact_resend_error_detail(response_body, contact_message)


def send_resend_contact_notification(subject, body, reply_to):
    if not all(
        (
            settings.RESEND_API_KEY,
            settings.RESEND_FROM_EMAIL,
            settings.CONTACT_NOTIFICATION_EMAIL,
        )
    ):
        raise urllib.error.URLError("Resend configuration is incomplete.")

    payload = {
        "from": settings.RESEND_FROM_EMAIL,
        "to": [settings.CONTACT_NOTIFICATION_EMAIL],
        "subject": subject,
        "text": body,
        "reply_to": [reply_to],
    }
    request = Request(
        RESEND_EMAILS_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.RESEND_API_KEY}",
            "User-Agent": "GameInnContactMailer/1.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        if not 200 <= response.status < 300:
            raise urllib.error.URLError(
                "Resend API returned an unsuccessful status."
            )


def get_business_settings():
    return BusinessSettings.objects.filter(is_active=True).first()


def home(request):
    business = get_business_settings()
    featured_games = Game.objects.filter(status="active", is_featured=True)[:3]
    if not featured_games:
        featured_games = Game.objects.filter(status="active")[:3]
    context = {"business": business, "featured_games": featured_games}
    return render(request, "home.html", context)


def about(request):
    business = get_business_settings()
    return render(request, "about.html", {"business": business})


def games_listing(request):
    queryset = Game.objects.filter(status="active")
    query = request.GET.get("q")
    if query:
        queryset = queryset.filter(Q(name__icontains=query) | Q(category__icontains=query))
    context = {"games": queryset, "query": query or ""}
    return render(request, "games.html", context)


def game_detail(request, slug):
    game = get_object_or_404(Game, slug=slug, status="active")
    return render(request, "game_detail.html", {"game": game})


def gallery(request):
    images = GalleryImage.objects.all()[:12]
    return render(request, "gallery.html", {"images": images})


def contact(request):
    business = get_business_settings()
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            contact_message = form.save()
            subject = "New contact form submission - Game Inn"
            body = (
                f"Name: {contact_message.name}\n"
                f"Email: {contact_message.email}\n"
                f"Phone: {contact_message.phone}\n\n"
                f"Message:\n{contact_message.message}"
            )
            if settings.CONTACT_EMAIL_PROVIDER == "resend":
                try:
                    send_resend_contact_notification(
                        subject,
                        body,
                        contact_message.email,
                    )
                except urllib.error.HTTPError as exc:
                    logger.error(
                        "Contact notification email failed (HTTP %s): %s",
                        exc.code,
                        _resend_http_error_detail(exc, contact_message),
                    )
                    messages.error(
                        request,
                        "Your message has been received, but we could not send the email notification.",
                    )
                except (urllib.error.URLError, OSError) as exc:
                    logger.error(
                        "Contact notification email failed (%s).",
                        type(exc).__name__,
                    )
                    messages.error(
                        request,
                        "Your message has been received, but we could not send the email notification.",
                    )
                else:
                    messages.success(
                        request,
                        "Your message has been received. We will get back to you soon.",
                    )
            else:
                notification = EmailMessage(
                    subject=subject,
                    body=body,
                    from_email=settings.EMAIL_HOST_USER,
                    to=[settings.CONTACT_NOTIFICATION_EMAIL],
                    reply_to=[contact_message.email],
                )
                try:
                    if not all(
                        (
                            settings.EMAIL_HOST,
                            settings.EMAIL_HOST_USER,
                            settings.EMAIL_HOST_PASSWORD,
                            settings.CONTACT_NOTIFICATION_EMAIL,
                        )
                    ):
                        raise smtplib.SMTPException(
                            "SMTP configuration is incomplete."
                        )
                    sent_count = notification.send(fail_silently=False)
                except (smtplib.SMTPException, OSError) as exc:
                    logger.error(
                        "Contact notification email failed (%s).",
                        type(exc).__name__,
                    )
                    messages.error(
                        request,
                        "Your message has been received, but we could not send the email notification.",
                    )
                else:
                    if sent_count:
                        messages.success(
                            request,
                            "Your message has been received. We will get back to you soon.",
                        )
                    else:
                        logger.error(
                            "Contact notification email was not accepted by the configured email backend."
                        )
                        messages.error(
                            request,
                            "Your message has been received, but we could not send the email notification.",
                        )
            return redirect("contact")
    else:
        form = ContactForm()
    return render(request, "contact.html", {"business": business, "form": form})
