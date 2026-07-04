"""Seed Brands/Devices/Specs from a JSON fixture."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from compare.models import Brand, Device, SpecSheet

DEFAULT_FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "devices.json"


class Command(BaseCommand):
    help = "Seed Brand/Device/SpecSheet rows from a JSON fixture."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default=str(DEFAULT_FIXTURE),
            help="Path to a JSON file of brand/device rows.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing Brand rows before importing.",
        )

    @transaction.atomic
    def handle(self, *args, **opts):
        path = Path(opts["path"])
        if not path.exists():
            self.stderr.write(self.style.ERROR(f"Fixture not found: {path}"))
            return

        rows = json.loads(path.read_text(encoding="utf-8"))

        if opts["reset"]:
            try:
                Brand.objects.all().delete()
                self.stdout.write(self.style.WARNING("Existing brands deleted."))
            except Exception as exc:
                self.stdout.write(self.style.WARNING(f"Skip reset: {exc}"))

        created_devices = 0
        for row in rows:
            brand, _ = Brand.objects.get_or_create(
                slug=row["brand_slug"],
                defaults={"name": row["brand_name"], "country": row.get("country", "")},
            )
            device, created = Device.objects.update_or_create(
                slug=row["slug"],
                defaults={
                    "brand": brand,
                    "name": row["name"],
                    "category": row.get("category", "phone"),
                    "released_on": row.get("released_on"),
                    "image_url": row.get("image_url", ""),
                    "summary": row.get("summary", ""),
                },
            )
            SpecSheet.objects.update_or_create(
                device=device, defaults={"data": row.get("specs", {})}
            )
            created_devices += int(created)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(rows)} devices ({created_devices} newly created)."
            )
        )
