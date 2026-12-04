"""Live CARE, PostgreSQL, Celery, Go edge and independent instrument acceptance."""

import argparse
import contextlib
import math
import os
import platform
import pty
import socket
import statistics
import tempfile
import time
import tty
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from deploy.demo.terminology import ASSAYS, PANELS
from simulators.reference import (
    CBC,
    CHEM,
    ExchangeError,
    cbc_query,
    cbc_result,
    chem_result,
    receive_push,
)
from tests.acceptance.client import ROOT, STATE, private_json
from tests.acceptance.seed import order, seed_site
from tests.acceptance.transport import Agent, Relay, free_port

HOST = "127.0.0.1"
OUTPUT = ROOT / "evidence/acceptance.json"
ROWS = {
    "seed": "Authoritative service requests and collected specimens via CARE HTTP",
    "enroll": "Single-use enrollment and configuration over TLS",
    "commission": "Independent MLLP and serial test runs, facility approvals and activation",
    "query": "Barcode lookup, exact panel, correlated duplicate scans and measured latency",
    "no_work": "Unknown, partial and wrong specimen type yield no work",
    "cbc": "Partial CBC and late analytes become a single preliminary CARE report",
    "push": "Explicit dispatch, instrument ACK and matched preliminary report",
    "unknown": "Lost native push ACK holds work and preserves its delivery identity",
    "serial": "Results-only chemistry via real PTY, durable frame ACK and clinical posting",
    "cancel": "CARE cancellation before dispatch suppresses work",
    "replay": "Analyzer retransmission and reused identity are distinguished",
    "correction": "Proposed correction after clinical signature leaves values intact",
    "facility": "Real foreign facility accession and cross-facility operator requests disclose no work",
    "claim_race": "CARE cancellation after edge lease and before confirm yields zero wire bytes",
    "inflight_race": "CARE amendment after wire delivery before native ACK opens reconciliation",
    "rerun": "An operator reconciles an uncertain outcome and authorizes a new run identity",
    "recovery": "Offline query unavailability, durable control custody, crash and queue recovery",
}


class Evidence:
    def __init__(self):
        self.data: dict[str, Any] = {
            "started_at": datetime.now(UTC).isoformat(),
            "platform": platform.platform(),
            "trace": [],
            "rows": {
                k: {
                    "description": v,
                    "status": "blocked",
                    "reason": "prerequisite not reached",
                }
                for k, v in ROWS.items()
            },
        }
        self.save()

    def record(self, operation, **facts):
        self.data["trace"].append(
            {"at": datetime.now(UTC).isoformat(), "operation": operation, **facts}
        )
        self.save()

    def save(self):
        private_json(OUTPUT, self.data)

    @contextlib.contextmanager
    def row(self, name):
        start = time.monotonic()
        row = self.data["rows"][name]
        try:
            yield row
        except Exception as exc:
            row.update(status="failed", reason=f"{type(exc).__name__}: {exc}")
            raise
        else:
            row.update(status="pass")
            row.pop("reason", None)
        finally:
            row["elapsed_s"] = round(time.monotonic() - start, 3)
            self.save()
            print(f"{name}: {row['status']}", flush=True)


def wait(check, description, timeout=35):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.15)
    raise TimeoutError(description)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def listener_ready(port, agent):
    if agent.process.poll() is not None:
        raise RuntimeError(f"edge exited with status {agent.process.returncode}")
    try:
        with socket.create_connection((HOST, port), 0.3):
            return True
    except OSError:
        return False


def run(evidence, resources, path, interactive=False):
    with evidence.row("seed"):
        api, site = seed_site()

        def dashboard():
            return api.get(api.lab + "dashboard/")

        if dashboard()["devices"]:
            api, site = seed_site(fresh=True)
        orders = site["orders"]
        for item in orders.values():
            sr = api.get(api.core + f"service_request/{item['service_request']}/")
            check(
                sr["status"] == "active" and sr["intent"] == "order",
                "SR is not an active order",
            )
            check(
                any(
                    s["id"] == item["specimen"]
                    and s["accession_identifier"] == item["accession"]
                    for s in sr["specimens"]
                ),
                "CARE accession association differs",
            )

    evidence.record(
        "CARE.create_orders",
        service_requests=len(orders),
        collected_specimens=len(orders),
    )

    def rows(key, **fields):
        return [
            row
            for row in dashboard()[key]
            if all(row.get(k) == v for k, v in fields.items())
        ]

    def status(item, target):
        return wait(
            lambda: rows("assignments", accession=item["accession"], status=target),
            f"assignment did not become {target}",
        )[0]

    def verify_transmission(work, outcome, ack_class):
        # The signed-in dashboard summarizes clinical state. Verify the raw-free
        # audit fields and exact authorized-byte length in the durable ledger.
        from labconnect.models import Attempt, Audit

        attempt = Attempt.objects.get(
            assignment_id=work["id"], revision=work["revision"], mode="push"
        )
        record = Audit.objects.get(
            device_id=devices["cbc"], subject=attempt.id, action="transport_" + outcome
        )
        expected = len(attempt.wire)
        check(
            expected > 0
            and record.details
            == {
                "byte_count": expected,
                "expected_bytes": expected,
                "ack_class": ack_class,
            },
            "durable native transmission evidence differs",
        )
        return record.details

    def lab_post(path, data):
        return api.post(api.lab + path, data)

    def reports(item):
        path = f"/api/v1/patient/{site['patient']}/diagnostic_report/"
        found = api.get(path + f"?service_request={item['service_request']}")["results"]
        return [api.get(path + f"{r['id']}/") for r in found]

    def assert_values(item, expected, report_status="preliminary"):
        def read_values():
            found = reports(item)
            if not found or len(found[0]["observations"]) < len(expected):
                return False
            check(
                len(found) == 1 and found[0]["status"] == report_status,
                "unexpected report count or release state",
            )
            obs = found[0]["observations"]
            values = {
                o["observation_definition"]["id"]: (
                    Decimal(str(o["value"]["value"])),
                    o["value"]["unit"]["code"],
                )
                for o in obs
            }
            check(
                values
                == {
                    site["definitions"][k]["id"]: (Decimal(v), ASSAYS[k][2])
                    for k, v in expected.items()
                },
                "order, definition, value or unit differs in CARE",
            )
            check(len(obs) == len(values), "duplicated observations")
            return found[0]

        return wait(read_values, "expected preliminary observations not found in CARE")

    with evidence.row("enroll"):
        master, slave = pty.openpty()
        for fd in (master, slave):
            resources.callback(os.close, fd)
        tty.setraw(slave)
        inbound = free_port()
        listener = resources.enter_context(socket.create_server((HOST, 0)))
        push_port = listener.getsockname()[1]
        relay = Relay(path)
        resources.callback(relay.close)
        gate = lab_post("enroll/", {"name": "Reference laboratory gateway"})
        devices = {}
        for name, profile, mode, capabilities, connection in [
            (
                "cbc",
                "cbc-hl7-v1",
                "query",
                ["query", "push", "results"],
                {
                    "transport": "mllp",
                    "listen": f"{HOST}:{inbound}",
                    "peer_ip": HOST,
                    "push_address": f"{HOST}:{push_port}",
                },
            ),
            (
                "chem",
                "chem-astm-v1",
                "results",
                ["results"],
                {"transport": "astm-serial", "port": os.ttyname(slave), "baud": 9600},
            ),
        ]:
            d = lab_post(
                "devices/",
                {
                    "gateway_id": gate["gateway_id"],
                    "name": f"Reference {name.upper()}",
                    "profile": profile,
                    "mode": mode,
                    "capabilities": capabilities,
                    "connection": connection,
                },
            )
            devices[name] = d["id"]
        edge = Agent(path, relay, gate["credential"])
        resources.callback(edge.close)
        edge.start()
        wait(
            lambda: listener_ready(inbound, edge),
            "edge did not open configured MLLP listener",
        )
        reused = api.session.post(
            api.url + "/api/labconnect/v1/edge/enroll/",
            json={"credential": gate["credential"]},
            timeout=10,
        )
        check(reused.status_code in (401, 403), "consumed enrollment allowed reuse")

    def query(item, tag):
        return cbc_query(HOST, inbound, item["accession"], tag)

    def result(item, message, run_id, **kwargs):
        check(
            cbc_result(HOST, inbound, item["accession"], message, run_id, **kwargs)[
                "ack"
            ]
            == "CA",
            "edge declined custody",
        )

    def exact(panel, work):
        check(
            sorted(entry["order_code"] for entry in work) == sorted(PANELS[panel][1]),
            "native assay list differs from CARE panel",
        )
        check(
            all(entry["specimen_type"] == PANELS[panel][0] for entry in work),
            "native tube type differs",
        )
        check(
            len({(entry["work_id"], entry["version"]) for entry in work}) == 1,
            "unexpected work identity count",
        )

    with evidence.row("commission"):
        barcode = "LC-COMMISSION"
        result({"accession": barcode}, "SETUP-CBC", "SETUP-CBC")
        check(
            chem_result(master, barcode, "SETUP-CHEM", "SETUP-CHEM")["frames_acked"]
            >= 1,
            "serial setup not acknowledged",
        )
        for name, profile in (("cbc", "cbc-hl7-v1"), ("chem", "chem-astm-v1")):
            device_id = devices[name]
            receipt = wait(
                lambda: rows("receipts", device_id=device_id, status="commissioning"),
                "commissioning receipt did not reach CARE",
            )[0]
            lab_post(
                f"devices/{device_id}/commission/",
                {
                    "barcode": barcode,
                    "receipt_id": receipt["id"],
                    "connection_ok": True,
                },
            )
            specimen_type, codes = PANELS[name]
            for code in codes:
                for direction in ["result"] if name == "chem" else ["order", "result"]:
                    lab_post(
                        "mappings/",
                        {
                            "device_id": device_id,
                            "direction": direction,
                            "source_code": code,
                            "definition_id": site["definitions"][code]["id"],
                            "unit": ASSAYS[code][2],
                            "specimen_type": specimen_type,
                            "method": "",
                            "coding_system": "urn:ohc:lab-connect:" + profile,
                        },
                    )
            lab_post(f"devices/{device_id}/activate/", {"level": "simulated"})
        lab_post("refresh/", {})

        def applied():
            # Activation is fetched on the outward poll. Confirm the new local
            # binding with an unassigned test label before measuring real scans.
            try:
                return (
                    cbc_query(HOST, inbound, "LC-READINESS", "READY")["status"] == "NF"
                )
            except (ConnectionError, ExchangeError):
                return False

        wait(applied, "activated MLLP configuration did not reach the edge")

    scan, send, chem = orders["scan"], orders["send"], orders["chem"]
    with evidence.row("query") as measure:
        durations = []
        expected = None
        for i in range(16):
            start = time.monotonic()
            response = query(scan, f"BENCH-{i}")
            durations.append((time.monotonic() - start) * 1000)
            check(response["status"] == "OK", "eligible specimen received no work")
            exact("cbc", response["work"])
            identity = sorted(
                (r["work_id"], r["version"], r["order_code"]) for r in response["work"]
            )
            if expected is not None:
                check(identity == expected, "query retry changed work/version")
            expected = identity
            status(scan, "sent")
        measure["measurements_ms"] = {
            "n": len(durations),
            "p50": round(statistics.median(durations), 2),
            "p95": round(sorted(durations)[math.ceil(0.95 * len(durations)) - 1], 2),
            "max": round(max(durations), 2),
            "deadline": 5000,
            "workload": "sequential TCP scans, same eligible tube, 3 ordered assays, WAN loopback TLS",
        }
        check(max(durations) < 5000, "profile query deadline exceeded")
    evidence.record(
        "CBC.QBP.scan",
        response=response["status"],
        codes=sorted(r["order_code"] for r in response["work"]),
        profile="cbc-hl7-v1",
        version=response["work"][0]["version"],
    )
    with evidence.row("no_work"):
        for i, tube in enumerate(
            ["UNKNOWN", scan["accession"][:-1], chem["accession"]]
        ):
            answer = cbc_query(HOST, inbound, tube, f"NOWORK-{i}")
            check(
                answer["status"] == "NF" and not answer["work"],
                "ineligible accession disclosed work",
            )
    with evidence.row("cbc"):
        result(scan, "CBC-A", "CBC-RUN", values={"WBC": CBC["WBC"]})
        assert_values(scan, {"WBC": CBC["WBC"]})
        result(
            scan,
            "CBC-B",
            "CBC-RUN",
            values={k: v for k, v in CBC.items() if k != "WBC"},
        )
        assert_values(scan, CBC)
        status(scan, "completed")
        check(query(scan, "AFTER")["status"] == "NF", "completed tube returned work")
        evidence.record(
            "CARE.CBC.review",
            observations=len(assert_values(scan, CBC)["observations"]),
            report_status="preliminary",
            source_messages=2,
        )
    with evidence.row("push") as push_evidence:
        work = status(send, "available")
        lab_post(f"assignments/{work['id']}/send/", {})
        native = receive_push(listener)
        exact("cbc", native["work"])
        check(
            native["accession"] == send["accession"]
            and native["message_id"] == f"{work['id']}.{work['revision']}",
            "push identity changed",
        )
        status(send, "acknowledged")
        push_evidence["native_transmission"] = verify_transmission(
            work, "acknowledged", "complete"
        )
        evidence.record(
            "CBC.OML.push",
            codes=sorted(r["order_code"] for r in native["work"]),
            response="AA",
            assignment_status="acknowledged",
        )
        result(send, "CBC-PUSH", "PUSH-RUN")
        assert_values(send, CBC)
    with evidence.row("unknown") as lost_evidence:
        lost = order(api, site, "cbc", "loss")
        lab_post("refresh/", {})
        work = status(lost, "available")
        lab_post(f"assignments/{work['id']}/send/", {})
        wire = receive_push(listener, ack=None)
        check(
            wire["message_id"] == f"{work['id']}.{work['revision']}",
            "untracked push delivery",
        )
        status(lost, "unknown")
        lost_evidence["native_transmission"] = verify_transmission(
            work, "unknown", "no_ack"
        )
        listener.settimeout(1.5)
        try:
            conn, _ = listener.accept()
        except TimeoutError:
            pass
        else:
            conn.close()
            raise AssertionError("unknown delivery was automatically retransmitted")
    with evidence.row("rerun"):
        issue = wait(
            lambda: rows("exceptions", assignment_id=work["id"], open=True),
            "uncertain delivery issue missing",
        )[0]
        lab_post(
            f"exceptions/{issue['id']}/resolve/",
            {
                "reason": "Synthetic simulator confirmed no assay ran",
                "disposition": "not_run",
            },
        )
        child = lab_post(
            f"assignments/{work['id']}/rerun/",
            {"reason": "Synthetic lab lead approved rerun after bench check"},
        )
        check(child["id"] != work["id"], "rerun reused old work identity")
        # An explicit send may already have been queued by the authorized rerun.
        native = receive_push(listener)
        check(
            native["work"][0]["work_id"] == child["id"],
            "rerun wire references old assignment",
        )
        status(lost, "acknowledged")
        result(
            lost,
            "REPEAT-M",
            "REPEAT-R",
            work_id=child["id"],
            work_version=native["work"][0]["version"],
        )
        assert_values(lost, CBC)

    with evidence.row("serial"):
        check(
            chem_result(master, chem["accession"], "CHEM-A", "CHEM-RUN")["frames_acked"]
            >= 2,
            "expected multi-frame serial custody",
        )
        report = assert_values(chem, CHEM)
        evidence.record(
            "CHEM.serial.results",
            observations=len(report["observations"]),
            report_status=report["status"],
            profile="chem-astm-v1",
        )
    with evidence.row("cancel"):
        withdrawn = order(api, site, "cbc", "cancel")
        lab_post("refresh/", {})
        status(withdrawn, "available")
        api.post(
            api.core + f"service_request/{withdrawn['service_request']}/cancel/",
            {"status": "revoked"},
        )
        check(
            query(withdrawn, "CANCEL")["status"] == "NF",
            "revoked work was returned to analyzer",
        )
        status(withdrawn, "canceled")
    with evidence.row("claim_race"):
        item = order(api, site, "cbc", "claim")
        lab_post("refresh/", {})
        original = status(item, "available")
        relay.server.allow_confirm.clear()
        try:
            lab_post(f"assignments/{original['id']}/send/", {})
            check(
                relay.server.before_confirm.wait(7),
                "edge never reached pre-send authorization",
            )
            status(item, "claimed")
            api.post(
                api.core + f"service_request/{item['service_request']}/cancel/",
                {"status": "revoked"},
            )
        finally:
            relay.server.allow_confirm.set()
        listener.settimeout(6)
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(6)
            check(conn.recv(1) == b"", "revoked claim wrote native order bytes")
        final = status(item, "canceled")
        check(
            final["revision"] > original["revision"],
            "cancellation did not persist new revision",
        )

    with evidence.row("inflight_race") as race_evidence:
        item = order(api, site, "cbc", "flight")
        lab_post("refresh/", {})
        original = status(item, "available")
        lab_post(f"assignments/{original['id']}/send/", {})

        def amend_in_flight():
            # The simulator received and validated the complete wire order. No ACK yet.
            api.request(
                "PUT",
                api.core + f"service_request/{item['service_request']}/",
                {"status": "on_hold"},
            )
            answer = query(item, "RACE-HOLD")
            check(
                answer["status"] == "NF" and answer["work"] == [],
                f"expected confirmed withdrawal NF with zero assays; saw {answer['status']} and {len(answer['work'])} assays",
            )
            race_evidence["worklist_while_in_flight"] = {
                "status": answer["status"],
                "assays": len(answer["work"]),
            }

        native = receive_push(listener, before_ack=amend_in_flight)
        from labconnect.models import Attempt

        wait(
            lambda: Attempt.objects.filter(
                assignment_id=original["id"],
                revision=original["revision"],
                mode="push",
                status="acknowledged",
            ).exists(),
            "native ACK did not reach the original in-flight revision",
        )
        race_evidence["old_revision_native_transmission"] = verify_transmission(
            original, "acknowledged", "complete"
        )
        changed = status(item, "reconciliation")
        check(
            native["message_id"] == f"{original['id']}.{original['revision']}"
            and changed["revision"] > original["revision"],
            "original delivery identity or new revision lost",
        )
        check(
            rows("exceptions", assignment_id=original["id"], open=True),
            "in-flight amendment lacks a reconciliation case",
        )

    with evidence.row("facility"):
        other, second = seed_site(fresh=True, directory=path / "other-site")
        answer = query(second["orders"]["scan"], "FOREIGN")
        check(
            answer["status"] == "NF" and not answer["work"],
            "foreign label disclosed instrument work",
        )
        unauthorized = other.session.get(other.url + api.lab + "dashboard/", timeout=10)
        check(
            unauthorized.status_code == 403,
            "foreign facility operator can inspect a bench",
        )
    with evidence.row("replay"):
        result(scan, "CBC-A", "CBC-RUN", values={"WBC": CBC["WBC"]})
        wait(
            lambda: rows("receipts", device_id=devices["cbc"], status="duplicate"),
            "retransmission was not recognized",
        )
        seen = {
            r["id"] for r in rows("receipts", device_id=devices["cbc"], status="review")
        }
        result(scan, "CBC-A", "CBC-RUN", values={"WBC": "7.70"})
        wait(
            lambda: any(
                r["id"] not in seen
                for r in rows("receipts", device_id=devices["cbc"], status="review")
            ),
            "changed bytes reusing original source identity were not held",
        )
        assert_values(scan, CBC)

    with evidence.row("correction"):
        report = assert_values(scan, CBC)
        path_report = (
            f"/api/v1/patient/{site['patient']}/diagnostic_report/{report['id']}/"
        )
        api.request(
            "PUT",
            path_report,
            {
                "status": "final",
                "category": {
                    "system": "http://terminology.hl7.org/CodeSystem/v2-0074",
                    "code": "LAB",
                },
            },
        )
        count = len(rows("receipts", device_id=devices["cbc"], status="review"))
        result(scan, "CBC-CORRECT", "CBC-RUN", values={"WBC": "6.50"}, status="C")
        wait(
            lambda: len(rows("receipts", device_id=devices["cbc"], status="review"))
            > count,
            "signed-report correction not held",
        )
        cases = api.get(api.lab + "clinical/cases/")
        case = next(
            (
                c
                for c in cases
                if c["code"] == "WBC" and "correction" in c["reason"].lower()
            ),
            None,
        )
        if case is None:
            raise AssertionError("linked correction case missing")
        case_path = api.lab + f"clinical/cases/{case['id']}/"
        preview = api.get(case_path)
        check(
            preview["source"]["value"] == "6.50"
            and Decimal(str(preview["original_value"]["value"])) == Decimal(CBC["WBC"])
            and preview["original_observation_id"]
            and not preview["can_reprocess"],
            "signed correction case omits proposed or original evidence",
        )
        decision = api.post(
            case_path,
            {
                "action": "document_amendment",
                "preview": preview["preview"],
                "note": "Simulated lab lead documented the linked amendment; original report retained.",
            },
        )
        check(
            decision["status"] == "amendment_documented",
            "amendment decision was not recorded",
        )
        assert_values(scan, CBC, report_status="final")

    with evidence.row("recovery") as measure:
        count = 8
        initial = len(rows("receipts", device_id=devices["cbc"], status="withheld"))
        relay.online.clear()
        check(
            query(send, "OFFLINE")["status"] == "AE",
            "outage represented as clinically valid empty work",
        )
        for i in range(count):
            result(
                send,
                f"QC-{i}",
                f"QC-RUN-{i}",
                values={"WBC": "5.00"},
                sample_kind="control",
            )
        wait(
            lambda: b"gateway_offline" in (path / "agent.log").read_bytes(),
            "edge did not report loss of the gateway connection",
        )
        edge.stop(crash=True)
        edge.start()
        wait(
            lambda: listener_ready(inbound, edge),
            "edge did not recover listeners offline",
        )
        check(
            query(send, "RESTART")["status"] == "AE",
            "edge presented cached work after restart",
        )
        start = time.monotonic()
        relay.online.set()
        wait(
            lambda: len(rows("receipts", device_id=devices["cbc"], status="withheld"))
            == initial + count,
            "durably accepted control messages were not recovered",
            timeout=75,
        )
        elapsed = time.monotonic() - start
        measure["queue_recovery"] = {
            "messages": count,
            "elapsed_s": round(elapsed, 3),
            "messages_per_s": round(count / elapsed, 2),
            "workload": "one analyzer, 8 control results held over WAN outage and abrupt process stop",
        }
        assert_values(send, CBC)

        # Keep the original PTY master open throughout the crash. The restarted
        # gateway must reclaim that same configured port and post a new run.
        recovered_tube = order(api, site, "chem", "restart")
        serial_exchange = chem_result(
            master, recovered_tube["accession"], "CHEM-RESTART-M", "CHEM-RESTART-R"
        )
        check(
            serial_exchange["frames_acked"] >= 2,
            "restarted edge did not acknowledge the serial frames",
        )
        recovered_report = assert_values(recovered_tube, CHEM)
        measure["post_restart_serial"] = {
            "transport": "same PTY",
            "frames_acknowledged": serial_exchange["frames_acked"],
            "report_status": recovered_report["status"],
            "matched_observations": len(recovered_report["observations"]),
        }
        evidence.record("CHEM.serial.restart", **measure["post_restart_serial"])
        logs = (path / "agent.log").read_bytes()
        check(
            b"configuration_current" in logs and b"gateway_offline" in logs,
            "edge operational transitions missing in logs",
        )
        markers = [
            b"MSH|",
            b"OBX|",
            b"H|\\^&",
            gate["credential"].encode(),
            site["patient"].encode(),
        ]
        markers.extend(o["accession"].encode() for o in orders.values())
        check(
            all(m not in logs for m in markers), "sensitive content in edge agent logs"
        )
        measure["edge_log_check"] = (
            "Operational transitions observed; no protocol, accession, patient or enrollment markers"
        )
        evidence.record(
            "CBC.WAN.recovery",
            durable_receipts=count,
            control_status="withheld",
            elapsed_s=round(elapsed, 3),
        )
    evidence.data["finished_at"] = datetime.now(UTC).isoformat()
    evidence.save()
    if interactive:
        print(
            "Synthetic bench ready. Commands: scan, push, chemistry, quit", flush=True
        )
        run_number = 0
        while True:
            try:
                choice = input("lab> ").strip().lower()
            except EOFError:
                break
            if choice in {"quit", "exit"}:
                break
            if choice not in {"scan", "push", "chemistry"}:
                print("Enter scan, push, chemistry, or quit.")
                continue
            run_number += 1
            panel = "chem" if choice == "chemistry" else "cbc"
            tube = order(api, site, panel, f"live{run_number}")
            lab_post("refresh/", {})
            if choice == "scan":
                work = query(tube, f"LIVE-Q{run_number}")["work"]
                status(tube, "sent")
                print("Worklist:", [r["order_code"] for r in work])
            elif choice == "push":
                assigned = status(tube, "available")
                lab_post(f"assignments/{assigned['id']}/send/", {})
                wire = receive_push(listener)
                print("Instrument accepted:", [r["order_code"] for r in wire["work"]])
                status(tube, "acknowledged")
            if panel == "chem":
                chem_result(
                    master,
                    tube["accession"],
                    f"LIVE-M{run_number}",
                    f"LIVE-R{run_number}",
                )
            else:
                result(tube, f"LIVE-M{run_number}", f"LIVE-R{run_number}")
            report = assert_values(tube, CHEM if panel == "chem" else CBC)
            print(
                "Synthetic tube",
                tube["accession"],
                "— CARE report",
                report["id"],
                report["status"],
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Keep the synthetic bench running after acceptance",
    )
    args = parser.parse_args()
    evidence = Evidence()
    with (
        tempfile.TemporaryDirectory(dir=STATE, prefix="acceptance-") as temp,
        contextlib.ExitStack() as resources,
    ):
        run(evidence, resources, Path(temp), interactive=args.interactive)


if __name__ == "__main__":
    main()
