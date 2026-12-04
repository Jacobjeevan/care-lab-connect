"""Durable results reconciliation against the approved order and CARE clinical resources."""

from uuid import UUID

from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.observation import Observation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.service_request import ServiceRequest
from care.emr.models.specimen import Specimen
from care.emr.resources.diagnostic_report.spec import DiagnosticReportCreateSpec
from care.emr.resources.observation.spec import ObservationUpdateSpec
from care.emr.resources.observation_definition.observation import (
    convert_od_to_observation,
)
from care.emr.utils.compute_observation_interpretation import (
    compute_observation_interpretation,
)
from django.db import transaction

from .clinical import allowed, resolve_accession, sync_device, valid_order
from .clinical_models import ParsedRun, SourceAnalyte, SourceMessage
from .models import Assignment, AssignmentRevision, Device, Issue, Mapping, Receipt
from .protocol import ProtocolError, get_profile, parse_result
from .services import audit, eligible_now


class NeedsReview(Exception):
    """Only predefined, safe operator messages belong here."""


def _issue(receipt, message):
    Issue.objects.get_or_create(
        device=receipt.device,
        receipt=receipt,
        code="clinical_review",
        detail=message,
        open=True,
    )


def _outcome(receipt, status):
    receipt.status = status
    receipt.save(update_fields=["status"])
    return status


def _source_identity(receipt, parsed):
    message, created = SourceMessage.objects.get_or_create(
        device=receipt.device,
        profile=receipt.profile,
        message_id=parsed["message_id"],
        defaults={"first_receipt": receipt},
    )
    if not created and message.first_receipt_id != receipt.id:
        receipt.metadata = {
            **receipt.metadata,
            "first_source_receipt": str(message.first_receipt_id),
        }
        receipt.save(update_fields=["metadata"])
        if message.first_receipt.digest == receipt.digest:
            return "duplicate"
        _issue(
            receipt,
            "The analyzer reused a message ID with different bytes. Compare both receipts.",
        )
        return "collision"
    return "new"


def _link_prior_value(row, work, revision, mapping):
    row.assignment, row.revision, row.mapping = work, revision, mapping
    prior = list(
        Observation.objects.filter(
            diagnostic_report__service_request__external_id=work.service_request_id,
            diagnostic_report__facility_id=row.run.device.gateway.facility_id,
            observation_definition__external_id=mapping.definition_id,
        )[:2]
    )
    if len(prior) == 1:
        row.original_observation = prior[0]
        row.original_value = prior[0].value


def _historical_reference(row, candidates, parsed):
    revisions = AssignmentRevision.objects.filter(
        assignment__in=candidates, profile=row.receipt.profile, eligible=True
    )
    if parsed.get("work_version"):
        revisions = revisions.filter(revision=parsed["work_version"])
    targets: dict[tuple[UUID, str], tuple[AssignmentRevision, dict]] = {}
    for revision in revisions.order_by("-revision"):
        for assay in revision.assays:
            if assay["specimen_type"] != row.run.specimen_type:
                continue
            for result in assay["result_mappings"]:
                if result["code"] == row.code:
                    key = (revision.assignment_id, result["id"])
                    targets.setdefault(key, (revision, result))
    if len(targets) == 1:
        revision, result = next(iter(targets.values()))
        mapping = Mapping.objects.get(
            pk=result["id"], device_id=revision.assignment.device_id, direction="result"
        )
        _link_prior_value(row, revision.assignment, revision.revision, mapping)


def _match(row, tube, parsed, allow_new_mapping):
    # Consider completed runs too: a later result may be a correction or an unsolicited repeat.
    candidates = Assignment.objects.select_for_update(no_key=True).filter(
        device=row.run.device, specimen_id=tube.external_id
    )
    if parsed.get("work_id"):
        try:
            work_id = UUID(parsed["work_id"])
        except ValueError as exc:
            raise NeedsReview(
                "The echoed work identifier does not match a CARE assignment."
            ) from exc
        candidates = candidates.filter(pk=work_id)
    matches = []
    for work in candidates:
        if parsed.get("work_version") and work.revision != int(parsed["work_version"]):
            continue
        for assay in work.assays:
            if assay["specimen_type"] != row.run.specimen_type:
                continue
            for mapped in assay["result_mappings"]:
                if mapped["code"] == row.code:
                    matches.append((work, assay, mapped))
    if len(matches) != 1:
        if not matches:
            _historical_reference(row, candidates, parsed)
        if row.original_observation_id:
            raise NeedsReview(
                "A historical result exists. Compare the proposed value and use the laboratory amendment procedure."
            )
        raise NeedsReview(
            "Select the exact ordered assay and run. Check the approved result mapping."
        )
    work, assay, mapped = matches[0]
    mapping = Mapping.objects.get(
        pk=mapped["id"],
        device_id=work.device_id,
        direction="result",
        definition_id=assay["definition_id"],
    )
    if not allow_new_mapping and mapping.created_at > row.receipt.captured_at:
        raise NeedsReview(
            "The mapping was approved after capture. Preview reprocessing first."
        )
    row.assignment, row.revision, row.mapping = work, work.revision, mapping
    if work.status in {
        "reconciled",
        "reconciliation",
        "canceled",
        "unknown",
        "rejected",
    }:
        _link_prior_value(row, work, work.revision, mapping)
    if work.mode != "results" and work.status not in {
        "acknowledged",
        "sent",
        "completed",
    }:
        raise NeedsReview(
            "Confirm instrument acceptance and assignment version at the bench."
        )
    if work.mode == "results" and work.status not in {"available", "completed"}:
        raise NeedsReview(
            "The order is no longer eligible. Review the previous assignment."
        )
    if not eligible_now(work):
        raise NeedsReview("The work expired. Confirm the run and order at the bench.")
    order = (
        ServiceRequest.objects.select_for_update(of=("self",), no_key=True)
        .select_related("activity_definition", "encounter")
        .get(external_id=work.service_request_id, facility_id=tube.facility_id)
    )
    if order.created_date > row.receipt.captured_at or not valid_order(
        order, tube, row.run.device
    ):
        raise NeedsReview(
            "Check the order and collection at the time the result was received."
        )
    definition = ObservationDefinition.objects.get(
        external_id=mapping.definition_id, facility_id=order.facility_id
    )
    if definition.pk not in order.activity_definition.observation_result_requirements:
        raise NeedsReview(
            "The observation definition is no longer in the ordered panel."
        )
    return order, definition


def _report(order, actor, work):
    reports = list(
        DiagnosticReport.objects.select_for_update(no_key=True).filter(
            service_request=order
        )
    )
    if any(report.status == "final" for report in reports):
        raise NeedsReview(
            "A signed report exists. Follow the laboratory amendment procedure."
        )
    if work.parent_id:
        # An authorized repeat gets its own preliminary report. Late fragments use the same report.
        reports = [
            r
            for r in reports
            if (r.meta or {}).get("labconnect_repeat_work") == str(work.pk)
        ]
    if len(reports) > 1:
        raise NeedsReview(
            "Select the appropriate report. This order has multiple reports."
        )
    if reports:
        if reports[0].status != "preliminary":
            raise NeedsReview(
                "Review the existing report status before entering this result."
            )
        return reports[0]
    if len(order.activity_definition.diagnostic_report_codes or []) > 1:
        raise NeedsReview(
            "Select a report code. More than one is configured for this panel."
        )
    codes = order.activity_definition.diagnostic_report_codes or []
    report = DiagnosticReportCreateSpec(
        status="preliminary",
        service_request=order.external_id,
        category={
            "system": "http://terminology.hl7.org/CodeSystem/v2-0074",
            "code": "LAB",
            "display": "Laboratory",
        },
        code=codes[0] if codes else None,
    ).de_serialize()
    report.patient, report.encounter, report.facility = (
        order.patient,
        order.encounter,
        order.facility,
    )
    if work.parent_id:
        report.meta = {**(report.meta or {}), "labconnect_repeat_work": str(work.pk)}
        report.note = f"Authorized repeat of Lab Connect work {work.parent_id}."
    report.created_by = report.updated_by = actor
    report.save()
    return report


def _clinical_value(row, definition):
    value = row.source
    profile = get_profile(row.receipt.profile)
    permitted_flags = {
        flag
        for assay in profile["assays"]
        if assay["code"] == row.code
        for flag in assay["flags"]
    }
    if value["flags"] and value["flags"] not in permitted_flags:
        raise NeedsReview(
            "The source flag is not approved for this assay. Review its meaning before posting."
        )
    permitted = definition.permitted_data_type
    unit = definition.permitted_unit or {}
    if value["value_type"] == "missing":
        raise NeedsReview(
            "The analyzer supplied a missing value. Verify the source run."
        )
    if value["unit"] != row.mapping.unit or value["unit"] != unit.get("code", ""):
        raise NeedsReview(
            "The instrument and approved CARE units differ. Verify the mapping."
        )
    if value["comparator"]:
        raise NeedsReview(
            "The analyzer reported a bound. Review the comparator before clinical entry."
        )
    if value["value_type"] == "numeric" and permitted in {
        "decimal",
        "integer",
        "quantity",
    }:
        if permitted == "integer" and not value["value"].lstrip("+-").isdigit():
            raise NeedsReview(
                "The numeric value cannot be entered as the configured integer."
            )
        return {"value": value["value"], "unit": unit or None}
    if value["value_type"] in {"text", "coded"} and permitted in {"string", "text"}:
        return {"value": value["value"]}
    raise NeedsReview("The source value type requires a reviewed clinical conversion.")


def _post(row, tube, parsed, allow_new_mapping=False):
    # Keep the previously posted value visible even after the signed order is withdrawn.
    if row.source["status"] == "C":
        original = list(
            SourceAnalyte.objects.filter(
                run=row.run, code=row.code, observation__isnull=False
            ).select_related("observation")[:2]
        )
        if len(original) == 1:
            prior = original[0]
            row.original_observation = prior.observation
            row.original_value = prior.observation.value
            row.assignment, row.revision, row.mapping = (
                prior.assignment,
                prior.revision,
                prior.mapping,
            )
            raise NeedsReview(
                "Proposed correction. Compare the original and follow the laboratory amendment procedure."
            )
    order, definition = _match(row, tube, parsed, allow_new_mapping)
    actor = row.run.device.clinical_user
    if not allowed(actor, "can_write_diagnostic_report", order):
        raise NeedsReview(
            "The bound clinical user needs permission to enter diagnostic results."
        )
    # Never update any existing observation, even on an analyzer correction.
    prior = list(
        Observation.objects.select_for_update(no_key=True)
        .filter(
            diagnostic_report__service_request=order, observation_definition=definition
        )
        .order_by("pk")[:2]
    )
    if len(prior) == 1:
        row.original_observation = prior[0]
        row.original_value = prior[0].value
    if row.source["status"] == "C":
        raise NeedsReview(
            "Proposed correction. Compare the original and follow the laboratory amendment procedure."
        )
    if prior:
        original = SourceAnalyte.objects.filter(
            run=row.run, observation__in=prior, source=row.source
        )
        if original.exists():
            row.disposition = "duplicate"
            return
        previous_is_parent = (
            row.assignment.parent_id
            and parsed.get("work_id") == str(row.assignment.pk)
            and len(prior) == 1
            and SourceAnalyte.objects.filter(
                assignment_id=row.assignment.parent_id,
                observation=prior[0],
                disposition="posted",
            ).exists()
        )
        if not previous_is_parent:
            raise NeedsReview(
                "An observation already exists. Review manual entry, repeat or amendment."
            )
    value = _clinical_value(row, definition)
    report = _report(order, actor, row.assignment)
    observation = convert_od_to_observation(definition, order.encounter)
    # CARE's form also stores 'final' at child level. Review/release is controlled by the report.
    fields = ObservationUpdateSpec(
        status="final",
        value_type=definition.permitted_data_type,
        value=value,
        category={
            "system": "http://terminology.hl7.org/CodeSystem/observation-category",
            "code": "laboratory",
            "display": "Laboratory",
        },
        effective_datetime=row.source["instrument_time"] or row.receipt.captured_at,
        note=(
            f"Instrument flag {row.source['flags'] or 'unreported'}. "
            f"Source reference interval {row.source['reference_range'] or 'unreported'}. "
            f"Source status {row.source['status']}. Lab Connect evidence {row.pk}."
        ),
    )
    observation = fields.de_serialize(obj=observation)
    observation.diagnostic_report, observation.observation_definition = (
        report,
        definition,
    )
    observation.patient, observation.encounter = order.patient, order.encounter
    observation.subject_type, observation.subject_id = (
        "encounter",
        order.encounter.external_id,
    )
    observation.created_by = observation.updated_by = actor
    compute_observation_interpretation(observation, {})
    observation.save()
    if row.source["flags"] in {"HH", "LL"}:
        Issue.objects.get_or_create(
            device=row.run.device,
            receipt=row.receipt,
            assignment=row.assignment,
            code="critical_source_flag",
            detail=(
                f"Critical instrument flag {row.source['flags']} for {row.code}. Follow the facility critical-result procedure."
            ),
            open=True,
        )
    row.observation = observation
    row.disposition = "posted"
    audit(
        row.run.device.gateway,
        "clinical.preliminary",
        row.pk,
        actor=actor,
        device=row.run.device,
        observation=str(observation.external_id),
        report=str(report.external_id),
        mapping=str(row.mapping_id),
        revision=row.revision,
    )


def _apply(row, tube, parsed, allow_new_mapping=False):
    try:
        if tube is None:
            raise NeedsReview(
                "The tube is unknown, ambiguous or unavailable. Verify its accession and collection."
            )
        _post(row, tube, parsed, allow_new_mapping)
    except NeedsReview as exc:
        row.disposition, row.reason = "review", str(exc)
        _issue(row.receipt, row.reason)
    row.save()
    if row.disposition == "posted":
        work = row.assignment
        expected = {a["definition_id"] for a in work.assays}
        posted = {
            str(pk)
            for pk in SourceAnalyte.objects.filter(
                run=row.run,
                assignment=work,
                disposition="posted",
                revision=work.revision,
            ).values_list("mapping__definition_id", flat=True)
        }
        if posted == expected:
            work.status = "completed"
            work.save(update_fields=["status"])
            Issue.objects.filter(assignment=work, code="partial_run", open=True).update(
                open=False,
                resolution="All assigned analytes received for the same run.",
            )
        elif expected:
            Issue.objects.get_or_create(
                device=row.run.device,
                assignment=work,
                code="partial_run",
                open=True,
                defaults={
                    "detail": "Partial run. Await the remaining ordered results; check the instrument before any repeat."
                },
            )


@transaction.atomic
def process_receipt(receipt_id):
    device_id = Receipt.objects.values_list("device_id", flat=True).get(pk=receipt_id)
    device = Device.objects.select_for_update(no_key=True).get(pk=device_id)
    receipt = Receipt.objects.select_for_update(no_key=True).get(pk=receipt_id)
    if receipt.status != "pending":
        return receipt.status
    receipt.device = device
    if device.effective_paused or device.gateway.revoked:
        return "pending"
    try:
        parsed = parse_result(receipt.profile, bytes(receipt.wire))
    except ProtocolError:
        _issue(
            receipt,
            "The receipt does not match the approved profile. Check instrument host mode and profile.",
        )
        return _outcome(receipt, "review")
    identity = _source_identity(receipt, parsed)
    if identity == "duplicate":
        return _outcome(receipt, "duplicate")
    run, created = ParsedRun.objects.get_or_create(
        device=device,
        profile=receipt.profile,
        run_id=parsed["run_id"],
        defaults={
            key: parsed[key] for key in ("accession", "specimen_type", "sample_kind")
        },
    )
    conflict = not created and any(
        getattr(run, key) != parsed[key]
        for key in ("accession", "specimen_type", "sample_kind")
    )
    if device.profile != receipt.profile:
        conflict = True
    patient = parsed["sample_kind"] == "patient"
    canonical = (
        resolve_accession(device, parsed["accession"])
        if patient and not conflict
        else None
    )
    tube = None
    if canonical:
        sync_device(device, accession=canonical)
        tube = Specimen.objects.get(
            facility_id=device.gateway.facility_id, accession_identifier=canonical
        )
    review = False
    for source in parsed["analytes"]:
        row = SourceAnalyte(
            run=run, receipt=receipt, code=source["code"], source=source
        )
        if identity == "collision" or conflict:
            row.disposition = "review"
            row.reason = "Run or message identity conflicts with the earlier receipt. Verify the original."
            _issue(receipt, row.reason)
            row.save()
        elif not patient:
            row.disposition = "control"
            row.save()
        else:
            _apply(row, tube, parsed)
        review |= row.disposition == "review"
    return _outcome(
        receipt, "review" if review else ("processed" if patient else "withheld")
    )
