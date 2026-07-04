"""
Models for the device comparison domain.

A Brand groups Devices. Each Device has a SpecSheet (key/value pairs).
A Comparison is a saved side-by-side between two Devices, owned by a User.
"""
from django.conf import settings
from django.db import models


class Brand(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    country = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Device(models.Model):
    class Category(models.TextChoices):
        PHONE = "phone", "Phone"
        TABLET = "tablet", "Tablet"
        LAPTOP = "laptop", "Laptop"
        WEARABLE = "wearable", "Watch"
        HEADPHONE = "headphone", "Headphone"

    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="devices")
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.PHONE)
    released_on = models.DateField(null=True, blank=True)
    # Uploaded file takes precedence; image_url is the fallback for remote sources.
    image = models.ImageField(upload_to="devices/", blank=True, null=True)
    image_url = models.URLField(blank=True)
    summary = models.TextField(blank=True)
    source = models.CharField(
        max_length=20,
        choices=[("manual", "Manual"), ("seed", "Seed"), ("ai", "AI lookup")],
        default="manual",
    )
    ai_confidence = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["brand__name", "name"]
        indexes = [models.Index(fields=["category"])]

    def __str__(self) -> str:
        return f"{self.brand.name} {self.name}"


class SpecSheet(models.Model):
    """Key/value specs belonging to a Device. JSON-shaped for flexibility."""
    device = models.OneToOneField(Device, on_delete=models.CASCADE, related_name="specs")
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    def get(self, key: str, default=None):
        return self.data.get(key, default)


class Comparison(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comparisons",
        null=True,
        blank=True,
    )
    device_a = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="+")
    device_b = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="+")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "device_a", "device_b"],
                name="unique_user_comparison",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.device_a}  vs  {self.device_b}"
