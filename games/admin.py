from django.contrib import admin

from .models import BusinessSettings, ContactMessage, Game, GalleryImage


admin.site.register(BusinessSettings)
admin.site.register(Game)
admin.site.register(GalleryImage)
admin.site.register(ContactMessage)
