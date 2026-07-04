from rest_framework import serializers
import re

from .models import Brand, Device, SpecSheet, Comparison


def _slugify(text: str) -> str:
    text = (text or "").lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:80] or "brand"


class SpecSheetSerializer(serializers.ModelSerializer):
    class Meta:
        model = SpecSheet
        fields = ("data", "updated_at")


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ("id", "name", "slug", "country")
        read_only_fields = ("id",)

    def create(self, validated_data):
        # Idempotent: if a brand with the same slug already exists, return it.
        slug = validated_data.get("slug")
        if slug:
            existing = Brand.objects.filter(slug=slug).first()
            if existing:
                return existing
        return super().create(validated_data)


class DeviceSerializer(serializers.ModelSerializer):
    brand = BrandSerializer(read_only=True)
    specs = SpecSheetSerializer(read_only=True)
    brand_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    brand_slug = serializers.SlugField(write_only=True, required=False, allow_blank=True)
    # Flat key/value bag for AI write-throughs. The router posts specs at the
    # top level; without this write-only field DRF drops it silently.
    specs_data = serializers.JSONField(write_only=True, required=False)
    # Absolute URL for the uploaded image (or None). Falls back to image_url
    # in the frontend when this is empty.
    image = serializers.SerializerMethodField()

    class Meta:
        model = Device
        fields = (
            "id",
            "brand",
            "brand_name",
            "brand_slug",
            "name",
            "slug",
            "category",
            "released_on",
            "image",
            "image_url",
            "summary",
            "source",
            "ai_confidence",
            "specs",
            "specs_data",
        )
        read_only_fields = ("id", "brand", "image")

    def get_image(self, obj):
        try:
            if obj.image and obj.image.name:
                request = self.context.get("request")
                url = obj.image.url
                return request.build_absolute_uri(url) if request else url
        except (ValueError, OSError):
            return None
        return None

    def create(self, validated_data):
        # Allow nested brand creation via brand_name + brand_slug so the AI
        # service can POST a flat payload without two-step writes.
        specs_data = validated_data.pop("specs_data", None)
        brand_name = validated_data.pop("brand_name", None)
        brand_slug = validated_data.pop("brand_slug", None)

        brand = None
        if brand_slug:
            brand = Brand.objects.filter(slug=brand_slug).first()
        if not brand and brand_name:
            brand = Brand.objects.filter(name__iexact=brand_name).first()
        if not brand and brand_name:
            brand = Brand.objects.create(
                name=brand_name,
                slug=brand_slug or _slugify(brand_name),
            )
        if not brand:
            raise serializers.ValidationError(
                {"brand_name": "Provide brand_name or brand_slug so we can attach the device."}
            )
        validated_data["brand"] = brand

        device = super().create(validated_data)
        if specs_data:
            SpecSheet.objects.update_or_create(
                device=device, defaults={"data": specs_data}
            )
        return device

    def update(self, instance, validated_data):
        specs_data = validated_data.pop("specs_data", None)
        device = super().update(instance, validated_data)
        if specs_data:
            SpecSheet.objects.update_or_create(
                device=device, defaults={"data": specs_data}
            )
        return device


class ComparisonSerializer(serializers.ModelSerializer):
    device_a = DeviceSerializer(read_only=True)
    device_b = DeviceSerializer(read_only=True)
    device_a_id = serializers.IntegerField(write_only=True)
    device_b_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = Comparison
        fields = (
            "id",
            "device_a",
            "device_b",
            "device_a_id",
            "device_b_id",
            "notes",
            "created_at",
        )
        read_only_fields = ("id", "device_a", "device_b", "created_at")
