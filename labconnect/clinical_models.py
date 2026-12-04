"""Clinical links and source evidence. CARE retains ownership of clinical records."""

import uuid

from django.conf import settings
from django.db import models


class TubeLink(models.Model):
    """An explicitly approved additional order on an existing labelled specimen."""

    specimen = models.ForeignKey("emr.Specimen", on_delete=models.PROTECT)
    service_request = models.ForeignKey("emr.ServiceRequest", on_delete=models.PROTECT)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["specimen", "service_request"], name="lc_tube_order"
            )
        ]


class TubeAlias(models.Model):
    facility = models.ForeignKey("facility.Facility", on_delete=models.PROTECT)
    code = models.CharField(max_length=128)
    specimen = models.ForeignKey("emr.Specimen", on_delete=models.PROTECT)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "code"], name="lc_facility_alias"
            )
        ]


class BenchRoute(models.Model):
    """An explicit choice when multiple tubes or benches support the same assay."""

    specimen = models.ForeignKey("emr.Specimen", on_delete=models.PROTECT)
    service_request = models.ForeignKey("emr.ServiceRequest", on_delete=models.PROTECT)
    definition = models.ForeignKey(
        "emr.ObservationDefinition", on_delete=models.PROTECT
    )
    device = models.ForeignKey("labconnect.Device", on_delete=models.PROTECT)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["service_request", "definition"], name="lc_assay_route"
            )
        ]


class SourceMessage(models.Model):
    """Immutable first custody of a profile-defined, analyzer-originated message ID."""

    device = models.ForeignKey("labconnect.Device", on_delete=models.PROTECT)
    profile = models.CharField(max_length=128)
    message_id = models.CharField(max_length=255)
    first_receipt = models.OneToOneField("labconnect.Receipt", on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device", "profile", "message_id"], name="lc_source_msg"
            )
        ]


class ParsedRun(models.Model):
    device = models.ForeignKey("labconnect.Device", on_delete=models.PROTECT)
    profile = models.CharField(max_length=128)
    run_id = models.CharField(max_length=255)
    accession = models.CharField(max_length=255)
    specimen_type = models.CharField(max_length=128)
    sample_kind = models.CharField(max_length=32)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device", "profile", "run_id"], name="lc_source_run"
            )
        ]


class SourceAnalyte(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(ParsedRun, on_delete=models.PROTECT)
    receipt = models.ForeignKey("labconnect.Receipt", on_delete=models.PROTECT)
    code = models.CharField(max_length=128)
    # Verbatim decoded fields: precision, comparator, units, flags, time, source status.
    source = models.JSONField()
    assignment = models.ForeignKey(
        "labconnect.Assignment", null=True, on_delete=models.PROTECT
    )
    revision = models.PositiveIntegerField(null=True)
    mapping = models.ForeignKey(
        "labconnect.Mapping", null=True, on_delete=models.PROTECT
    )
    observation = models.ForeignKey(
        "emr.Observation", null=True, on_delete=models.PROTECT
    )
    original_observation = models.ForeignKey(
        "emr.Observation", null=True, related_name="+", on_delete=models.PROTECT
    )
    original_value = models.JSONField(null=True)
    disposition = models.CharField(max_length=40, default="pending")
    # Coded, human-readable reason. Never include raw identifiers in server logs.
    reason = models.CharField(max_length=120, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT
    )
    reviewed_at = models.DateTimeField(null=True)
    review_note = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["receipt", "code"], name="lc_receipt_analyte"
            )
        ]
        indexes = [
            models.Index(fields=["run", "code"], name="lc_run_code"),
            models.Index(
                fields=["assignment", "disposition"], name="lc_work_disposition"
            ),
        ]


class ReconciliationCursor(models.Model):
    device = models.OneToOneField("labconnect.Device", on_delete=models.CASCADE)
    specimen_pk = models.BigIntegerField(default=0)
    completed_at = models.DateTimeField(null=True)


class AuthorityEvent(models.Model):
    """Write-through journal of CARE fields that can change an issued worklist."""

    resource = models.CharField(max_length=32)
    resource_id = models.UUIDField()
    facility_pk = models.BigIntegerField()
    operation = models.CharField(max_length=10)
    snapshot = models.JSONField()
    created_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(
                fields=["facility_pk", "resource", "resource_id", "id"],
                name="lc_authority_history",
            )
        ]
