"""Facility operator actions. No clinical changes are made on a preview."""

import hashlib
import json

from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.service_request import ServiceRequest
from care.emr.models.specimen import Specimen
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .clinical import allowed, find_tube, resolve_accession, sync_device
from .clinical_models import BenchRoute, SourceAnalyte, TubeAlias, TubeLink
from .clinical_results import NeedsReview, _apply, _match
from .models import Device, Issue
from .protocol import parse_result
from .services import Conflict, audit


class Association(serializers.Serializer):
    specimen_id = serializers.UUIDField()
    service_request_id = serializers.UUIDField(required=False)
    alias = serializers.RegexField(r"^[A-Za-z0-9._-]{1,64}$", required=False)
    device_id = serializers.UUIDField(required=False)
    definition_id = serializers.UUIDField(required=False)


class Decision(serializers.Serializer):
    action = serializers.ChoiceField(
        choices=("reprocess", "document_amendment", "dismiss")
    )
    note = serializers.CharField(min_length=5, max_length=1000)
    preview = serializers.RegexField(r"^[a-f0-9]{64}$")


def _scope(request, facility_id, permission):
    from .views import operator_scope

    return operator_scope(request, facility_id, permission)


def _tenant():
    from .views import tenant

    return tenant()


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def associate(request, facility_id, kind):
    facility = _scope(request, facility_id, "approve")
    form = Association(data=request.data)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    tube = get_object_or_404(
        Specimen.objects.select_for_update(no_key=True),
        facility=facility,
        external_id=values["specimen_id"],
    )
    if not tube.service_request_id or not allowed(
        request.user, "can_write_specimen", tube.service_request
    ):
        raise PermissionDenied()
    if kind == "aliases":
        code = values.get("alias")
        if (
            not code
            or Specimen.objects.filter(
                facility=facility, accession_identifier=code
            ).exists()
        ):
            raise ValidationError("Choose a unique short alias.")
        alias, _ = TubeAlias.objects.get_or_create(
            facility=facility,
            code=code,
            defaults={"specimen": tube, "approved_by": request.user},
        )
        if alias.specimen_id != tube.pk:
            raise Conflict("This alias belongs to another tube.")
    else:
        order = get_object_or_404(
            ServiceRequest.objects.select_for_update(no_key=True),
            facility=facility,
            external_id=values.get("service_request_id"),
        )
        if not allowed(request.user, "can_write_specimen", order):
            raise PermissionDenied()
        if (order.encounter_id, order.patient_id) != (
            tube.encounter_id,
            tube.patient_id,
        ):
            raise ValidationError(
                "The specimen and order must belong to the same encounter and patient."
            )
        if kind == "tube-links":
            TubeLink.objects.get_or_create(
                specimen=tube,
                service_request=order,
                defaults={"approved_by": request.user},
            )
        elif kind == "routes":
            if (
                tube.service_request_id != order.pk
                and not TubeLink.objects.filter(
                    specimen=tube, service_request=order
                ).exists()
            ):
                raise ValidationError("This tube has not been linked to this order.")
            device = get_object_or_404(
                Device,
                gateway__facility=facility,
                gateway__tenant=_tenant(),
                id=values.get("device_id"),
            )
            definition = get_object_or_404(
                ObservationDefinition,
                facility=facility,
                external_id=values.get("definition_id"),
            )
            if (
                not order.activity_definition_id
                or definition.pk
                not in order.activity_definition.observation_result_requirements
            ):
                raise ValidationError(
                    "Select an observation definition from the ordered panel."
                )
            BenchRoute.objects.update_or_create(
                service_request=order,
                definition=definition,
                defaults={
                    "device": device,
                    "specimen": tube,
                    "approved_by": request.user,
                },
            )
            audit(
                device.gateway,
                "route.approved",
                order.external_id,
                device=device,
                actor=request.user,
                definition=str(definition.external_id),
                specimen=str(tube.external_id),
            )
        else:
            raise ValidationError("Unknown association type.")
    return Response({"status": "approved"}, status=201)


def _restricted_rows(facility):
    return SourceAnalyte.objects.filter(
        run__device__gateway__facility=facility, run__device__gateway__tenant=_tenant()
    ).select_related(
        "run__device__gateway",
        "receipt",
        "original_observation__diagnostic_report",
        "observation__diagnostic_report",
    )


def _preview(row):
    device = row.run.device
    base = {
        "id": str(row.pk),
        "disposition": row.disposition,
        "reason": row.reason,
        "code": row.code,
        "source": row.source,
        "original_value": row.original_value,
        "observation_id": str(row.observation.external_id)
        if row.observation_id
        else None,
        "original_observation_id": str(row.original_observation.external_id)
        if row.original_observation_id
        else None,
        "receipt_id": str(row.receipt_id),
        "assignment_id": str(row.assignment_id) if row.assignment_id else None,
        "mapping_id": str(row.mapping_id) if row.mapping_id else None,
        "version": row.revision,
        "profile": row.receipt.profile,
        "captured_at": row.receipt.captured_at.isoformat(),
        "received_at": row.receipt.received_at.isoformat(),
        "run_id": row.run.run_id,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "reviewed_by": str(row.reviewed_by.external_id) if row.reviewed_by_id else None,
        "can_reprocess": False,
        "review_note": row.review_note,
    }
    canonical = resolve_accession(device, row.run.accession)
    if (
        canonical
        and row.disposition == "review"
        and row.reason
        != "Run or message identity conflicts with the earlier receipt. Verify the original."
    ):
        parsed = parse_result(row.receipt.profile, bytes(row.receipt.wire))
        sync_device(device, accession=canonical)
        tube = Specimen.objects.get(
            facility_id=device.gateway.facility_id, accession_identifier=canonical
        )
        try:
            order, definition = _match(row, tube, parsed, allow_new_mapping=True)
        except NeedsReview:
            pass
        else:
            # A mapping repair can post a previously withheld analyte only. Never replace a signed/manual observation.
            from care.emr.models.diagnostic_report import DiagnosticReport
            from care.emr.models.observation import Observation

            from .clinical_results import _clinical_value

            existing = list(
                Observation.objects.filter(
                    diagnostic_report__service_request=order,
                    observation_definition=definition,
                )[:2]
            )
            base.update(
                assignment_id=str(row.assignment_id),
                version=row.revision,
                mapping_id=str(row.mapping_id),
                definition_id=str(definition.external_id),
                original_value=existing[0].value
                if len(existing) == 1
                else base["original_value"],
            )
            unsigned = not DiagnosticReport.objects.filter(
                service_request=order, status="final"
            ).exists()
            try:
                _clinical_value(row, definition)
            except NeedsReview:
                pass
            else:
                base["can_reprocess"] = (
                    unsigned
                    and not existing
                    and row.source["status"] != "C"
                    and row.run.sample_kind == "patient"
                )
    base["preview"] = hashlib.sha256(
        json.dumps(base, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return base


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def cases(request, facility_id):
    facility = _scope(request, facility_id, "review")
    rows = (
        _restricted_rows(facility)
        .filter(disposition="review")
        .order_by("-receipt__received_at", "id")[:200]
    )
    return Response(
        [
            {
                "id": str(row.id),
                "receipt_id": str(row.receipt_id),
                "code": row.code,
                "reason": row.reason,
                "device_id": str(row.run.device_id),
            }
            for row in rows
        ]
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def decision(request, facility_id, analyte_id):
    facility = _scope(request, facility_id, "review")
    row = get_object_or_404(
        _restricted_rows(facility).select_for_update(of=("self",), no_key=True),
        pk=analyte_id,
    )
    Device.objects.select_for_update(no_key=True).get(pk=row.run.device_id)
    preview = _preview(row)
    if request.method == "GET":
        return Response(preview)
    form = Decision(data=request.data)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    if row.disposition != "review" or preview["preview"] != values["preview"]:
        raise Conflict("The case changed. Preview the proposed decision again.")
    action = values["action"]
    if action == "reprocess":
        if not preview["can_reprocess"]:
            raise Conflict(
                "This case needs clinical review or the laboratory amendment procedure."
            )
        parsed = parse_result(row.receipt.profile, bytes(row.receipt.wire))
        canonical = resolve_accession(row.run.device, row.run.accession)
        tube = Specimen.objects.get(facility=facility, accession_identifier=canonical)
        order = ServiceRequest.objects.get(
            facility=facility, external_id=row.assignment.service_request_id
        )
        if not allowed(request.user, "can_write_diagnostic_report", order):
            raise PermissionDenied()
        _apply(row, tube, parsed, allow_new_mapping=True)
        if row.disposition != "posted":
            raise Conflict("Clinical checks changed. Preview this case again.")
    else:
        row.disposition = (
            "amendment_documented" if action == "document_amendment" else "dismissed"
        )
    row.reviewed_by, row.reviewed_at, row.review_note = (
        request.user,
        timezone.now(),
        values["note"],
    )
    row.save()
    audit(
        row.run.device.gateway,
        "case." + action,
        row.pk,
        device=row.run.device,
        actor=request.user,
        preview=values["preview"],
        receipt=str(row.receipt_id),
    )
    if not SourceAnalyte.objects.filter(
        receipt=row.receipt, disposition="review"
    ).exists():
        row.receipt.status = (
            "processed"
            if not SourceAnalyte.objects.filter(receipt=row.receipt)
            .exclude(disposition__in=["posted", "duplicate"])
            .exists()
            else "withheld"
        )
        row.receipt.save(update_fields=["status"])
        Issue.objects.filter(
            receipt=row.receipt, code="clinical_review", open=True
        ).update(
            open=False,
            resolved_by=request.user,
            resolution="See the linked analyte decision.",
        )
    return Response({"status": row.disposition})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def provenance(request, facility_id):
    """Posted source provenance for a specific CARE report; same CARE report permission as review."""
    from care.emr.models.diagnostic_report import DiagnosticReport

    facility = _scope(request, facility_id, "read")
    report_id = serializers.UUIDField().run_validation(
        request.query_params.get("report")
    )
    report = get_object_or_404(
        DiagnosticReport, external_id=report_id, facility=facility
    )
    if not allowed(request.user, "can_read_diagnostic_report", report.service_request):
        raise PermissionDenied()
    rows = (
        _restricted_rows(facility)
        .filter(observation__diagnostic_report=report)
        .order_by("receipt__received_at", "id")
    )
    return Response(
        [
            {
                "analyte_id": str(r.pk),
                "source": r.source,
                "run_id": r.run.run_id,
                "observation_id": str(r.observation.external_id),
                "receipt_id": str(r.receipt_id),
                "assignment_id": str(r.assignment_id),
                "version": r.revision,
                "profile": r.receipt.profile,
                "mapping_id": str(r.mapping_id),
                "captured_at": r.receipt.captured_at,
                "received_at": r.receipt.received_at,
            }
            for r in rows
        ]
    )


class TubeScan(serializers.Serializer):
    accession = serializers.CharField(max_length=255, trim_whitespace=False)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def tube_lookup(request, facility_id):
    facility = _scope(request, facility_id, "read")
    form = TubeScan(data=request.data)
    form.is_valid(raise_exception=True)
    code = form.validated_data["accession"]
    tube = find_tube(facility.pk, code, available=False)
    if (
        not tube
        or not tube.service_request_id
        or not tube.encounter_id
        or not allowed(request.user, "can_read_specimen", tube.service_request)
    ):
        raise Http404("Tube unavailable.")
    return Response(
        {
            "specimen_id": str(tube.external_id),
            "accession": tube.accession_identifier,
            "service_request_id": str(tube.service_request.external_id),
            "encounter_id": str(tube.encounter.external_id),
        }
    )
