import logging
import smtplib

from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ContactForm
from .models import BusinessSettings, Game, GalleryImage


logger = logging.getLogger(__name__)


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
            notification = EmailMessage(
                subject="New contact form submission - Game Inn",
                body=(
                    f"Name: {contact_message.name}\n"
                    f"Email: {contact_message.email}\n"
                    f"Phone: {contact_message.phone}\n\n"
                    f"Message:\n{contact_message.message}"
                ),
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
