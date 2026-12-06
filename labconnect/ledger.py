"""Delivery ledger. All changes to work or attempts run under the device lock."""

import uuid
from datetime import timedelta
from importlib import import_module

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError


class Conflict(APIException):
    status_code = 409
    default_detail = "The requested transition is no longer available."


def active(device):
    return (
        device.status in {"simulated", "bench_verified"} and not device.effective_paused
    )


def eligible_now(item):
    return item.expires_at is None or item.expires_at > timezone.now()


def work_rows(item):
    return [
        dict(
            work_id=str(item.id),
            version=item.revision,
            order_code=assay["code"],
            specimen_type=assay["specimen_type"],
            accession=item.accession,
        )
        for assay in item.assays
    ]


class DeliveryLedger:
    """Shared transitions for a local ledger and its chosen clinical authority."""

    def __init__(self, models, clinical_module, *, lease_candidate=None):
        self.models = models
        self.clinical_module = clinical_module
        self.lease_candidate = lease_candidate

    @property
    def clinical(self):
        return import_module(self.clinical_module)

    def audit(self, gateway, action, subject, *, device=None, actor=None, **details):
        self.models.Audit.objects.create(
            gateway=gateway,
            device=device,
            actor=actor,
            action=action,
            subject=subject,
            details=details,
        )

    def save_revision(self, item, eligible):
        self.models.AssignmentRevision.objects.create(
            assignment=item,
            revision=item.revision,
            delivery_id=item.delivery_id,
            accession=item.accession,
            profile=item.device.profile,
            assays=item.assays,
            eligible=eligible,
        )

    def require_review(self, item, code, detail):
        self.models.Issue.objects.get_or_create(
            device=item.device,
            assignment=item,
            code=code,
            open=True,
            defaults={"detail": detail},
        )

    @transaction.atomic
    def revise_assignment(
        self,
        device,
        service_request_id,
        specimen_id,
        accession,
        assays,
        eligible,
        mode="query",
    ):
        """Persist authoritative intent. An amendment cannot undo a wire exchange."""
        device = self.models.Device.objects.select_for_update(no_key=True).get(
            pk=device.pk
        )
        item = (
            self.models.Assignment.objects.select_for_update(no_key=True)
            .filter(
                device=device,
                service_request_id=service_request_id,
                specimen_id=specimen_id,
                parent=None,
            )
            .first()
        )
        eligible = bool(eligible and assays)
        if not item:
            if not eligible:
                return None
            item = self.models.Assignment.objects.create(
                device=device,
                service_request_id=service_request_id,
                specimen_id=specimen_id,
                accession=accession,
                assays=assays,
                mode=mode,
            )
            self.save_revision(item, True)
            return item
        previous = self.models.AssignmentRevision.objects.get(
            delivery_id=item.delivery_id
        )
        if (item.assays, item.accession, previous.eligible) == (
            assays,
            accession,
            eligible,
        ):
            return item
        # A child rerun uses the same authority. A changed order invalidates every open child.
        for child in (
            self.models.Assignment.objects.select_for_update(no_key=True)
            .filter(parent=item)
            .exclude(status__in=["completed", "canceled"])
        ):
            if child.status in {"available", "claimed"}:
                child.status = "canceled"
            else:
                child.status = "reconciliation"
                self.require_review(
                    child,
                    "amended_rerun",
                    "The order changed after the repeat could have started. Verify at the bench.",
                )
            child.save(update_fields=["status"])
        if item.status in {"available", "claimed", "canceled"}:
            item.status = "available" if eligible else "canceled"
            item.mode = (
                mode  # An explicit push authorized only the superseded revision.
            )
        else:
            item.status = "reconciliation"
            self.require_review(
                item,
                "amended_after_presentation",
                "The order changed after presentation. Confirm the instrument run before proceeding.",
            )
        item.assays = assays
        item.accession = accession
        item.revision += 1
        item.delivery_id = uuid.uuid4()
        item.save()
        self.save_revision(item, eligible)
        return item

    def _attempt(self, item, mode, status, wire, request_id=""):
        return self.models.Attempt.objects.create(
            assignment=item,
            delivery_id=item.delivery_id,
            revision=item.revision,
            mode=mode,
            status=status,
            wire=wire,
            assays=item.assays,
            request_id=request_id,
            lease_until=timezone.now() + timedelta(seconds=30),
        )

    def query(self, device, payload):
        from .protocol import parse_query, render_query_response

        question = parse_query(device.profile, payload)
        if not active(device) or "query" not in device.capabilities:
            return render_query_response(
                device.profile, question, [], "unavailable"
            ), []
        accession = self.clinical.resolve_accession(device, question["accession"])
        if accession is None:
            return render_query_response(device.profile, question, [], "unknown"), []
        self.clinical.sync_device(device, accession=accession)
        if (
            self.models.Assignment.objects.filter(
                device=device,
                accession=accession,
                mode="query",
                status__in=["unknown", "transmitting", "reconciliation"],
            )
            .exclude(assays=[])
            .exists()
        ):
            return render_query_response(
                device.profile, question, [], "unavailable"
            ), []
        items = [
            item
            for item in self.models.Assignment.objects.select_for_update(no_key=True)
            .exclude(sourceanalyte__disposition="posted")
            .filter(
                device=device,
                accession=accession,
                mode="query",
                status__in=["available", "sent"],
            )
            .order_by("id")
            if eligible_now(item)
        ]
        rows = [row for item in items for row in work_rows(item)]
        wire = render_query_response(
            device.profile,
            {**question, "accession": accession},
            rows,
            "ok" if rows else "empty",
        )
        attempts = []
        for item in items:
            attempt = self._attempt(
                item, "query", "transmitting", wire, question["message_id"]
            )
            # A concurrent lookup must re-evaluate authority. Profile work IDs deduplicate repeated presentation.
            item.status = "sent" if item.status == "sent" else "transmitting"
            item.save(update_fields=["status"])
            attempts.append(attempt)
        return wire, attempts

    def expire_attempts(self, device):
        """Only unconfirmed leases are reclaimable. An abandoned send always needs a decision."""
        for attempt in (
            self.models.Attempt.objects.select_for_update(no_key=True)
            .filter(
                assignment__device=device,
                status__in=["claimed", "transmitting"],
                lease_until__lt=timezone.now(),
            )
            .select_related("assignment")
        ):
            item = attempt.assignment
            if attempt.status == "claimed":
                attempt.status = "expired"
                if item.delivery_id == attempt.delivery_id and item.status == "claimed":
                    item.status = "available"
                    item.save(update_fields=["status"])
            else:
                attempt.status = "unknown"
                if item.delivery_id == attempt.delivery_id and item.status in {
                    "transmitting",
                    "sent",
                }:
                    item.status = "unknown"
                    item.save(update_fields=["status"])
                self.require_review(
                    item,
                    "unknown_delivery",
                    "No definitive instrument outcome was recorded. Check the instrument worklist.",
                )
            attempt.save(update_fields=["status", "updated_at"])

    def lease(self, device):
        from .protocol import render_order

        self.expire_attempts(device)
        if not active(device) or "push" not in device.capabilities:
            return None
        work = (
            self.models.Assignment.objects.select_for_update(no_key=True)
            .filter(device=device, mode="push", status="available")
            .exclude(sourceanalyte__disposition="posted")
            .order_by("created_at", "id")
        )
        if self.lease_candidate:
            refreshed = getattr(self.clinical, self.lease_candidate)(device)
            if refreshed is None:
                return None
            work = work.filter(pk=refreshed)
        else:
            self.clinical.sync_device(device)
        for item in work:
            if not eligible_now(item):
                continue
            attempt = self._attempt(
                item, "push", "claimed", render_order(device.profile, work_rows(item))
            )
            item.status = "claimed"
            item.save(update_fields=["status"])
            return attempt
        return None

    def confirm(self, device, attempt):
        self.clinical.sync_device(device, accession=attempt.assignment.accession)
        item = self.models.Assignment.objects.select_for_update(no_key=True).get(
            pk=attempt.assignment_id
        )
        if (
            not active(device)
            or "push" not in device.capabilities
            or attempt.status != "claimed"
            or item.status != "claimed"
            or item.delivery_id != attempt.delivery_id
            or attempt.lease_until <= timezone.now()
            or not eligible_now(item)
        ):
            return False
        attempt.status = item.status = "transmitting"
        attempt.lease_until = timezone.now() + timedelta(seconds=30)
        attempt.save(update_fields=["status", "lease_until", "updated_at"])
        item.save(update_fields=["status"])
        return True

    @transaction.atomic
    def outcome(self, device, attempt, state, response, transmission=None):
        from .protocol import parse_ack

        targets = (
            {"acknowledged", "rejected", "unknown"}
            if attempt.mode == "push"
            else {"sent", "unknown"}
        )
        if state not in targets:
            raise ValidationError("Unexpected delivery outcome.")
        if transmission:
            length = len(attempt.wire)
            count = transmission["byte_count"]
            if (
                transmission["expected_bytes"] != length
                or not 0 <= count <= length
                or (
                    state != "unknown"
                    and (count != length or transmission["ack_class"] != "complete")
                )
            ):
                raise ValidationError(
                    "Transmission evidence does not match the authorized wire exchange."
                )
            event, _ = self.models.Audit.objects.get_or_create(
                gateway=device.gateway,
                device=device,
                subject=attempt.id,
                action="transport_" + state,
                defaults={"details": transmission},
            )
            if event.details != transmission:
                raise Conflict(
                    "Outcome replay conflicts with the original transmission evidence."
                )
        if attempt.status == state:
            if attempt.response is None and state == "unknown":
                # Lease expiry can precede the edge's first upload of a partial native ACK.
                attempt.response = response
                attempt.save(update_fields=["response", "updated_at"])
                return
            if bytes(attempt.response or b"") != response:
                raise Conflict("Outcome replay conflicts with the original response.")
            return
        if attempt.status not in {"transmitting", "unknown"}:
            raise Conflict("Attempt is not awaiting an instrument outcome.")
        item = self.models.Assignment.objects.select_for_update(no_key=True).get(
            pk=attempt.assignment_id
        )
        if state in {"acknowledged", "rejected"}:
            ack = parse_ack(device.profile, response)
            if ack["message_id"] != f"{item.id}.{attempt.revision}" or (
                ack["code"] == "AA"
            ) != (state == "acknowledged"):
                raise ValidationError(
                    "The acknowledgment does not match this delivery."
                )
        attempt.status = state
        attempt.response = response
        attempt.save(update_fields=["status", "response", "updated_at"])
        if item.delivery_id == attempt.delivery_id and item.status in {
            "transmitting",
            "sent",
            "unknown",
        }:
            item.status = state
            item.save(update_fields=["status"])
        if state in {"unknown", "rejected"}:
            self.require_review(
                item,
                "instrument_" + state,
                "Check the instrument worklist and resolve this delivery before a repeat.",
            )
        self.audit(
            device.gateway,
            "delivery_" + state,
            attempt.id,
            device=device,
            revision=attempt.revision,
        )
