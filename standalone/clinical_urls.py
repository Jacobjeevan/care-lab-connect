from django.urls import path, re_path

from . import clinical_views as v

urlpatterns = [
    re_path(
        r"^(?P<kind>aliases|tube-links|routes)/$",
        v.associate,
        name="standalone-clinical-association",
    ),
    path("tube/", v.tube_lookup, name="standalone-clinical-tube"),
    path("orders/", v.orders, name="standalone-clinical-orders"),
    path("orders/<uuid:order_id>/", v.orders, name="standalone-clinical-order"),
    path("panels/<slug:slug>/", v.panel, name="standalone-clinical-panel"),
    path("cases/", v.cases, name="standalone-clinical-cases"),
    path("cases/<uuid:analyte_id>/", v.decision, name="standalone-clinical-decision"),
    path("provenance/", v.provenance, name="standalone-clinical-provenance"),
]
