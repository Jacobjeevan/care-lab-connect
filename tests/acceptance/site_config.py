"""Commission a second synthetic facility with the released CBC profile and JSON manifest."""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from simulators.reference import ExchangeError, cbc_query, cbc_result
from tests.acceptance import seed
from tests.acceptance.client import ROOT, STATE, private_json
from tests.acceptance.run import check, listener_ready, wait
from tests.acceptance.transport import Agent, Relay, free_port


def run(temp, stages):
    # Use independent seed files and identities; keep the main UI scenario available.
    with (
        patch.object(seed, "OPERATOR", temp / "operator.json"),
        patch.object(seed, "SEED", temp / "seed.json"),
    ):
        api, site = seed.seed_site(fresh=True)
    stages.append("fresh_facility_catalogue_and_order")
    token = temp / "operator.token"
    token.write_text(api.session.headers["Authorization"].split(" ", 1)[1])
    token.chmod(0o600)
    qualify(
        temp,
        stages,
        api,
        site,
        ["--care", os.environ["CARE_URL"], "--token-file", str(token)],
    )


def qualify(
    temp,
    stages,
    api,
    site,
    login_args,
    *,
    backend_url=None,
    verify_result=None,
    verify_contract=None,
):
    """Exercise the same released manifest, CLI stages, edge and wire on either installation."""
    gate = api.post(api.lab + "enroll/", {"name": "Second site reference gateway"})
    standalone = backend_url is not None
    manifest = "demo-west-activities.json" if standalone else "demo-west.json"
    conf = json.loads((ROOT / "profiles/sites" / manifest).read_text())
    port = free_port()
    conf.update(facility_id=site["facility_id"], gateway_id=gate["gateway_id"])
    conf["connection"]["listen"] = f"127.0.0.1:{port}"
    if standalone:
        catalog_response = api.get(api.lab + "activities/")
        if verify_contract:
            verify_contract("activities/", "get", catalog_response)
        catalog = catalog_response["results"]
        matches = [a for a in catalog if a["slug"] == site["panels"]["cbc"]]
        check(len(matches) == 1, "Expected one exact second-site CBC activity")
        conf["activities"] = [{"id": matches[0]["id"], "slug": matches[0]["slug"]}]
    else:
        for direction in ("order_mappings", "result_mappings"):
            for mapping in conf[direction]:
                mapping["definition_id"] = site["definitions"][mapping["source_code"]][
                    "id"
                ]
    path = temp / "site.json"
    private_json(path, conf)

    def cli(action, *args, fail=False):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "labconnect.site_config",
                action,
                str(path),
                *login_args,
                *args,
            ],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if fail:
            check(result.returncode != 0, "Invalid commissioning action succeeded")
            return result.stderr
        if result.returncode != 0:
            raise RuntimeError(f"{action} failed ({result.stderr.strip()})")
        return json.loads(result.stdout)

    device = cli("bind")
    check(cli("bind")["id"] == device["id"], "Binding retry duplicated a device")
    cli("activate-simulation" if standalone else "approve-order", fail=True)
    stages.append("binding_replay_and_precommission_hold")
    with contextlib.ExitStack() as stack:
        relay = Relay(temp, backend_url=backend_url)
        stack.callback(relay.close)
        edge = Agent(temp, relay, gate["credential"])
        stack.callback(edge.close)
        edge.start()
        wait(lambda: listener_ready(port, edge), "Second site CBC listener unavailable")
        barcode = "CONFIG-CBC"
        check(
            cbc_result("127.0.0.1", port, barcode)["ack"] == "CA",
            "Second site test was not durably captured",
        )

        def receipt():
            return next(
                (
                    r["id"]
                    for r in api.get(api.lab + "dashboard/")["receipts"]
                    if r.get("accession") == barcode and r["device_id"] == device["id"]
                ),
                None,
            )

        captured = wait(receipt, "Second site's commissioning receipt never arrived")
        cli(
            "commission",
            "--receipt-id",
            captured,
            "--barcode",
            barcode,
            "--connection-checked",
        )
        stages.append("real_mllp_receipt_commissioned")
        if standalone:
            check(
                "HTTP 400" in cli("activate-simulation", fail=True),
                "Draft device activated without activity approval",
            )
            reviewed = cli("preview-activities")
            if verify_contract:
                verify_contract("devices/{pk}/activities/preview/", "post", reviewed)
            check(
                not reviewed["blockers"] and reviewed["expected_revision"] == 0,
                "New site's profile did not match initial catalog",
            )
            panel = reviewed["activities"][0]
            check(
                panel["id"] == conf["activities"][0]["id"],
                "Preview selected a different activity",
            )
            check(
                any(row["type"] == "EDTA" for row in panel["specimens"]),
                "Preview omitted the CARE specimen definition",
            )
            expected = {
                site["definitions"][code]["id"]: code for code in ("HGB", "WBC", "PLT")
            }
            check(
                {row["id"]: row["source_code"] for row in panel["observations"]}
                == expected,
                "Preview resolved an unintended definition or analyzer assay",
            )
            preview_file = temp / "reviewed.json"
            private_json(preview_file, reviewed)
            confirmation = ("approve-activities", "--preview-file", str(preview_file))
            ack = cli(*confirmation)
            if verify_contract:
                verify_contract("devices/{pk}/activities/", "post", ack)
            check(
                ack == cli(*confirmation) and ack["activity_revision"] == 1,
                "Replaying the approval altered the persisted revision",
            )
            private_json(preview_file, {**reviewed, "expected_revision": 8})
            check(
                "HTTP 409" in cli(*confirmation, fail=True),
                "Stale activity confirmation was accepted",
            )
            stages.extend(
                [
                    "exact_stock_activity_specimen_and_observations_previewed",
                    "single_approval_replay_and_stale_revision_conflict",
                ]
            )
        else:
            cli("approve-result")
            check(
                "HTTP 400" in cli("activate-simulation", fail=True),
                "Activation was not gated on separate order approvals",
            )
            ack = cli("approve-order")
            check(ack == cli("approve-order"), "Retry produced a new mapping revision")
            check(
                all(m["version"] == 1 for m in ack["approvals"]),
                "Expected initial mapping revisions",
            )
            conf["order_mappings"][0]["expected_version"] = 8
            private_json(path, conf)
            check(
                "HTTP 409" in cli("approve-order", fail=True),
                "Unexpected approval version accepted",
            )
            stages.append("separate_approvals_version_replay_and_stale_conflict")
            conf["order_mappings"][0]["expected_version"] = 0
            private_json(path, conf)
        cli("activate-simulation")

        def query_when_active():
            # A freshly activated server may respond before the edge has polled its
            # new configuration. Probe an unknown accession to avoid claiming work.
            try:
                return (
                    cbc_query("127.0.0.1", port, "LC-SETUP-READINESS")["status"] == "NF"
                )
            except (ConnectionError, ExchangeError):
                return False

        wait(query_when_active, "The activated edge listener did not become ready")
        reply = cbc_query("127.0.0.1", port, site["orders"]["scan"]["accession"])
        check(
            reply["status"] == "OK"
            and sorted(w["order_code"] for w in reply["work"]) == ["HGB", "PLT", "WBC"],
            "Second facility did not receive its configured panel",
        )
        stages.append("site_activation_and_native_query")
        if verify_result:
            verify_result(port, reply)


def main():
    artifact = ROOT / "evidence/second-site.json"
    rows: list[str] = []
    outcome: dict = {
        "status": "failed",
        "checks": rows,
        "started_at": datetime.now(UTC).isoformat(),
    }
    try:
        with tempfile.TemporaryDirectory(dir=STATE, prefix="second-site-") as tmp:
            run(Path(tmp), rows)
        outcome["status"] = "pass"
    except Exception as exc:
        outcome["error"] = type(exc).__name__
        raise
    finally:
        outcome["finished_at"] = datetime.now(UTC).isoformat()
        private_json(artifact, outcome)
    print("Second facility commissioned and verified through native CBC query.")


if __name__ == "__main__":
    main()
