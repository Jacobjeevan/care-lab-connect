"""Project CARE orders into device work; all clinical identifiers at boundaries are external UUIDs."""

from collections import Counter

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.observation import Observation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.service_request import ServiceRequest
from care.emr.models.specimen import Specimen
from care.security.authorization.base import AuthorizationController
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .clinical_models import (
    AuthorityEvent,
    BenchRoute,
    ReconciliationCursor,
    SourceAnalyte,
    TubeAlias,
    TubeLink,
)
from .models import Assignment, Attempt, Device, Issue, Mapping

ACTIVE = ("simulated", "bench_verified")


def allowed(user, permission, order):
    return bool(
        user
        and user.is_active
        and order.encounter_id
        and AuthorizationController.call(permission, user, order)
    )


def find_tube(facility_id, scanned, *, available=True):
    """Scope before matching. If a new canonical label collides with an alias, fail closed."""
    scope = Specimen.objects.filter(facility_id=facility_id)
    ids = set(
        scope.filter(accession_identifier=scanned).values_list("pk", flat=True)[:2]
    )
    ids.update(
        TubeAlias.objects.filter(facility_id=facility_id, code=scanned).values_list(
            "specimen_id", flat=True
        )
    )
    if len(ids) != 1:
        return None
    candidates = scope.filter(pk=ids.pop())
    if available:
        candidates = candidates.filter(status="available")
    specimen = candidates.select_related("encounter", "service_request").first()
    if (
        specimen
        and scope.filter(accession_identifier=specimen.accession_identifier).count()
        == 1
    ):
        return specimen
    return None


def resolve_accession(device, scanned):
    specimen = find_tube(device.gateway.facility_id, scanned)
    return specimen.accession_identifier if specimen else None


def _collected(tube):
    return bool(
        tube.status == "available"
        and (tube.received_time or (tube.collection or {}).get("collected_date_time"))
    )


def valid_order(order, tube, device):
    return bool(
        _collected(tube)
        and order.status == "active"
        and order.intent == "order"
        and not order.do_not_perform
        and order.activity_definition_id
        and order.encounter_id
        and order.patient_id == tube.patient_id
        and order.encounter_id == tube.encounter_id
        and order.facility_id == tube.facility_id == device.gateway.facility_id
        and order.encounter.facility_id == order.facility_id
        and order.activity_definition.facility_id == order.facility_id
        and device.status in ACTIVE
        and not device.effective_paused
        and not device.gateway.revoked
        and allowed(device.clinical_user, "can_read_service_request", order)
        and allowed(device.clinical_user, "can_read_specimen", order)
    )


def _current_mappings(device, specimen_type, method):
    # Version is scoped to source code, direction, specimen, method and device.
    # Filtering by definition before picking the latest would resurrect retired approvals.
    return list(
        Mapping.objects.filter(
            device=device, specimen_type=specimen_type, method=method
        )
        .order_by("direction", "source_code", "-version")
        .distinct("direction", "source_code")
    )


def _approval(device, definition, tube):
    specimen_type = (tube.specimen_type or {}).get("code", "")
    method = (definition.method or {}).get("code", "")
    approvals = [
        m
        for m in _current_mappings(device, specimen_type, method)
        if m.definition_id == definition.external_id
    ]
    results = [m for m in approvals if m.direction == "result"]
    orders = [
        m
        for m in approvals
        if m.direction == ("result" if device.mode == "results" else "order")
    ]
    if len(orders) != 1 or not results:
        return None
    order = orders[0]
    return {
        "code": order.source_code,
        "definition_id": str(definition.external_id),
        "mapping_id": str(order.id),
        "order_mapping_version": order.version,
        "specimen_type": specimen_type,
        "method": method,
        "result_mappings": [
            {
                "id": str(m.id),
                "code": m.source_code,
                "unit": m.unit,
                "coding_system": m.coding_system,
                "version": m.version,
            }
            for m in results
        ],
    }


def _warn(device, code, order, definition=None):
    target = str(definition.external_id) if definition else str(order.external_id)
    detail = f"{code.replace('_', ' ').capitalize()}. Review order {order.external_id}, target {target}."
    Issue.objects.get_or_create(device=device, code=code, detail=detail, open=True)


def _route(order, tube, definition, device):
    prior = Attempt.objects.filter(
        assignment__service_request_id=order.external_id,
        assays__contains=[{"definition_id": str(definition.external_id)}],
    ).exclude(assignment__device=device, assignment__specimen_id=tube.external_id)
    prior = prior.exclude(
        assignment__status="reconciled",
        assignment__evidence__confirmed_disposition="not_run",
    )
    if prior.exclude(
        status__in=["claimed", "canceled", "suppressed", "expired", "rejected"]
    ).exists():
        _warn(device, "check_prior_bench_attempt", order, definition)
        return False
    explicit = BenchRoute.objects.filter(
        service_request=order, definition=definition
    ).first()
    if explicit:
        return explicit.specimen_id == tube.pk and explicit.device_id == device.pk
    other_tubes = (
        Specimen.objects.filter(
            facility_id=tube.facility_id, specimen_type__code=tube.specimen_type["code"]
        )
        .filter(
            Q(service_request=order)
            | Q(
                id__in=TubeLink.objects.filter(service_request=order).values(
                    "specimen_id"
                )
            )
        )
        .exclude(pk=tube.pk)
    )
    if any(_collected(other) for other in other_tubes):
        _warn(device, "select_aliquot", order, definition)
        return False
    peers = Device.objects.filter(
        gateway__facility_id=tube.facility_id,
        gateway__tenant=device.gateway.tenant,
        gateway__revoked=False,
        status__in=ACTIVE,
    ).exclude(pk=device.pk)
    if any(_approval(peer, definition, tube) for peer in peers):
        _warn(device, "select_bench", order, definition)
        return False
    return True


def _assays(order, tube, device):
    if not valid_order(order, tube, device):
        return []
    if DiagnosticReport.objects.filter(service_request=order, status="final").exists():
        return []
    requirements = order.activity_definition.observation_result_requirements
    definitions = ObservationDefinition.objects.filter(
        pk__in=requirements, facility_id=order.facility_id, status="active"
    ).order_by("external_id")
    if len(definitions) != len(set(requirements)) or not requirements:
        _warn(device, "check_panel_definitions", order)
    recorded = set()
    if device.mode != "results":
        # Locally posted partials keep the issued panel stable while late fragments
        # arrive. A manual result or a result from another bench already supplies
        # the ordered measurement and must not trigger a fresh analyzer run.
        recorded = set(
            Observation.objects.filter(diagnostic_report__service_request=order)
            .exclude(
                pk__in=SourceAnalyte.objects.filter(
                    assignment__device=device,
                    assignment__specimen_id=tube.external_id,
                    disposition="posted",
                ).values("observation_id")
            )
            .values_list("observation_definition_id", flat=True)
        )
    assays = []
    for definition in definitions:
        if definition.pk in recorded:
            continue
        approval = _approval(device, definition, tube)
        if not approval:
            _warn(device, "check_assay_approvals", order, definition)
        elif _route(order, tube, definition, device):
            assays.append(approval)
    return assays


def _publish_projection(device, order, tube, assays):
    from .services import revise_assignment

    existing = Assignment.objects.filter(
        device=device,
        service_request_id=order.external_id,
        specimen_id=tube.external_id,
        parent=None,
    ).first()
    if not assays and not existing:
        return
    source = Q(resource="emr_servicerequest", resource_id=order.external_id) | Q(
        resource="emr_specimen", resource_id=tube.external_id
    )
    if order.activity_definition_id:
        source |= Q(
            resource="emr_activitydefinition",
            resource_id=order.activity_definition.external_id,
        )
    events = AuthorityEvent.objects.filter(source, facility_pk=tube.facility_id)
    head = events.order_by("-pk").values_list("pk", flat=True).first() or 0
    if existing and head > existing.evidence.get("authority_event", 0):
        # A committed change may have been reversed between polls. Withdraw the old
        # version before projecting the current one; issued work must be reconciled.
        revise_assignment(
            device,
            order.external_id,
            tube.external_id,
            tube.accession_identifier,
            [],
            False,
            mode=device.mode,
        )
    item = revise_assignment(
        device,
        order.external_id,
        tube.external_id,
        tube.accession_identifier,
        assays,
        bool(assays),
        mode=device.mode,
    )
    if item and item.evidence.get("authority_event") != head:
        item.evidence = {**item.evidence, "authority_event": head}
        item.save(update_fields=["evidence"])


def _sync_tube(device, tube):
    from .services import revise_assignment

    order_ids = set(
        TubeLink.objects.filter(specimen=tube).values_list(
            "service_request_id", flat=True
        )
    )
    if tube.service_request_id:
        order_ids.add(tube.service_request_id)
    # Serialize work derivation against CARE amendments/revocations at the authoritative order.
    orders = (
        ServiceRequest.objects.select_for_update(of=("self",), no_key=True)
        .filter(pk__in=order_ids)
        .select_related("activity_definition", "encounter")
        .order_by("pk")
    )
    orders = list(orders)
    # Lock referenced panels before observing their journal heads so a concurrent
    # panel edit cannot commit between expansion and recording the observed event.
    panels = {
        p.pk: p
        for p in ActivityDefinition.objects.select_for_update(no_key=True)
        .filter(pk__in=[o.activity_definition_id for o in orders])
        .order_by("pk")
    }
    for order in orders:
        order.activity_definition = panels.get(order.activity_definition_id)
    seen = set()
    ambiguous = (
        Specimen.objects.filter(
            facility_id=tube.facility_id, accession_identifier=tube.accession_identifier
        ).count()
        != 1
    )
    plan = [
        (order, [] if ambiguous else _assays(order, tube, device)) for order in orders
    ]
    counts = Counter(assay["code"] for _, assays in plan for assay in assays)
    for order, assays in plan:
        seen.add(order.external_id)
        if ambiguous:
            _warn(device, "duplicate_accession", order)
        if any(counts[a["code"]] > 1 for a in assays):
            # One wire code across two active requests is ambiguous without independent runs.
            _warn(device, "overlapping_orders_on_tube", order)
            assays = [a for a in assays if counts[a["code"]] == 1]
        _publish_projection(device, order, tube, assays)
    for orphan in Assignment.objects.filter(
        device=device, specimen_id=tube.external_id, parent=None
    ).exclude(service_request_id__in=seen):
        revise_assignment(
            device,
            orphan.service_request_id,
            tube.external_id,
            orphan.accession,
            [],
            False,
            mode=device.mode,
        )


@transaction.atomic
def sync_device(device, accession=None):
    """Refresh work plus withdrawals before online query/lease; never trust an edge cache."""
    from .services import revise_assignment

    device = Device.objects.select_for_update(no_key=True).get(pk=device.pk)
    if device.effective_paused:
        return
    tubes = Specimen.objects.filter(facility_id=device.gateway.facility_id)
    previous = Assignment.objects.filter(device=device, parent=None)
    if accession is not None:
        tubes = tubes.filter(accession_identifier=accession)
        previous = previous.filter(accession=accession)
    for tube in tubes.select_for_update(no_key=True).order_by("pk"):
        _sync_tube(device, tube)
    for orphan in previous.exclude(specimen_id__in=tubes.values("external_id")):
        revise_assignment(
            device,
            orphan.service_request_id,
            orphan.specimen_id,
            orphan.accession,
            [],
            False,
            mode=device.mode,
        )


@transaction.atomic
def reconcile_page(device, limit=64):
    """Repeatable full cycles catch changed, late and soft-deleted rows; no timestamp race."""
    from .services import expire_attempts, revise_assignment

    device = Device.objects.select_for_update(no_key=True).get(pk=device.pk)
    if device.effective_paused:
        return
    expire_attempts(device)
    cursor, _ = ReconciliationCursor.objects.select_for_update(
        no_key=True
    ).get_or_create(device=device)
    tubes = Specimen.objects.filter(facility_id=device.gateway.facility_id)
    page = list(
        tubes.select_for_update(no_key=True)
        .filter(pk__gt=cursor.specimen_pk)
        .order_by("pk")[:limit]
    )
    for tube in page:
        _sync_tube(device, tube)
    if len(page) < limit:
        for orphan in Assignment.objects.filter(device=device, parent=None).exclude(
            specimen_id__in=tubes.values("external_id")
        ):
            revise_assignment(
                device,
                orphan.service_request_id,
                orphan.specimen_id,
                orphan.accession,
                [],
                False,
                mode=device.mode,
            )
        cursor.specimen_pk = 0
        cursor.completed_at = timezone.now()
    else:
        cursor.specimen_pk = page[-1].pk
    cursor.save()


def process_receipt(receipt_id):
    from .clinical_results import process_receipt as reconcile

    return reconcile(receipt_id)
