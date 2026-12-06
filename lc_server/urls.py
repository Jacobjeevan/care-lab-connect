from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_safe


@require_safe
def health(request):
    return JsonResponse({"service": "care-lab-connect", "mode": "standalone"})


@require_safe
def index(request, facility=None):
    path = settings.LABCONNECT_UI_DIR / "index.html"
    if not path.is_file():
        return JsonResponse(
            {"detail": "Console assets have not been installed."}, status=503
        )
    response = FileResponse(path.open("rb"), content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response


@require_safe
def asset(request, filename):
    directory = (settings.LABCONNECT_UI_DIR / "assets").resolve()
    target = (directory / filename).resolve()
    if not target.is_relative_to(directory) or not target.is_file():
        raise Http404
    response = FileResponse(target.open("rb"))
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@require_safe
def notices(request):
    target = Path(settings.LABCONNECT_UI_DIR, "THIRD_PARTY_NOTICES.txt")
    if not target.is_file():
        raise Http404
    return FileResponse(target.open("rb"), content_type="text/plain; charset=utf-8")


urlpatterns = [
    path("api/labconnect/", include("standalone.urls")),
    path("health/", health),
    path("assets/<path:filename>", asset),
    path("THIRD_PARTY_NOTICES.txt", notices),
    path("", index),
    path("login", index),
    path("login/", index),
    path("facilities/<uuid:facility>", index),
    path("facilities/<uuid:facility>/", index),
]
