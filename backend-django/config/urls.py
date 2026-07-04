"""URL configuration for the mobile-difference project."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import path, include


def health(_request):
    return JsonResponse({"service": "django", "status": "ok"})


urlpatterns = [
    # All /admin/* is gated by AdminStaffGateMiddleware (admin_gate.py).
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("", include("compare.urls")),
]

# Serve media uploads in development. Production should be fronted by Nginx / S3.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
