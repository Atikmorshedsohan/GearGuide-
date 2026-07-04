"""DRF views for Brand, Device, Comparison + template-rendering views."""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Brand, Device, Comparison
from .serializers import BrandSerializer, DeviceSerializer, ComparisonSerializer


# ---------------------------------------------------------------------------
# HTML / template-rendering views
# ---------------------------------------------------------------------------
def home(request):
    """Browse + filter devices."""
    brand = request.GET.get("brand", "").strip()
    category = request.GET.get("category", "").strip()
    q = request.GET.get("q", "").strip()

    devices = (
        Device.objects.select_related("brand", "specs").all()
    )
    if brand:
        devices = devices.filter(brand__slug=brand)
    if category:
        devices = devices.filter(category=category)
    if q:
        devices = devices.filter(Q(name__icontains=q) | Q(brand__name__icontains=q))
    devices = devices.order_by("brand__name", "name")

    brands = Brand.objects.order_by("name")
    categories = Device.Category.choices

    return render(
        request,
        "compare/home.html",
        {
            "devices": devices,
            "brands": brands,
            "categories": categories,
            "brand": brand,
            "category": category,
            "q": q,
        },
    )


def ai_search(request):
    """Proxy GET /ai-search/?q=... to the FastAPI service.

    Returns a JSON payload with `{source, device, confidence}`. Used by the
    home page search box when the DB returns zero results.
    """
    import json
    import urllib.parse
    import urllib.request
    import os

    q = request.GET.get("q", "").strip()
    if not q:
        return JsonResponse({"error": "missing q"}, status=400)

    fastapi_base = os.environ.get("FASTAPI_INTERNAL_URL", "http://fastapi:8001")
    body = json.dumps({"q": q, "persist": True}).encode("utf-8")
    req = urllib.request.Request(
        f"{fastapi_base.rstrip('/')}/ai/search",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return JsonResponse(
            {"source": "error", "query": q, "error": str(exc)}, status=502
        )
    return JsonResponse(payload)


def device_detail(request, pk):
    """Single-device page."""
    device = get_object_or_404(
        Device.objects.select_related("brand", "specs"), pk=pk
    )
    return render(request, "compare/device_detail.html", {"device": device})


def compare_picker(request):
    """Two-device picker. Alpine.js does the live fetch to /api/comparisons/diff/."""
    devices = Device.objects.select_related("brand").order_by("brand__name", "name")
    a_id = request.GET.get("a") or None
    b_id = request.GET.get("b") or None
    return render(
        request,
        "compare/compare_picker.html",
        {"devices": devices, "a_id": a_id, "b_id": b_id},
    )


# ---------------------------------------------------------------------------
# Staff-gate login (sits in front of /admin/)
# ---------------------------------------------------------------------------
def _is_staff(user):
    return user.is_authenticated and user.is_staff


@require_http_methods(["GET", "POST"])
def staff_login(request):
    """Custom staff-only login form. On success, redirect to /admin/."""
    # Already authenticated staff? Bounce straight to admin.
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("admin:index")

    next_url = request.GET.get("next") or request.POST.get("next") or ""
    # Only allow same-origin paths to avoid open redirects.
    if next_url and not next_url.startswith("/"):
        next_url = ""

    error = None
    username = ""
    if request.method == "POST":
        username = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""
        user = authenticate(request, username=username, password=password)
        if user is None:
            error = "Wrong username or password. Try again."
        elif not user.is_staff:
            # Valid account but not staff — refuse politely.
            error = "This account is not authorised for the admin panel."
        else:
            login(request, user)
            if next_url:
                return redirect(next_url)
            return redirect(reverse("admin:index"))

    return render(
        request,
        "compare/staff_login.html",
        {"error": error, "username": username, "next": next_url},
    )


@user_passes_test(_is_staff)
def staff_logout(request):
    """Log the staff user out and bounce back to the login form."""
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("staff_login")


# ---------------------------------------------------------------------------
# DRF API viewsets
# ---------------------------------------------------------------------------


class BrandViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer


class DeviceViewSet(viewsets.ModelViewSet):
    queryset = Device.objects.select_related("brand").prefetch_related("specs")
    serializer_class = DeviceSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        brand = self.request.query_params.get("brand")
        category = self.request.query_params.get("category")
        q = self.request.query_params.get("q")
        slug = self.request.query_params.get("slug")
        if brand:
            qs = qs.filter(brand__slug=brand)
        if category:
            qs = qs.filter(category=category)
        if slug:
            qs = qs.filter(slug=slug)
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(brand__name__icontains=q))
        return qs


class ComparisonViewSet(viewsets.ModelViewSet):
    serializer_class = ComparisonSerializer
    queryset = Comparison.objects.select_related("device_a__brand", "device_b__brand")

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user if self.request.user.is_authenticated else None
        return qs if not user else qs.filter(user=user)

    def perform_create(self, serializer):
        if self.request.user.is_authenticated:
            serializer.save(user=self.request.user)
        else:
            serializer.save()

    @action(detail=False, methods=["post"], url_path="diff")
    def diff(self, request):
        """POST { "device_a_id": int, "device_b_id": int } -> side-by-side diff."""
        try:
            a = Device.objects.select_related("brand", "specs").get(
                pk=request.data["device_a_id"]
            )
            b = Device.objects.select_related("brand", "specs").get(
                pk=request.data["device_b_id"]
            )
        except (KeyError, Device.DoesNotExist):
            return Response(
                {"detail": "device_a_id and device_b_id required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        a_specs = a.specs.data if hasattr(a, "specs") else {}
        b_specs = b.specs.data if hasattr(b, "specs") else {}
        keys = sorted(set(a_specs.keys()) | set(b_specs.keys()))
        rows = [
            {
                "key": k,
                "a": a_specs.get(k),
                "b": b_specs.get(k),
                "differs": a_specs.get(k) != b_specs.get(k),
            }
            for k in keys
        ]
        return Response(
            {
                "device_a": DeviceSerializer(a).data,
                "device_b": DeviceSerializer(b).data,
                "rows": rows,
            }
        )
