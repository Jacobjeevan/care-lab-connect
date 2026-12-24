from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_safe

from standalone import console
from standalone.clinical_views import held
from standalone.models import Issue
from standalone.tasks import WORKER_NAME


@require_safe
def health(request):
    return JsonResponse({"service": "care-lab-connect", "mode": "standalone"})


@require_safe
def status(request):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE application_name = %s"
            " AND state_change > now() - interval '1 minute')",
            [WORKER_NAME],
        )
        worker = cursor.fetchone()[0]
    facility = settings.LABCONNECT_FACILITY_ID
    return JsonResponse(
        {
            "worker_running": worker,
            "care_reachable": not Issue.objects.filter(
                code="work_sync_failed",
                open=True,
                device__gateway__tenant=settings.LABCONNECT_TENANT,
                device__gateway__facility_id=facility,
            ).exists(),
            "held_samples": held(facility)
            .values("run__accession", "run__device")
            .distinct()
            .count(),
        }
    )


urlpatterns = [
    path("api/labconnect/", include("standalone.urls")),
    path("health/", health),
    path("health/status/", status),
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
