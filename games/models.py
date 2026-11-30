from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils.text import slugify


business_phone_validator = RegexValidator(
    regex=r"^\+?(?=(?:\D*\d){7,15}\D*$)[0-9()\s.-]+$",
    message="Enter a valid phone number containing 7 to 15 digits.",
)


class BusinessSettings(models.Model):
    business_name = models.CharField(max_length=150, default="Game Inn")
    tagline = models.CharField(max_length=220, blank=True)
    address = models.TextField(default="Opposite RVITM College, JP Nagar 8th Phase, Bengaluru, Karnataka, India 560076")
    phone = models.CharField(max_length=30, blank=True, validators=[business_phone_validator])
    email = models.EmailField(blank=True)
    whatsapp_phone = models.CharField(
        max_length=16,
        blank=True,
        validators=[
            RegexValidator(
                regex=r"^\+[1-9]\d{7,14}$",
                message="Enter a WhatsApp number in international format, such as +919876543210.",
            )
        ],
        help_text="Use international format with a leading + and country code.",
    )
    map_link = models.URLField(blank=True)
    contact_description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    hero_title = models.CharField(max_length=200, default="Your Next Match Starts Here")
    hero_subtitle = models.TextField(blank=True)
    hero_image = models.ImageField(upload_to="site/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Business Settings"
        verbose_name_plural = "Business Settings"
        constraints = [
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True),
                name="business_settings_single_active",
            )
        ]

    def __str__(self):
        return self.business_name

    @property
    def phone_uri(self):
        if not self.phone:
            return ""
        digits = "".join(character for character in self.phone if character.isdigit())
        prefix = "+" if self.phone.strip().startswith("+") else ""
        return f"tel:{prefix}{digits}"

    @property
    def whatsapp_uri(self):
        if not self.whatsapp_phone:
            return ""
        digits = "".join(character for character in self.whatsapp_phone if character.isdigit())
        return f"https://wa.me/{digits}"


class GalleryImage(models.Model):
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="gallery/")
    category = models.CharField(max_length=50, default="facility")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Game(models.Model):
    CATEGORY_CHOICES = [
        ("pool", "Pool"),
        ("snooker", "Snooker"),
        ("arcade", "Arcade"),
        ("sports", "Sports"),
        ("multiplayer", "Multiplayer"),
    ]
    STATUS_CHOICES = [
        ("active", "Active"),
        ("inactive", "Inactive"),
    ]

    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True, blank=True)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default="pool")
    description = models.TextField()
    image = models.ImageField(upload_to="games/", blank=True, null=True)
    equipment_units = models.PositiveIntegerField(default=1, help_text="Available tables or units")
    pricing_per_hour = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    min_duration = models.PositiveIntegerField(default=30, help_text="Minutes")
    max_duration = models.PositiveIntegerField(default=180, help_text="Minutes")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(equipment_units__gte=1), name="game_units_at_least_one"),
            models.CheckConstraint(condition=models.Q(pricing_per_hour__gte=0), name="game_price_non_negative"),
            models.CheckConstraint(condition=models.Q(min_duration__gte=30), name="game_min_duration_30_min"),
            models.CheckConstraint(condition=models.Q(max_duration__gte=models.F("min_duration")), name="game_max_duration_gte_min"),
        ]

    def clean(self):
        super().clean()
        if self.pricing_per_hour is not None and self.pricing_per_hour < 0:
            raise ValidationError({"pricing_per_hour": "Price cannot be negative."})
        if self.equipment_units < 1:
            raise ValidationError({"equipment_units": "At least one unit is required."})
        if self.min_duration < 30:
            raise ValidationError({"min_duration": "Minimum booking duration cannot be below 30 minutes."})
        if self.max_duration < self.min_duration:
            raise ValidationError({"max_duration": "Maximum duration must be greater than or equal to minimum duration."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - {self.email}"
