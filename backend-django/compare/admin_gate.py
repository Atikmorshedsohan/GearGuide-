"""Admin staff-gate middleware.

Any request whose path starts with ``/admin/`` (but NOT ``/admin-login/`` or
``/admin-logout/``) must come from an authenticated user with ``is_staff``.
Otherwise we 302 to ``/admin-login/?next=<original>``.

We implement this as middleware because Django's URL resolver cannot model
"gated then include" cleanly: a single ``url()`` cannot both guard auth and
delegate to ``admin.site.urls`` for arbitrary sub-paths.
"""
from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse


PROTECTED_PREFIX = "/admin/"
EXEMPT_PATHS = ("/admin-login/", "/admin-logout/")
ALLOW_GET_LOGIN = "/admin/login/"  # Django's own admin login is OK as a fallback


def _is_protected(path: str) -> bool:
    if not path.startswith(PROTECTED_PREFIX):
        return False
    if path in EXEMPT_PATHS:
        return False
    if path == ALLOW_GET_LOGIN:
        return False
    return True


class AdminStaffGateMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if _is_protected(request.path):
            user = getattr(request, "user", None)
            if not (user and user.is_authenticated and user.is_staff):
                login_url = reverse("staff_login")
                from urllib.parse import urlencode
                return redirect(f"{login_url}?{urlencode({'next': request.get_full_path()})}")
        return self.get_response(request)
