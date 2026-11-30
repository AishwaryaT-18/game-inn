from django import forms

from .models import BusinessSettings, ContactMessage


class BusinessSettingsForm(forms.ModelForm):
    class Meta:
        model = BusinessSettings
        fields = [
            "business_name",
            "phone",
            "email",
            "whatsapp_phone",
            "address",
            "map_link",
            "contact_description",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "contact_description": forms.Textarea(attrs={"rows": 4}),
        }


class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ["name", "email", "phone", "message"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 5}),
        }
