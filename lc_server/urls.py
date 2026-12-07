from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_safe

from standalone import console


@require_safe
def health(request):
    return JsonResponse({"service": "care-lab-connect", "mode": "standalone"})


urlpatterns = [
    path("api/labconnect/", include("standalone.urls")),
    path("health/", health),
    path("static/standalone/<str:filename>", console.asset, name="console-asset"),
    path(
        "THIRD_PARTY_NOTICES.txt",
        console.asset,
        {"filename": "THIRD_PARTY_NOTICES.txt"},
    ),
    path("", console.home, name="console-home"),
    path("login", console.sign_in, name="console-login"),
    path("login/", console.sign_in),
    path("logout", console.sign_out, name="console-logout"),
    path("logout/", console.sign_out),
    path("facilities/<uuid:facility>", console.facility_page, name="console-facility"),
    path("facilities/<uuid:facility>/", console.facility_page),
]
