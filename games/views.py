from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ContactForm
from .models import BusinessSettings, Game, GalleryImage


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
            form.save()
            messages.success(request, "Your message has been received. We will get back to you soon.")
            return redirect("contact")
    else:
        form = ContactForm()
    return render(request, "contact.html", {"business": business, "form": form})
