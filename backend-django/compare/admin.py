from django.contrib import admin
from .models import Brand, Device, SpecSheet, Comparison


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "country")
    prepopulated_fields = {"slug": ("name",)}


class SpecInline(admin.StackedInline):
    model = SpecSheet
    extra = 0


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("brand", "name", "category", "released_on", "image")
    list_filter = ("brand", "category")
    search_fields = ("name", "brand__name")
    prepopulated_fields = {"slug": ("brand", "name")}
    inlines = [SpecInline]

    fieldsets = (
        (None, {
            "fields": ("brand", "name", "slug", "category", "released_on", "summary"),
        }),
        ("Imagery", {
            "fields": ("image", "image_url"),
            "description": "Upload an image, or paste a remote URL. The upload is shown first when both are set.",
        }),
        ("Provenance", {
            "fields": ("source", "ai_confidence"),
        }),
    )


@admin.register(Comparison)
class ComparisonAdmin(admin.ModelAdmin):
    list_display = ("device_a", "device_b", "user", "created_at")
    list_filter = ("created_at",)
