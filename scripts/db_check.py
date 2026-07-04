"""Quick DB health + content dump. Run inside the django container:
  docker compose exec django python /scripts/db_check.py
"""
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.db import connection
from compare.models import Brand, Device, SpecSheet, Comparison

print("=== DB CONNECTION ===")
print(" vendor    :", connection.vendor)
cfg = connection.settings_dict
print(" host      :", cfg.get("HOST"))
print(" port      :", cfg.get("PORT"))
print(" name      :", cfg.get("NAME"))
print(" user      :", cfg.get("USER"))
with connection.cursor() as c:
    c.execute("SELECT current_database(), current_user, inet_server_addr();")
    row = c.fetchone()
    print(" current_db:", row[0])
    print(" current_user:", row[1])
    print(" server_ip :", row[2])
    c.execute("SELECT version();")
    print(" postgres  :", c.fetchone()[0])

print()
print("=== ROW COUNTS ===")
print(" brands      :", Brand.objects.count())
print(" devices     :", Device.objects.count())
print(" spec_sheets :", SpecSheet.objects.count())
print(" comparisons :", Comparison.objects.count())

print()
print("=== BRANDS ===")
for b in Brand.objects.all():
    print(f"  [{b.id}] {b.name:<12} slug={b.slug:<10} country={b.country}")

print()
print("=== DEVICES ===")
for d in Device.objects.select_related("brand").order_by("id"):
    has_specs = hasattr(d, "specs") and d.specs is not None
    n = len(d.specs.data) if has_specs else 0
    print(f"  [{d.id}] {d.brand.name:<10} {d.name:<28} released={d.released_on}  spec_keys={n}")

print()
print("=== SPECS: iPhone 15 Pro vs Galaxy S24 Ultra ===")
ids = [1, 2]
for ss in SpecSheet.objects.select_related("device__brand").filter(device_id__in=ids).order_by("device_id"):
    print(f"\n  {ss.device.brand.name} {ss.device.name}")
    for k, v in ss.data.items():
        print(f"    {k:<20} = {v}")
