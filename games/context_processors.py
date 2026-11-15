from .models import BusinessSettings


def business_settings(request):
    business = BusinessSettings.objects.first()
    return {"business": business}
