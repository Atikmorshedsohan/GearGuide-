from rest_framework.routers import DefaultRouter
from django.urls import path, include
from . import views

router = DefaultRouter()
router.register(r"brands", views.BrandViewSet)
router.register(r"devices", views.DeviceViewSet)
router.register(r"comparisons", views.ComparisonViewSet)

urlpatterns = [
    path("", views.home, name="home"),
    path("device/<int:pk>/", views.device_detail, name="device_detail"),
    path("compare/", views.compare_picker, name="compare_picker"),
    path("ai-search/", views.ai_search, name="ai_search"),
    path("admin-login/", views.staff_login, name="staff_login"),
    path("admin-logout/", views.staff_logout, name="staff_logout"),
    path("api/", include(router.urls)),
]
