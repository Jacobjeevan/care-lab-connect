"""Source evidence and remote resource references in the bridge database."""

import uuid

from django.conf import settings
from django.db import models


class TubeAlias(models.Model):
    facility_id = models.UUIDField()
    code = models.CharField(max_length=128)
    specimen_id = models.UUIDField()
    accession = models.CharField(max_length=255)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["facility_id", "code"], name="ls_alias")
        ]


class TubeLink(models.Model):
    facility_id = models.UUIDField(db_index=True)
    specimen_id = models.UUIDField()
    service_request_id = models.UUIDField()
    accession = models.CharField(max_length=255)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility_id", "specimen_id", "service_request_id"],
                name="ls_tube_order",
            )
        ]


class BenchRoute(models.Model):
    facility_id = models.UUIDField()
    specimen_id = models.UUIDField()
    service_request_id = models.UUIDField()
    definition_id = models.UUIDField()
    device = models.ForeignKey("standalone.Device", on_delete=models.PROTECT)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility_id", "service_request_id", "definition_id"],
                name="ls_bench_route",
            )
        ]


class SourceMessage(models.Model):
    device = models.ForeignKey("standalone.Device", on_delete=models.PROTECT)
    profile = models.CharField(max_length=100)
    message_id = models.CharField(max_length=255)
    first_receipt = models.OneToOneField("standalone.Receipt", on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device", "profile", "message_id"], name="ls_source_message"
            )
        ]


class ParsedRun(models.Model):
    device = models.ForeignKey("standalone.Device", on_delete=models.PROTECT)
    profile = models.CharField(max_length=128)
    run_id = models.CharField(max_length=255)
    accession = models.CharField(max_length=255)
    specimen_type = models.CharField(max_length=128)
    sample_kind = models.CharField(max_length=32)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device", "profile", "run_id"], name="ls_source_run"
            )
        ]


class ReportWrite(models.Model):
    """An intent survives a power cut or an unanswered HTTP POST."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    facility_id = models.UUIDField()
    # Primary reports are scoped by order; deliberately repeated work has its own slot.
    slot = models.UUIDField()
    order_id = models.UUIDField()
    patient_id = models.UUIDField()
    report_id = models.UUIDField(null=True)
    attempted_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility_id", "slot"], name="ls_report_slot"
            )
        ]


class SourceAnalyte(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(ParsedRun, on_delete=models.PROTECT)
    receipt = models.ForeignKey("standalone.Receipt", on_delete=models.PROTECT)
    code = models.CharField(max_length=128)
    source = models.JSONField()
    assignment = models.ForeignKey(
        "standalone.Assignment", null=True, on_delete=models.PROTECT
    )
    revision = models.PositiveIntegerField(null=True)
    mapping = models.ForeignKey(
        "standalone.Mapping", null=True, on_delete=models.PROTECT
    )
    report_id = models.UUIDField(null=True)
    patient_id = models.UUIDField(null=True)
    observation_id = models.UUIDField(null=True)
    attempted_at = models.DateTimeField(null=True)
    # Exact intended clinical value and definition for readback after any uncertain write.
    expected = models.JSONField(default=dict)
    original_observation_id = models.UUIDField(null=True)
    original_value = models.JSONField(null=True)
    disposition = models.CharField(max_length=32, default="pending")
    reason = models.CharField(max_length=240, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT
    )
    reviewed_at = models.DateTimeField(null=True)
    review_note = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["receipt", "code"], name="ls_source_analyte"
            )
        ]
        indexes = [
            models.Index(fields=["assignment", "disposition"]),
            models.Index(fields=["report_id"]),
        ]


class ScanCursor(models.Model):
    device = models.OneToOneField("standalone.Device", on_delete=models.CASCADE)
    next_offset = models.PositiveIntegerField(default=0)
    completed_at = models.DateTimeField(null=True)
    # The worker's order sweep: last listing, rows read, back-off.
    state = models.JSONField(default=dict)
