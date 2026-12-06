"""Project only eligible, freshly read stock CARE orders into the private assignment ledger."""

import hashlib
import json
from collections import Counter
from datetime import datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .care_api import CareUnavailable, client
from .clinical_models import BenchRoute, ScanCursor, SourceAnalyte, TubeAlias, TubeLink
from .models import Assignment, Attempt, Device, Issue, Mapping
from .services import active, expire_attempts, revise_assignment


def scoped(facility_id):
    care = client()
    if care.facility != str(facility_id):
        raise CareUnavailable(
            "The connector is configured for a different CARE facility."
        )
    return care


def list_definitions(facility_uuid, title=""):
    return scoped(facility_uuid).definitions(title)


def get_definition(device, definition_id):
    matches = [
        d
        for d in list_definitions(device.gateway.facility_id)
        if d["id"] == str(definition_id)
    ]
    if len(matches) != 1:
        raise ValidationError(
            "Choose an observation definition from this CARE facility."
        )
    return matches[0]


def tube_for(facility_id, scanned):
    care = scoped(facility_id)
    alias = TubeAlias.objects.filter(facility_id=facility_id, code=scanned).first()
    status, direct = care.label(scanned)
    if status == "blocked":
        return None
    if alias:
        # Even an alias must resolve a fresh, unique stock CARE specimen in this facility.
        canonical = care.tube(alias.accession)
        if (
            not canonical
            or str(alias.specimen_id) != canonical[1]["id"]
            or (direct and direct[1]["id"] != canonical[1]["id"])
        ):
            return None
        return canonical
    return direct


def collected(tube):
    return tube.get("status") == "available" and bool(
        tube.get("received_time")
        or (tube.get("collection") or {}).get("collected_date_time")
    )


def resolve_accession(device, scanned):
    found = tube_for(device.gateway.facility_id, scanned)
    return found[1]["accession_identifier"] if found and collected(found[1]) else None


def identity(order):
    encounter = order["encounter"]
    return encounter["facility"]["id"], encounter["id"], encounter["patient"]["id"]


def valid_order(order, owner, tube):
    return bool(
        order
        and owner
        and collected(tube)
        and order.get("status") == "active"
        and order.get("intent") == "order"
        and not order.get("do_not_perform")
        and order.get("activity_definition")
        and identity(order) == identity(owner)
    )


def approvals(device, definition, tube):
    specimen_type = (tube.get("specimen_type") or {}).get("code", "")
    method = (definition.get("method") or {}).get("code", "")
    latest = (
        Mapping.objects.filter(
            device=device, specimen_type=specimen_type, method=method
        )
        .order_by("direction", "source_code", "-version")
        .distinct("direction", "source_code")
    )
    maps = [m for m in latest if str(m.definition_id) == definition["id"]]
    result = [m for m in maps if m.direction == "result"]
    order = [
        m
        for m in maps
        if m.direction == ("result" if device.mode == "results" else "order")
    ]
    approved_unit = (definition.get("permitted_unit") or {}).get("code", "")
    if len(order) != 1 or not result or any(m.unit != approved_unit for m in maps):
        return None
    return {
        "code": order[0].source_code,
        "definition_id": definition["id"],
        "definition_slug": definition["slug"],
        "definition_version": definition.get("version"),
        "value_type": definition.get("permitted_data_type"),
        "mapping_id": str(order[0].pk),
        "order_mapping_version": order[0].version,
        "specimen_type": specimen_type,
        "method": method,
        "result_mappings": [
            {
                "id": str(m.pk),
                "code": m.source_code,
                "unit": m.unit,
                "version": m.version,
                "coding_system": m.coding_system,
            }
            for m in result
        ],
    }


def warn(device, code, order, detail):
    Issue.objects.get_or_create(
        device=device, code=code, detail=f"{detail} Order {order['id']}.", open=True
    )


def _routed(device, order, tube, definition):
    previous = (
        Attempt.objects.filter(
            assignment__device__gateway__tenant=device.gateway.tenant,
            assignment__device__gateway__facility_id=device.gateway.facility_id,
            assignment__service_request_id=order["id"],
            assays__contains=[{"definition_id": definition["id"]}],
        )
        .exclude(assignment__device=device, assignment__specimen_id=tube["id"])
        .exclude(
            assignment__status="reconciled",
            assignment__evidence__confirmed_disposition="not_run",
        )
    )
    if previous.exclude(
        status__in=["claimed", "expired", "rejected", "canceled", "suppressed"]
    ).exists():
        warn(
            device,
            "prior_bench_attempt",
            order,
            "Check previous instrument delivery before rerouting.",
        )
        return False
    route = BenchRoute.objects.filter(
        facility_id=device.gateway.facility_id,
        service_request_id=order["id"],
        definition_id=definition["id"],
    ).first()
    if route:
        return route.device_id == device.pk and str(route.specimen_id) == tube["id"]
    linked_other = (
        TubeLink.objects.filter(
            facility_id=device.gateway.facility_id, service_request_id=order["id"]
        )
        .exclude(specimen_id=tube["id"])
        .exists()
    )
    aliquots = [
        t
        for t in order.get("specimens") or []
        if t["id"] != tube["id"]
        and collected(t)
        and t.get("specimen_type", {}).get("code") == tube["specimen_type"].get("code")
    ]
    peers = Device.objects.filter(
        gateway__facility_id=device.gateway.facility_id,
        gateway__tenant=device.gateway.tenant,
        gateway__revoked=False,
        status__in=["simulated", "bench_verified"],
    ).exclude(pk=device.pk)
    if linked_other or aliquots or any(approvals(p, definition, tube) for p in peers):
        warn(
            device,
            "choose_route",
            order,
            "Choose the ordered assay, tube and bench explicitly.",
        )
        return False
    return True


def remote_observations(care, order):
    observations = []
    for r in order.get("diagnostic_reports") or []:
        report = care.report(identity(order)[2], r["id"])
        if not report or (report.get("service_request") or {}).get("id") != order["id"]:
            raise CareUnavailable()
        for observation in report.get("observations") or []:
            observations.append((report, observation))
    return observations


def observation_matches(obs, expected, username):
    """Prove a remote observation belongs to this exact write intent."""
    actual = obs.get("value") or {}
    try:
        same_time = datetime.fromisoformat(
            obs["effective_datetime"]
        ) == datetime.fromisoformat(expected["effective_datetime"])
    except (KeyError, TypeError, ValueError):
        same_time = False
    return (
        obs.get("note") == expected["note"]
        and same_time
        and obs.get("value_type") == expected.get("value_type")
        and obs.get("status") == "final"
        and (obs.get("updated_by") or {}).get("username") == username
        and (obs.get("created_by") or {}).get("username") == username
        and (obs.get("observation_definition") or {}).get("id")
        == expected["definition_id"]
        and actual.get("value") == expected["value"].get("value")
        and (actual.get("unit") or {}).get("code")
        == (expected["value"].get("unit") or {}).get("code")
        and (actual.get("unit") or {}).get("system")
        == (expected["value"].get("unit") or {}).get("system")
    )


def _assays(device, owner, order, tube, panel):
    if (
        not valid_order(order, owner, tube)
        or not panel
        or panel.get("status") != "active"
        or any(r["status"] == "final" for r in order.get("diagnostic_reports") or [])
    ):
        return []
    manual = set()
    if device.mode != "results":
        care = client()
        local = SourceAnalyte.objects.filter(
            assignment__device=device,
            assignment__specimen_id=tube["id"],
            assignment__service_request_id=order["id"],
        )
        observations = remote_observations(care, order)
        if observations:
            posted = {
                str(x)
                for x in local.filter(disposition="posted").values_list(
                    "observation_id", flat=True
                )
            }
            # A poll can race the window between native commit and the worker's
            # local readback. Only exact clinical content, target and author may
            # identify that observation as coming from the bridge.
            pending = {
                (str(report), expected["note"]): expected
                for report, expected in local.filter(
                    disposition="pending", attempted_at__isnull=False
                ).values_list("report_id", "expected")
            }
            for report, observation in observations:
                proof = pending.get((report["id"], observation.get("note")))
                if observation["id"] not in posted and not (
                    proof and observation_matches(observation, proof, care.username)
                ):
                    manual.add(
                        (observation.get("observation_definition") or {}).get("id")
                    )
    assays = []
    for definition in panel.get("observation_result_requirements") or []:
        if (definition.get("facility") or {}).get("id") != str(
            device.gateway.facility_id
        ) or definition.get("status") != "active":
            warn(
                device,
                "inactive_definition",
                order,
                "Check the active facility observation definition.",
            )
            continue
        if definition["id"] in manual:
            continue
        approval = approvals(device, definition, tube)
        if not approval:
            warn(
                device,
                "missing_mapping",
                order,
                "Check order and result assay approvals.",
            )
        elif _routed(device, order, tube, definition):
            assays.append(approval)
    return assays


def _withdraw(device, item):
    revise_assignment(
        device,
        item.service_request_id,
        item.specimen_id,
        item.accession,
        [],
        False,
        mode=device.mode,
    )


def _project(device, owner, tube):
    care = scoped(device.gateway.facility_id)
    links = TubeLink.objects.filter(
        facility_id=care.facility, specimen_id=tube["id"]
    ).exclude(service_request_id=owner["id"])
    orders = [owner, *[care.order(link.service_request_id) for link in links]]
    plan = []
    for order in orders:
        if not order:
            continue
        panel = care.panel(order) if valid_order(order, owner, tube) else None
        assays = _assays(device, owner, order, tube, panel)
        # Stock CARE offers the current resource and modification timestamp. The
        # timestamp fences changed-and-restored order state observed between polls.
        observed = {
            "modified": order.get("modified_date"),
            "status": order.get("status"),
            "intent": order.get("intent"),
            "tube_status": tube.get("status"),
            "received_time": tube.get("received_time"),
            "collection_time": (tube.get("collection") or {}).get(
                "collected_date_time"
            ),
            "collected": collected(tube),
            "specimen_type": tube.get("specimen_type"),
            "panel": (panel or {}).get("id"),
            "panel_version": (panel or {}).get("version"),
        }
        token = hashlib.sha256(
            json.dumps(observed, sort_keys=True).encode()
        ).hexdigest()
        plan.append((order, assays, token))
    duplicate_codes = Counter(
        assay["code"] for _, assays, _ in plan for assay in assays
    )
    for order, assays, token in plan:
        if any(duplicate_codes[a["code"]] > 1 for a in assays):
            warn(
                device,
                "overlapping_panel",
                order,
                "Choose separate runs for overlapping orders on this tube.",
            )
            assays = [a for a in assays if duplicate_codes[a["code"]] == 1]
        old = Assignment.objects.filter(
            device=device,
            service_request_id=order["id"],
            specimen_id=tube["id"],
            parent=None,
        ).first()
        if old and old.evidence.get("authority") not in {None, token}:
            _withdraw(device, old)
        work = revise_assignment(
            device,
            order["id"],
            tube["id"],
            tube["accession_identifier"],
            assays,
            bool(assays),
            mode=device.mode,
        )
        if work and work.evidence.get("authority") != token:
            work.evidence = {**work.evidence, "authority": token}
            work.save(update_fields=["evidence"])
    return {(o["id"], tube["id"]) for o, _, _ in plan}


def _order_labels(device, order_ids):
    care = scoped(device.gateway.facility_id)
    labels = set(
        Assignment.objects.filter(
            device=device, parent=None, service_request_id__in=order_ids
        ).values_list("accession", flat=True)
    )
    for order_id in order_ids:
        order = care.order(order_id)
        if order:
            labels.update(
                t["accession_identifier"] for t in order.get("specimens") or []
            )
        labels.update(
            TubeLink.objects.filter(
                facility_id=care.facility, service_request_id=order_id
            ).values_list("accession", flat=True)
        )
    return labels


def _order_ids(device):
    care = scoped(device.gateway.facility_id)
    # Closed orders can vanish from a discovery list; include every existing assignment.
    existing = Assignment.objects.filter(device=device, parent=None).values_list(
        "service_request_id", flat=True
    )
    return sorted(care.discovery().union(str(pk) for pk in existing))


@transaction.atomic
def _sync_label(device, label):
    device = Device.objects.select_for_update(no_key=True).get(pk=device.pk)
    if not active(device) or device.gateway.revoked:
        return
    found = scoped(device.gateway.facility_id).tube(label)
    seen = _project(device, *found) if found else set()
    previous = Assignment.objects.filter(device=device, parent=None, accession=label)
    for item in previous:
        if (str(item.service_request_id), str(item.specimen_id)) not in seen:
            _withdraw(device, item)


def sync_device(device, accession=None):
    if accession is not None:
        _sync_label(device, accession)
        return
    if active(device) and not device.gateway.revoked:
        for label in sorted(_order_labels(device, _order_ids(device))):
            _sync_label(device, label)


def refresh_for_lease(device):
    candidate = (
        Assignment.objects.filter(device=device, mode="push", status="available")
        .exclude(sourceanalyte__disposition="posted")
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
        .order_by("created_at", "id")
        .first()
    )
    if candidate:
        sync_device(device, accession=candidate.accession)
        return candidate.pk
    return None


def reconcile_page(device):
    with transaction.atomic():
        device = Device.objects.select_for_update(no_key=True).get(pk=device.pk)
        if not active(device) or device.gateway.revoked:
            return
        expire_attempts(device)
    # A complete site-wide pull can take longer than a native barcode deadline.
    # Discovery runs outside any device lock. The worker commits a single order
    # per pass; query and pre-transmit confirmation always refresh their own label.
    order_ids = _order_ids(device)
    cursor, _ = ScanCursor.objects.get_or_create(device=device)
    index = cursor.next_offset % len(order_ids) if order_ids else 0
    if order_ids:
        for label in sorted(_order_labels(device, [order_ids[index]])):
            _sync_label(device, label)
    cursor.next_offset = index + 1 if index + 1 < len(order_ids) else 0
    if not cursor.next_offset:
        cursor.completed_at = timezone.now()
    cursor.save(update_fields=["next_offset", "completed_at"])


def dashboard_clinical_links(facility_id):
    rows = SourceAnalyte.objects.filter(
        run__device__gateway__tenant=settings.LABCONNECT_TENANT,
        run__device__gateway__facility_id=facility_id,
        observation_id__isnull=False,
        report_id__isnull=False,
    ).order_by("-receipt__received_at")[:300]
    return [
        {
            "assignment_id": str(row.assignment_id),
            "observation__diagnostic_report__external_id": str(row.report_id),
            "observation__patient__external_id": str(row.patient_id),
        }
        for row in rows
    ]


def process_receipt(receipt_id):
    from .clinical_results import process_receipt as process

    return process(receipt_id)
