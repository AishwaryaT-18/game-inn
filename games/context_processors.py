from .models import BusinessSettings


def business_settings(request):
    business = BusinessSettings.objects.filter(is_active=True).first()
    return {"business": business}
