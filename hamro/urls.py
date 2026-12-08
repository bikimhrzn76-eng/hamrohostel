from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

def api_root(request):
    return JsonResponse({"service": "HamroHostel API", "app": "Open the website at http://localhost:5173"})


def healthz(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("", api_root),
    path("healthz/", healthz),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/admin/", include("accounts.admin_urls")),
    path("api/v1/staff/", include("accounts.staff_urls")),
    path("api/v1/structure/", include("structure.urls")),
    path("api/v1/residents/", include("residents.urls")),
    path("api/v1/finance/", include("finance.urls")),
    path("api/v1/operations/", include("operations.urls")),
    path("api/v1/food/", include("food.urls")),
    path("api/v1/maintenance/", include("maintenance.urls")),
]
