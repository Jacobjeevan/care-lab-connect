"""PostgreSQL regressions for custody, authorization and uncertain exchanges."""

import base64
import hashlib
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from model_bakery import baker
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from labconnect import services
from labconnect.models import (
    AssignmentRevision,
    Attempt,
    Audit,
    Device,
    Gateway,
    Issue,
    Receipt,
)

VECTORS = json.loads((Path(__file__).parent / "protocol/vectors/cbc.json").read_text())


@override_settings(LABCONNECT_TENANT="test-tenant", LABCONNECT_DEMO=True)
class CustodyAndDeliveryTests(APITestCase):
    def setUp(self):
        self.operator = baker.make("users.User", is_superuser=True, is_active=True)
        self.facility = baker.make("facility.Facility", created_by=self.operator)
        self.gateway = Gateway.objects.create(
            tenant="test-tenant", facility=self.facility, name="Floor 1"
        )
        self.device = Device.objects.create(
            gateway=self.gateway,
            name="CBC",
            profile="cbc-hl7-v1",
            mode="query",
            capabilities=["results", "push", "query"],
            connection={},
            status="draft",
        )
        self.base = f"/api/labconnect/v1/facilities/{self.facility.external_id}/"
        self.edge = "/api/labconnect/v1/edge/"
        self.order_id, self.tube_id = uuid4(), uuid4()
        self.assays = [
            {"code": "WBC", "specimen_type": "EDTA"},
            {"code": "HGB", "specimen_type": "EDTA"},
        ]

    def edge_post(self, name, data, token=""):
        self.client.force_authenticate(None)
        return self.client.post(
            self.edge + name + "/",
            data,
            format="json",
            HTTP_AUTHORIZATION="Bearer " + token,
        )

    def provision(self):
        self.client.force_authenticate(self.operator)
        enrollment = self.client.post(
            self.base + "enroll/", {"name": "South wing"}, format="json"
        ).data
        resp = self.edge_post("enroll", {"credential": enrollment["credential"]})
        self.assertEqual(resp.status_code, 200)
        return enrollment, resp.data["token"]

    def test_credential_uses_once_rotates_and_revokes(self):
        enrollment, token = self.provision()
        self.assertIn(
            self.edge_post(
                "enroll", {"credential": enrollment["credential"]}
            ).status_code,
            (401, 403),
        )
        self.assertEqual(self.edge_post("config", {}, token).status_code, 200)
        self.client.force_authenticate(self.operator)
        path = f"{self.base}gateways/{enrollment['gateway_id']}/"
        renewed = self.client.post(path + "rotate/", {}, format="json").data
        self.assertIn(self.edge_post("config", {}, token).status_code, (401, 403))
        replacement = self.edge_post(
            "enroll", {"credential": renewed["credential"]}
        ).data["token"]
        self.client.force_authenticate(self.operator)
        self.client.post(path + "revoke/", {}, format="json")
        self.assertIn(self.edge_post("config", {}, replacement).status_code, (401, 403))

    def test_cross_tenant_and_wrong_facility_are_invisible(self):
        _, token = self.provision()
        data = {"device_id": self.device.id}
        self.assertEqual(self.edge_post("lease", data, token).status_code, 404)
        with override_settings(LABCONNECT_TENANT="another-hospital"):
            self.assertIn(self.edge_post("config", {}, token).status_code, (401, 403))
        self.client.force_authenticate(baker.make("users.User", is_active=True))
        self.assertEqual(self.client.get(self.base + "dashboard/").status_code, 403)

    def test_custody_preserves_wire_and_prevents_conflicting_replays(self):
        enrollment, token = self.provision()
        Device.objects.filter(pk=self.device.pk).update(
            gateway_id=enrollment["gateway_id"]
        )
        wire = VECTORS["result"].encode()
        envelope = {
            "device_id": self.device.id,
            "edge_id": uuid4(),
            "wire_b64": base64.b64encode(wire).decode(),
            "profile": self.device.profile,
            "digest": hashlib.sha256(wire).hexdigest(),
            "captured_at": timezone.now().isoformat(),
            "metadata": {"transport": "mllp"},
        }
        original = self.edge_post("receipt", envelope, token)
        self.assertEqual(original.status_code, 200)
        self.assertEqual(original.data["status"], "commissioning")
        self.assertEqual(self.edge_post("receipt", envelope, token).data, original.data)
        self.assertEqual(bytes(Receipt.objects.get().wire), wire)
        self.assertEqual(
            self.edge_post("receipt", {**envelope, "metadata": {}}, token).status_code,
            409,
        )
        self.assertEqual(
            self.edge_post(
                "receipt", {**envelope, "digest": "f" * 64}, token
            ).status_code,
            400,
        )
        self.assertEqual(Receipt.objects.count(), 1)
        self.client.force_authenticate(self.operator)
        self.client.get(f"{self.base}receipts/{original.data['receipt_id']}/raw/")
        self.assertTrue(Audit.objects.filter(action="raw_evidence_read").exists())

    def work(self, mode="push"):
        self.device.status = "simulated"
        self.device.save()
        return services.revise_assignment(
            self.device,
            self.order_id,
            self.tube_id,
            "LC-00031",
            self.assays,
            True,
            mode,
        )

    @patch("labconnect.clinical.sync_device")
    def test_cancellation_before_send_suppresses_claim(self, _sync):
        item = self.work()
        attempt = services.lease(self.device)
        services.revise_assignment(
            self.device, self.order_id, self.tube_id, "LC-00031", [], False
        )
        self.assertFalse(services.confirm(self.device, attempt))
        item.refresh_from_db()
        self.assertEqual(item.status, "canceled")
        self.assertEqual(AssignmentRevision.objects.filter(assignment=item).count(), 2)

    @patch("labconnect.clinical.sync_device")
    def test_lost_ack_cannot_be_leased_again(self, _sync):
        item = self.work()
        attempt = services.lease(self.device)
        self.assertTrue(services.confirm(self.device, attempt))
        self.assertFalse(services.confirm(self.device, attempt))
        Attempt.objects.filter(pk=attempt.pk).update(
            lease_until=timezone.now() - timedelta(seconds=1)
        )
        self.assertIsNone(services.lease(self.device))
        item.refresh_from_db()
        self.assertEqual(item.status, "unknown")
        self.assertTrue(Issue.objects.filter(assignment=item, open=True).exists())

    @patch("labconnect.clinical.sync_device")
    def test_inflight_amendment_and_correlated_late_ack(self, _sync):
        item = self.work()
        a = services.lease(self.device)
        services.confirm(self.device, a)
        services.revise_assignment(
            self.device, self.order_id, self.tube_id, "LC-00031", self.assays[:1], True
        )
        with self.assertRaises(ValidationError) as err:
            services.outcome(self.device, a, "acknowledged", VECTORS["ack"].encode())
        self.assertEqual(err.exception.status_code, 400)
        ack = VECTORS["ack"].replace("work-31.2", f"{item.pk}.1").encode()
        services.outcome(self.device, a, "acknowledged", ack)
        services.outcome(self.device, a, "acknowledged", ack)
        item.refresh_from_db()
        self.assertEqual(item.status, "reconciliation")
        self.assertEqual(a.status, "acknowledged")
        self.assertEqual(len(a.assays), 2)
        self.assertEqual(item.revision, 2)

    @patch("labconnect.clinical.sync_device")
    @patch("labconnect.clinical.resolve_accession", return_value="LC-00031")
    def test_short_alias_and_rescan_reuse_stable_work(self, _resolve, _sync):
        item = self.work(mode="query")
        wire = VECTORS["query"].replace("LC-00031", "T-01").encode()
        first, attempts = services.query(self.device, wire)
        self.assertIn(str(item.pk).encode(), first)
        services.outcome(self.device, attempts[0], "sent", b"")
        second, rerouted = services.query(self.device, wire)
        self.assertIn(str(item.pk).encode(), second)
        self.assertEqual(attempts[0].delivery_id, rerouted[0].delivery_id)

    def test_empty_work_does_not_create_assignment(self):
        self.assertIsNone(
            services.revise_assignment(
                self.device, self.order_id, self.tube_id, "LC-00031", [], False
            )
        )

    @override_settings(AUDIT_LOG_ENABLED=True)
    def test_private_wire_evidence_stays_out_of_generic_model_diff_logs(self):
        from care.audit_log.helpers import exclude_model
        from django.conf import settings

        self.assertTrue(settings.AUDIT_LOG_ENABLED)
        self.assertTrue(exclude_model("labconnect.Receipt"))
        self.assertFalse(exclude_model("emr.Observation"))
        enrollment, token = self.provision()
        Device.objects.filter(pk=self.device.pk).update(
            gateway_id=enrollment["gateway_id"]
        )
        wire = VECTORS["result"].encode()
        with self.assertNoLogs("care.audit_log.receivers", level="INFO"):
            result = self.edge_post(
                "receipt",
                {
                    "device_id": self.device.id,
                    "edge_id": uuid4(),
                    "profile": self.device.profile,
                    "digest": hashlib.sha256(wire).hexdigest(),
                    "captured_at": timezone.now().isoformat(),
                    "wire_b64": base64.b64encode(wire).decode(),
                },
                token,
            )
        self.assertEqual(result.status_code, 200)
        self.assertTrue(
            Audit.objects.filter(
                gateway_id=enrollment["gateway_id"], action="enrolled"
            ).exists()
        )

    def test_unsupported_contract_header_does_not_consume_enrollment(self):
        self.client.force_authenticate(self.operator)
        data = self.client.post(
            self.base + "enroll/", {"name": "Setup"}, format="json"
        ).data
        self.client.force_authenticate(None)
        payload = {"credential": data["credential"]}
        result = self.client.post(
            self.edge + "enroll/", payload, format="json", HTTP_X_LABCONNECT_VERSION="2"
        )
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.edge_post("enroll", payload).status_code, 200)

    def test_profile_pause_preserves_individual_holds_and_scope(self):
        self.client.force_authenticate(self.operator)
        prefix = self.base + "profiles/cbc-hl7-v1/pause/"
        Device.objects.filter(pk=self.device.pk).update(paused=True)
        second = Device.objects.create(
            gateway=self.gateway,
            name="CBC2",
            profile=self.device.profile,
            mode="results",
            capabilities=["results"],
            connection={},
        )
        self.assertEqual(
            self.client.post(prefix, {"paused": True}, format="json").status_code, 200
        )
        self.assertTrue(Device.objects.get(pk=second.pk).effective_paused)
        self.assertEqual(
            self.client.post(prefix, {"paused": False}, format="json").status_code, 200
        )
        self.assertFalse(Device.objects.get(pk=second.pk).effective_paused)
        self.assertTrue(Device.objects.get(pk=self.device.pk).effective_paused)

    def test_explicit_send_does_not_authorize_push_of_new_revision(self):
        current = self.work(mode="push")
        amended = services.revise_assignment(
            self.device,
            self.order_id,
            self.tube_id,
            current.accession,
            self.assays[:1],
            True,
            mode="query",
        )
        self.assertEqual(amended.mode, "query")
        self.assertNotEqual(current.delivery_id, amended.delivery_id)

    def test_bench_evidence_binds_approver_direction_firmware_and_timing(self):
        from labconnect.inputs import BenchEvidence
        from labconnect.protocol import get_profile

        profile = get_profile("cbc-hl7-v1")
        direction = {"max_ms": 4000, "role": "tcp-client", "trace_sha256": "a" * 64}
        evidence = dict(
            model=profile["model"],
            firmware=profile["firmware"],
            host_mode="host bidirectional",
            date=timezone.localdate().isoformat(),
            approver=str(self.operator.external_id),
            record="urn:example:signed-bench-record",
            sha256="b" * 64,
            directions={"query": direction},
        )
        ctx = {"actor": self.operator, "directions": ["query"], "profile": profile}
        self.assertTrue(BenchEvidence(data=evidence, context=ctx).is_valid())
        changes_to_test: list[dict[str, object]] = [
            {"firmware": "unobserved"},
            {"approver": str(uuid4())},
            {"sha256": ""},
            {"directions": {}},
            {"directions": {"query": {**direction, "max_ms": 5001}}},
        ]
        for changes in changes_to_test:
            self.assertFalse(
                BenchEvidence(data={**evidence, **changes}, context=ctx).is_valid()
            )

    @patch("labconnect.clinical.sync_device")
    def test_transport_evidence_can_arrive_after_expiry_but_cannot_be_replaced(
        self, _sync
    ):
        self.work()
        at = services.lease(self.device)
        services.confirm(self.device, at)
        Attempt.objects.filter(pk=at.pk).update(
            lease_until=timezone.now() - timedelta(seconds=1)
        )
        services.expire_attempts(self.device)
        at.refresh_from_db()
        details = {
            "byte_count": len(at.wire),
            "expected_bytes": len(at.wire),
            "ack_class": "invalid_ack",
        }
        services.outcome(self.device, at, "unknown", b"partial", details)
        services.outcome(self.device, at, "unknown", b"partial", details)
        with self.assertRaises(services.Conflict):
            services.outcome(self.device, at, "unknown", b"other", details)
        self.assertEqual(bytes(at.response), b"partial")
        self.assertEqual(
            Audit.objects.get(subject=at.pk, action="transport_unknown").details,
            details,
        )

    @patch("labconnect.clinical.sync_device")
    @patch("labconnect.clinical.resolve_accession", return_value="LC-00031")
    def test_withdrawn_order_gives_no_work_even_if_the_bench_must_reconcile(
        self, _resolve, _sync
    ):
        item = self.work(mode="query")
        question = VECTORS["query"].encode()
        _, attempts = services.query(self.device, question)
        services.outcome(self.device, attempts[0], "sent", b"")
        services.revise_assignment(
            self.device,
            self.order_id,
            self.tube_id,
            item.accession,
            [],
            False,
            mode="query",
        )
        response, new_attempts = services.query(self.device, question)
        self.assertIn(b"QAK|TAG-04|NF", response)
        self.assertFalse(new_attempts)
        item.refresh_from_db()
        self.assertEqual(item.status, "reconciliation")
