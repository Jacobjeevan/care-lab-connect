from django.urls import path, re_path

from .clinical_views import associate, cases, decision, provenance, tube_lookup

urlpatterns = [
    re_path(
        r"^(?P<kind>aliases|tube-links|routes)/$",
        associate,
        name="labconnect-association",
    ),
    path("tube/", tube_lookup, name="labconnect-tube"),
    path("provenance/", provenance, name="labconnect-provenance"),
    path("cases/", cases, name="labconnect-clinical-cases"),
    path("cases/<uuid:analyte_id>/", decision, name="labconnect-clinical-decision"),
]
