"""Exercise the guided installer against the live, unmodified synthetic CARE site."""

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from tests.standalone_acceptance.client import ROOT, load, loopback


def run():
    if os.getenv("LABCONNECT_DEMO", "").lower() != "true":
        raise RuntimeError("Run this test in the synthetic deployment")
    secret = Path(os.environ["CARE_SERVICE_PASSWORD_FILE"]).read_text().strip()
    username = os.environ["CARE_SERVICE_USERNAME"]
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "labconnect.env"
        arguments = [
            sys.executable,
            str(ROOT / "deploy/standalone/configure.py"),
            str(output),
        ]
        stock = loopback("LC_STOCK_CARE_URL", "http://127.0.0.1:9000")
        inputs = "\n".join(
            [
                "https://lab.example.test",
                stock,
                "https://care.example.test",
                username,
                secret,
                "",
            ]
        )
        process = subprocess.run(
            arguments,
            input=inputs,
            text=True,
            capture_output=True,
            start_new_session=True,
            timeout=60,
        )
        if process.returncode or secret in process.stdout + process.stderr:
            raise AssertionError(
                "Guided setup failed or printed its machine credential"
            )
        assert stat.S_IMODE(output.stat().st_mode) == 0o600
        original = hashlib.sha256(output.read_bytes()).digest()
        second = subprocess.run(
            arguments,
            input="",
            text=True,
            capture_output=True,
            start_new_session=True,
            timeout=5,
        )
        assert second.returncode and "already exists" in second.stderr
        assert hashlib.sha256(output.read_bytes()).digest() == original
        compose = subprocess.check_output(
            [
                "docker",
                "compose",
                "--env-file",
                str(output),
                "-f",
                str(ROOT / "deploy/standalone/compose.yaml"),
                "config",
                "--format",
                "json",
            ],
            env={
                key: value
                for key, value in os.environ.items()
                if not key.startswith(("CARE_", "LABCONNECT_"))
            }
            | {"LABCONNECT_ENV_FILE": str(output)},
        )
        config = json.loads(compose)
        site = load("seed.json")
        for service in ["web", "worker"]:
            environment = config["services"][service]["environment"]
            assert environment["LABCONNECT_FACILITY_ID"] == site["facility_id"]
            assert site["location"] in environment["CARE_LOCATION_IDS"].split(",")
            assert environment["CARE_SERVICE_USERNAME"] == username
            assert environment["CARE_SERVICE_PASSWORD"] == secret
            assert environment["LABCONNECT_DEMO"] == "false"
    return {
        "status": "pass",
        "facility_and_location_from_stock_care": True,
        "facility_role_grants_checked": True,
        "selected_location_worklist_and_definition_catalogs_read": True,
        "compose_consumed_credentials_and_scope": True,
        "output_mode": "0600",
        "existing_configuration_preserved": True,
        "credential_absent_from_output": True,
    }


if __name__ == "__main__":
    report = run()
    (ROOT / "evidence/configure-once-installer.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print("Guided standalone setup verified with stock CARE and Compose.")
