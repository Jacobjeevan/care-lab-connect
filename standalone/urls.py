from django.urls import include, path

from . import operators, views

urlpatterns = [
    path(f"v1/edge/{action}/", views.edge, {"action": action}, name=f"lc-edge-{action}")
    for action in ["enroll", "config", *views.EDGE_INPUTS]
]
operator_prefix = "v1/facilities/<uuid:facility_id>/"
for action in ["enroll", "dashboard", "devices", "mappings", "refresh", "definitions"]:
    urlpatterns.append(
        path(
            operator_prefix + action + "/",
            views.operator,
            {"action": action},
            name=f"lc-{action}",
        )
    )
for resource, actions in {
    "gateways": ["rotate", "revoke"],
    "devices": ["commission", "activate", "pause"],
    "assignments": ["send", "rerun"],
    "exceptions": ["resolve"],
    "receipts": ["raw"],
}.items():
    for action in actions:
        urlpatterns.append(
            path(
                operator_prefix + f"{resource}/<uuid:pk>/{action}/",
                views.operator,
                {"action": action},
                name=f"lc-{action}",
            )
        )
urlpatterns.append(
    path(operator_prefix + "clinical/", include("standalone.clinical_urls"))
)

urlpatterns.append(
    path(
        operator_prefix + "profiles/<slug:profile>/pause/",
        views.operator,
        {"action": "profile-pause"},
        name="lc-profile-pause",
    )
)

urlpatterns.append(path("v1/auth/", include(operators.auth_urlpatterns)))
