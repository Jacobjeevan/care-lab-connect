"""PostgreSQL regression tests of the CARE work projection and native observations."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.encounter import Encounter
from care.emr.models.observation import Observation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.patient import Patient
from care.emr.models.service_request import ServiceRequest
from care.emr.models.specimen import Specimen
from care.facility.models.facility import Facility
from care.users.models import User
from django.db import close_old_connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from model_bakery import baker

from labconnect.clinical import reconcile_page, resolve_accession, sync_device
from labconnect.clinical_models import BenchRoute, SourceAnalyte, TubeAlias, TubeLink
from labconnect.clinical_results import process_receipt
from labconnect.models import (
    Assignment,
    Attempt,
    Device,
    Gateway,
    Issue,
    Mapping,
    Receipt,
)


class ClinicalSite:
    def setUp(self):
        from care.emr.signals.patient.base import BasePatientIdentifierConfig

        # CARE memoizes identifier-config ORM objects for the application lifetime.
        # Each Django isolated test starts after rollback of the previous objects.
        for provider in BasePatientIdentifierConfig.__subclasses__():
            provider.CACHED_CONFIG.clear()
        self.actor = baker.make(User, is_superuser=True, is_active=True)
        self.facility = baker.make(Facility, created_by=self.actor)
        self.patient = baker.make(Patient)
        self.encounter = baker.make(
            Encounter,
            facility=self.facility,
            patient=self.patient,
            facility_organization_cache=[],
        )
        gateway = Gateway.objects.create(
            tenant="synthetic", facility=self.facility, name="test"
        )
        self.device = Device.objects.create(
            gateway=gateway,
            name="analyzer",
            mode="results",
            profile="cbc-hl7-v1",
            connection={},
            status="simulated",
            clinical_user=self.actor,
        )
        self.defs = []
        for code, unit in (("WBC", "10*3/uL"), ("HGB", "g/dL")):
            definition = baker.make(
                ObservationDefinition,
                facility=self.facility,
                slug=code.lower(),
                code={"system": "urn:test", "code": code},
                status="active",
                category="laboratory",
                permitted_data_type="quantity",
                permitted_unit={"code": unit, "system": "http://unitsofmeasure.org"},
                method=None,
                qualified_ranges=[],
                component=[],
            )
            Mapping.objects.create(
                device=self.device,
                version=1,
                direction="result",
                source_code=code,
                definition_id=definition.external_id,
                specimen_type="EDTA",
                method="",
                unit=unit,
                coding_system="urn:test:source",
                approved_by=self.actor,
            )
            self.defs.append(definition)
        self.panel = baker.make(
            ActivityDefinition,
            facility=self.facility,
            observation_result_requirements=[d.pk for d in self.defs],
        )
        self.order = self.make_order(self.panel)
        self.tube = baker.make(
            Specimen,
            service_request=self.order,
            facility=self.facility,
            patient=self.patient,
            encounter=self.encounter,
            accession_identifier="LC-31",
            status="available",
            specimen_type={"code": "EDTA"},
            collection={"collected_date_time": timezone.now().isoformat()},
        )

    def make_order(self, panel):
        return baker.make(
            ServiceRequest,
            activity_definition=panel,
            facility=self.facility,
            encounter=self.encounter,
            patient=self.patient,
            intent="order",
            status="active",
            do_not_perform=False,
        )

    def make_receipt(
        self,
        msg,
        code="HGB",
        literal="9.400",
        run="RUN-1",
        status="F",
        kind="P",
        echo="",
        tube="LC-31",
        flag="L",
    ):
        unit = "g/dL" if code == "HGB" else "10*3/uL"
        wire = (
            f"\x0bMSH|^~\\&|CBC|LAB|CARE|LAB|20260415115230+0530||ORU^R01|{msg}|P|2.5.1|||AL|NE\r"
            f"SPM|1|{tube}||EDTA|||||||{kind}\rOBR|1|{echo}|{run}\r"
            f"OBX|1|NM|{code}||{literal}|{unit}|12-16|{flag}|||{status}|||20260415115230\r\x1c\r"
        ).encode("ascii")
        return Receipt.objects.create(
            device=self.device,
            profile=self.device.profile,
            edge_id=uuid4(),
            wire=wire,
            digest=hashlib.sha256(wire).hexdigest(),
            captured_at=timezone.now(),
        )


class ProjectionTests(ClinicalSite, TestCase):
    def test_collected_active_order_and_revision_observed_after_cursor_restart(self):
        reconcile_page(self.device, limit=1)
        assignment = Assignment.objects.get(device=self.device)
        self.assertCountEqual(["WBC", "HGB"], [a["code"] for a in assignment.assays])
        self.order.status = "revoked"
        self.order.save()
        reconcile_page(self.device, limit=1)
        reconcile_page(self.device, limit=1)
        assignment.refresh_from_db()
        self.assertEqual((assignment.status, assignment.revision), ("canceled", 2))
        self.assertEqual(assignment.assignmentrevision_set.count(), 2)
        self.order.status = "active"
        self.order.intent = "proposal"
        self.order.save()
        sync_device(self.device)
        assignment.refresh_from_db()
        self.assertEqual(assignment.status, "canceled")

    def test_manual_result_during_downtime_is_excluded_from_outbound_work(self):
        self.device.mode = "query"
        self.device.save()
        for mapping in Mapping.objects.filter(direction="result"):
            mapping.pk, mapping.direction = uuid4(), "order"
            mapping.save(force_insert=True)
        report = baker.make(
            DiagnosticReport,
            facility=self.facility,
            service_request=self.order,
            patient=self.patient,
            encounter=self.encounter,
            status="preliminary",
        )
        baker.make(
            Observation,
            diagnostic_report=report,
            observation_definition=self.defs[0],
            patient=self.patient,
            encounter=self.encounter,
            value={"value": "4.000"},
            subject_id=self.encounter.external_id,
        )
        sync_device(self.device)
        self.assertEqual([a["code"] for a in Assignment.objects.get().assays], ["HGB"])

    def test_exact_alias_duplicate_rejected_and_other_facility(self):
        TubeAlias.objects.create(
            facility=self.facility,
            code="S31",
            specimen=self.tube,
            approved_by=self.actor,
        )
        self.assertEqual(resolve_accession(self.device, "S31"), "LC-31")
        self.assertIsNone(resolve_accession(self.device, "LC-3"))
        self.tube.status = "unsatisfactory"
        self.tube.save()
        self.assertIsNone(resolve_accession(self.device, "S31"))
        self.tube.status = "available"
        self.tube.save()
        extra = baker.make(
            Specimen, facility=self.facility, accession_identifier="LC-31"
        )
        self.assertIsNone(resolve_accession(self.device, "LC-31"))
        extra.facility = baker.make(Facility, created_by=self.actor)
        extra.save()
        self.assertEqual(resolve_accession(self.device, "LC-31"), "LC-31")

    def test_aliquot_and_other_bench_require_explicit_route(self):
        other = baker.make(
            Specimen,
            facility=self.facility,
            service_request=self.order,
            patient=self.patient,
            encounter=self.encounter,
            accession_identifier="LC-31-B",
            status="available",
            specimen_type={"code": "EDTA"},
            received_time=timezone.now(),
        )
        sync_device(self.device)
        self.assertFalse(Assignment.objects.exists())
        BenchRoute.objects.create(
            specimen=other,
            service_request=self.order,
            definition=self.defs[0],
            device=self.device,
            approved_by=self.actor,
        )
        sync_device(self.device)
        work = Assignment.objects.get()
        self.assertEqual(work.specimen_id, other.external_id)
        self.assertEqual([x["code"] for x in work.assays], ["WBC"])
        peer = Device.objects.create(
            gateway=self.device.gateway,
            name="other bench",
            profile=self.device.profile,
            connection={},
            mode="results",
            status="simulated",
            clinical_user=self.actor,
        )
        mapping = Mapping.objects.get(device=self.device, source_code="WBC")
        mapping.pk, mapping.device = uuid4(), peer
        mapping.save(force_insert=True)
        Attempt.objects.create(
            assignment=work,
            delivery_id=work.delivery_id,
            revision=1,
            status="sent",
            mode="query",
            assays=work.assays,
            wire=b"synthetic",
        )
        BenchRoute.objects.filter(service_request=self.order).update(device=peer)
        self.device.paused = True
        self.device.save()
        sync_device(peer)
        self.assertFalse(Assignment.objects.filter(device=peer).exists())
        self.assertTrue(
            Issue.objects.filter(code="check_prior_bench_attempt", device=peer).exists()
        )

    def test_one_label_two_disjoint_requests_and_soft_deleted_specimen(self):
        self.panel.observation_result_requirements = [self.defs[0].pk]
        self.panel.save()
        other_panel = baker.make(
            ActivityDefinition,
            facility=self.facility,
            observation_result_requirements=[self.defs[1].pk],
        )
        other_order = self.make_order(other_panel)
        TubeLink.objects.create(
            specimen=self.tube, service_request=other_order, approved_by=self.actor
        )
        sync_device(self.device)
        self.assertCountEqual(
            [("WBC",), ("HGB",)],
            [tuple(a["code"] for a in w.assays) for w in Assignment.objects.all()],
        )
        self.tube.delete()
        reconcile_page(self.device)
        self.assertEqual(2, Assignment.objects.filter(status="canceled").count())


class PostingTests(ClinicalSite, TestCase):
    def setUp(self):
        super().setUp()
        self.report = baker.make(
            DiagnosticReport,
            facility=self.facility,
            service_request=self.order,
            patient=self.patient,
            encounter=self.encounter,
            status="preliminary",
        )

    def test_precision_partial_completion_retransmission_and_correction(self):
        first = self.make_receipt("M-1")
        self.assertEqual(process_receipt(first.pk), "processed")
        obs = Observation.objects.get()
        self.assertEqual(
            obs.value,
            {
                "value": "9.400",
                "unit": {"code": "g/dL", "system": "http://unitsofmeasure.org"},
            },
        )
        self.assertEqual(obs.observation_definition_id, self.defs[1].pk)
        self.assertEqual(obs.diagnostic_report_id, self.report.pk)
        self.assertEqual(process_receipt(self.make_receipt("M-1").pk), "duplicate")
        self.assertEqual(
            process_receipt(self.make_receipt("M-2", code="WBC", literal="4.00").pk),
            "processed",
        )
        self.assertEqual("completed", Assignment.objects.get().status)
        self.assertEqual(Observation.objects.count(), 2)
        self.report.status = "final"
        self.report.save()
        changed = self.make_receipt("M-3", literal="8.0", status="C")
        self.assertEqual(process_receipt(changed.pk), "review")
        case = SourceAnalyte.objects.get(receipt=changed)
        self.assertEqual(case.original_observation.pk, obs.pk)
        self.assertEqual(case.original_value["value"], "9.400")
        self.assertEqual(case.source["raw_value"], "8.0")
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "final")

    def test_conflict_control_unknown_echo_and_manual_entry(self):
        self.assertEqual(
            process_receipt(self.make_receipt("CONTROL", kind="Q", run="QC").pk),
            "withheld",
        )
        self.assertEqual(
            process_receipt(self.make_receipt("ECHO", echo="not-a-care-id^1").pk),
            "review",
        )
        first = self.make_receipt("M-1")
        self.assertEqual(process_receipt(first.pk), "processed")
        self.assertEqual(
            process_receipt(self.make_receipt("M-1", literal="11.2").pk), "review"
        )
        obs = Observation.objects.get()
        obs.value = {"value": "12.0"}
        obs.save()
        self.assertEqual(
            process_receipt(self.make_receipt("M-4", run="RUN-NEW", literal="12.0").pk),
            "review",
        )
        obs.refresh_from_db()
        self.assertEqual(obs.value, {"value": "12.0"})
        self.assertEqual(Observation.objects.count(), 1)

    def test_critical_source_and_signed_manual_entry(self):
        first = self.make_receipt("M-CRIT", flag="LL")
        self.assertEqual(process_receipt(first.pk), "processed")
        self.assertTrue(
            Issue.objects.filter(code="critical_source_flag", receipt=first).exists()
        )
        self.assertIn("Instrument flag LL.", Observation.objects.get().note)
        manual = baker.make(
            Observation,
            observation_definition=self.defs[0],
            diagnostic_report=self.report,
            value={"value": "7.500"},
            patient=self.patient,
            encounter=self.encounter,
            created_by=self.actor,
            subject_id=self.encounter.external_id,
        )
        changed = self.make_receipt("M-MANUAL", code="WBC", literal="11.000")
        self.assertEqual(process_receipt(changed.pk), "review")
        case = SourceAnalyte.objects.get(receipt=changed)
        self.assertEqual(case.original_observation_id, manual.pk)
        self.assertEqual(case.original_value, {"value": "7.500"})
        manual.refresh_from_db()
        self.assertEqual(manual.value, {"value": "7.500"})

    def test_authorized_rerun_requires_work_echo_and_keeps_first_report(self):
        self.assertEqual(process_receipt(self.make_receipt("BASE").pk), "processed")
        self.assertEqual(
            process_receipt(self.make_receipt("BASE2", code="WBC").pk), "processed"
        )
        parent = Assignment.objects.get()
        rerun = Assignment.objects.create(
            device=self.device,
            parent=parent,
            service_request_id=self.order.external_id,
            specimen_id=self.tube.external_id,
            accession=self.tube.accession_identifier,
            mode="results",
            assays=parent.assays,
        )
        separate = baker.make(
            DiagnosticReport,
            service_request=self.order,
            facility=self.facility,
            encounter=self.encounter,
            patient=self.patient,
            status="preliminary",
            meta={"labconnect_repeat_work": str(rerun.pk)},
        )
        self.assertEqual(
            process_receipt(self.make_receipt("AMBIG", run="NEXT", literal="12.00").pk),
            "review",
        )
        repeat = self.make_receipt(
            "ECHO", run="NEXT", literal="12.00", echo=f"{rerun.pk}^1"
        )
        self.assertEqual(process_receipt(repeat.pk), "processed")
        version = SourceAnalyte.objects.get(receipt=repeat)
        self.assertEqual(version.observation.diagnostic_report_id, separate.pk)
        self.assertEqual(version.original_value["value"], "9.400")
        self.assertEqual(version.observation.value["value"], "12.00")
        self.assertEqual(
            Observation.objects.filter(diagnostic_report=self.report).count(), 2
        )

    def test_reprocessing_requires_fresh_preview_and_authorized_review(self):
        from django.test import override_settings
        from rest_framework.test import APIClient

        mapping = Mapping.objects.get(device=self.device, source_code="HGB")
        mapping.delete()
        receipt = self.make_receipt("M-FIX")
        self.assertEqual(process_receipt(receipt.pk), "review")
        case = SourceAnalyte.objects.get(receipt=receipt)
        mapping.pk = uuid4()
        mapping.version = 2
        mapping.save(force_insert=True)
        client = APIClient()
        path = f"/api/labconnect/v1/facilities/{self.facility.external_id}/clinical/cases/{case.pk}/"
        with override_settings(LABCONNECT_TENANT=self.device.gateway.tenant):
            client.force_authenticate(self.actor)
            preview = client.get(path)
            self.assertEqual(preview.status_code, 200)
            self.assertTrue(preview.data["can_reprocess"])
            payload = {
                "action": "reprocess",
                "note": "Approved mapping verified",
                "preview": preview.data["preview"],
            }
            invalid = client.post(path, {**payload, "preview": "0" * 64}, format="json")
            self.assertEqual(invalid.status_code, 409)
            unauthorized = baker.make(User, is_active=True, is_superuser=False)
            client.force_authenticate(unauthorized)
            self.assertEqual(client.post(path, payload, format="json").status_code, 403)
            client.force_authenticate(self.actor)
            self.assertEqual(client.post(path, payload, format="json").status_code, 200)
            case.refresh_from_db()
            self.assertEqual(case.mapping_id, mapping.pk)
            self.assertEqual(case.reviewed_by, self.actor)
            self.assertEqual(case.disposition, "posted")
            self.assertEqual(client.post(path, payload, format="json").status_code, 409)
            response = client.get(
                path.split("cases/")[0] + "provenance/",
                {"report": self.report.external_id},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data[0]["source"]["raw_value"], "9.400")


class ConcurrentProjectionTests(ClinicalSite, TransactionTestCase):
    def test_committed_cancel_and_reactivate_fence_old_wire_even_after_restart(self):
        from labconnect.clinical_models import AuthorityEvent

        sync_device(self.device)
        work = Assignment.objects.get()
        initial_delivery = work.delivery_id
        baseline = work.evidence["authority_event"]
        work.status = "sent"
        work.save(update_fields=["status"])
        # Direct SQL-style bulk updates also participate, without a signal/worker running.
        ServiceRequest.objects.filter(pk=self.order.pk).update(status="revoked")
        ServiceRequest.objects.filter(pk=self.order.pk).update(status="active")
        events = AuthorityEvent.objects.filter(
            resource="emr_servicerequest",
            resource_id=self.order.external_id,
            pk__gt=baseline,
        ).order_by("pk")
        self.assertEqual([e.snapshot["status"] for e in events], ["revoked", "active"])
        with self.assertRaises(RuntimeError), transaction.atomic():
            ServiceRequest.objects.filter(pk=self.order.pk).update(do_not_perform=True)
            raise RuntimeError("rollback")
        self.assertEqual(events.count(), 2)
        reconcile_page(self.device)
        work.refresh_from_db()
        self.assertEqual(work.status, "reconciliation")
        self.assertEqual(work.revision, 3)
        self.assertNotEqual(work.delivery_id, initial_delivery)
        self.assertEqual(
            list(
                work.assignmentrevision_set.order_by("revision").values_list(
                    "eligible", flat=True
                )
            ),
            [True, False, True],
        )
        self.assertEqual(work.evidence["authority_event"], events.last().pk)
        sync_device(self.device)
        work.refresh_from_db()
        self.assertEqual(work.revision, 3)

    def test_concurrent_refresh_and_rollback(self):
        def refresh():
            close_old_connections()
            try:
                sync_device(Device.objects.get(pk=self.device.pk))
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: refresh(), range(2)))
        self.assertEqual(Assignment.objects.count(), 1)
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.order.status = "revoked"
            self.order.save()
            sync_device(self.device)
            raise RuntimeError("simulate transaction rollback")
        self.assertEqual(Assignment.objects.get().status, "available")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "active")
