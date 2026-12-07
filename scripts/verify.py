"""Run the software checks and record exact commands, exit codes and summaries."""

import json
import os
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(os.environ["LC_ROOT"])
STATE = Path(os.environ["LC_STATE"])
CARE = Path(os.environ["CARE_SRC"])
UI = Path(os.environ["CARE_FE_SRC"])
REPORT = ROOT / "evidence/checks.json"
AREAS = ["labconnect", "profiles", "simulators", "deploy", "scripts", "tests"]
CORE_TESTS = [
    "care.emr.tests.test_specimen_api",
    "care.emr.tests.test_service_request_api",
    "care.emr.tests.test_diagnostic_report_api",
]


def main():
    report: dict[str, Any] = {"started_at": datetime.now(UTC).isoformat(), "checks": {}}

    def record(name, command, cwd=ROOT, extra=None, capture=None):
        print(f"Checking {name}", flush=True)
        log = STATE / f"check-{name}.log"
        start = time.monotonic()
        with log.open("wb") as stream:
            result = subprocess.run(
                command,
                cwd=cwd,
                env={**os.environ, **(extra or {})},
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=False,
            )
        output = log.read_text(errors="replace")
        row = {
            "command": command,
            "cwd": os.path.relpath(cwd, ROOT),
            "status": "pass" if result.returncode == 0 else "fail",
            "exit_code": result.returncode,
            "seconds": round(time.monotonic() - start, 2),
        }
        if capture:
            matches = re.findall(capture, output, re.M)
            if matches:
                row["summary"] = matches[-1]
        if result.returncode:
            print(f"Failed {name}. See .demo/check-{name}.log", flush=True)
        report["checks"][name] = row
        REPORT.write_text(json.dumps(report, indent=2) + "\n")

    record("python-format", ["ruff", "format", "--check", *AREAS])
    record("python-lint", ["ruff", "check", *AREAS])
    record(
        "python-types",
        [
            "mypy",
            "--ignore-missing-imports",
            "--explicit-package-bases",
            "--follow-imports=skip",
            "--check-untyped-defs",
            *AREAS,
        ],
    )
    record("care-registration", ["python", str(CARE / "manage.py"), "check"])
    record("migrations", ["python", str(CARE / "manage.py"), "migrate", "--noinput"])
    record(
        "migration-drift",
        ["python", str(CARE / "manage.py"), "makemigrations", "--check", "--dry-run"],
    )
    record(
        "schema",
        ["python", "scripts/openapi.py", "--check"],
        capture=r"Verified [^\n]+",
    )
    record(
        "protocol",
        ["python", "-m", "unittest", "discover", "-s", "tests/protocol", "-v"],
        capture=r"Ran \d+ tests? in [\d.]+s",
    )
    record(
        "care-tests",
        [
            "python",
            str(CARE / "manage.py"),
            "test",
            "--keepdb",
            "--noinput",
            *CORE_TESTS,
            "tests.test_clinical",
            "tests.test_delivery",
        ],
        extra={"DJANGO_SETTINGS_MODULE": "deploy.test_settings"},
        capture=r"Ran \d+ tests? in [\d.]+s",
    )
    record("go-format", ["bash", "-ec", 'test -z "$(gofmt -l .)"'], ROOT / "agent")
    record("go-vet", ["go", "vet", "./..."], ROOT / "agent")
    record(
        "go-race", ["go", "test", "-race", "-count=1", "-json", "./..."], ROOT / "agent"
    )
    shutil.copyfile(STATE / "check-go-race.log", ROOT / "evidence/go-race.jsonl")
    record("native-artifacts", ["bash", "deploy/agent/build.sh"])
    record("backend-wheel", ["uv", "build", "--wheel", "--out-dir", "dist"])
    record("wheel-install", ["python", "scripts/wheel_smoke.py"])
    record(
        "ui-format-lint-types",
        ["npm", "run", "check"],
        Path(os.environ["LABCONNECT_LEGACY_UI"]),
    )
    record(
        "ui-tests",
        ["npm", "test"],
        Path(os.environ["LABCONNECT_LEGACY_UI"]),
        capture=r"(?:#|ℹ) tests \d+",
    )
    record(
        "care-frontend-tests",
        ["npm", "run", "test:unit"],
        UI,
        capture=r"(?:#|ℹ) tests \d+",
    )
    record(
        "ui-build",
        ["npm", "run", "build:federated"],
        Path(os.environ["LABCONNECT_LEGACY_UI"]),
    )
    report["finished_at"] = datetime.now(UTC).isoformat()
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return int(any(item["status"] != "pass" for item in report["checks"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
