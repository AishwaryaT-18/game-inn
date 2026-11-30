from django.contrib import admin

from .models import BusinessSettings, ContactMessage, Game, GalleryImage


@admin.register(BusinessSettings)
class BusinessSettingsAdmin(admin.ModelAdmin):
    list_display = ("business_name", "phone", "email", "is_active")
    fields = (
        "business_name",
        "phone",
        "email",
        "whatsapp_phone",
        "address",
        "map_link",
        "contact_description",
        "is_active",
    )
    readonly_fields = ("is_active",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_active=True)

    def has_add_permission(self, request):
        return (
            super().has_add_permission(request)
            and not BusinessSettings.objects.filter(is_active=True).exists()
        )

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Game)
admin.site.register(GalleryImage)
admin.site.register(ContactMessage)
