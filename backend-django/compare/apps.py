import os
from django.apps import AppConfig


class CompareConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "compare"
    verbose_name = "Device Comparison"

    def ready(self):  # noqa: D401
        # Dev-only: auto-seed a superuser when env vars are present.
        # Import lazily to avoid AppRegistryNotReady; call the function via
        # the underlying settings module because LazySettings only mirrors
        # UPPERCASE attributes.
        if not os.environ.get("DEV_AUTO_ADMIN_PASSWORD"):
            return
        try:
            from django.conf import settings as _dj_settings
            from config import settings as _raw_settings  # noqa: PLC0415
            # Run once per process (StatReloader parent + child each fire ready).
            if getattr(_dj_settings, "_seed_admin_done", False):
                return
            _dj_settings._seed_admin_done = True  # type: ignore[attr-defined]
            _raw_settings._ensure_seed_admin()
        except Exception as exc:  # noqa: BLE001
            print(f"[seed-admin] skipped: {exc}")
