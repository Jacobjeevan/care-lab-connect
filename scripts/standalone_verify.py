"""Verify the independent application, compiled console, protocols and gateway."""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(os.environ["LC_ROOT"])
STATE = Path(os.environ["LC_STATE"])
AREAS = [
    "standalone",
    "lc_server",
    "tests/standalone_acceptance",
    "labconnect/ledger.py",
    "deploy/standalone",
]
AREAS.extend(
    str(p.relative_to(ROOT)) for p in sorted((ROOT / "scripts").glob("standalone_*.py"))
)
AREAS.extend(
    str(p.relative_to(ROOT))
    for p in sorted((ROOT / "tests").glob("test_standalone*.py"))
)
TESTS = [
    str(p.relative_to(ROOT).with_suffix("")).replace("/", ".")
    for p in sorted((ROOT / "tests").glob("test_standalone*.py"))
]


def main():
    output = ROOT / "evidence/standalone-checks.json"
    results: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
    }

    def check(name, command, cwd=ROOT):
        print(f"Checking {name}", flush=True)
        start = time.monotonic()
        with (STATE / f"check-{name}.log").open("wb") as stream:
            process = subprocess.run(
                command, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT
            )
        results["checks"][name] = {
            "command": command,
            "cwd": str(cwd.relative_to(ROOT)),
            "exit_code": process.returncode,
            "status": "pass" if process.returncode == 0 else "fail",
            "seconds": round(time.monotonic() - start, 2),
        }
        output.write_text(json.dumps(results, indent=2) + "\n")
        if process.returncode:
            print(f"Failed {name}. Inspect {STATE}/check-{name}.log.", flush=True)

    python = "python"
    ruff = ["uvx", "--from", "ruff==0.14.14", "ruff"]
    check("format", [*ruff, "format", "--check", *AREAS])
    check("lint", [*ruff, "check", *AREAS])
    check(
        "types",
        [
            "uvx",
            "--from",
            "mypy==1.19.1",
            "mypy",
            "--python-executable",
            sys.executable,
            "--ignore-missing-imports",
            "--explicit-package-bases",
            "--follow-imports=skip",
            "--check-untyped-defs",
            *AREAS,
        ],
    )
    check("standalone-registration", [python, "-m", "django", "check"])
    check(
        "independent-runtime",
        [
            python,
            "-c",
            "import django,importlib.util; django.setup(); from django.apps import apps; "
            "assert not apps.is_installed('labconnect') and apps.is_installed('standalone'); "
            "assert importlib.util.find_spec('care') is None and importlib.util.find_spec('config') is None",
        ],
    )
    check(
        "migration-drift",
        [python, "-m", "django", "makemigrations", "--check", "--dry-run"],
    )
    check("schema", [python, "scripts/standalone_openapi.py", "--check"])
    check("django", [python, "-m", "django", "test", "--keepdb", "--noinput", *TESTS])
    check(
        "protocol", [python, "-m", "unittest", "discover", "-s", "tests/protocol", "-v"]
    )
    check("go-format", ["bash", "-ec", 'test -z "$(gofmt -l .)"'], ROOT / "agent")
    check("go-vet", ["go", "vet", "./..."], ROOT / "agent")
    check("go-race", ["go", "test", "-race", "-count=1", "./..."], ROOT / "agent")
    check("console-check", ["npm", "run", "check"], ROOT / "frontend")
    check("console-unit", ["npm", "test"], ROOT / "frontend")
    check("console-build", ["npm", "run", "build:standalone"], ROOT / "frontend")
    check("notices", ["npm", "run", "notices", "--", "--check"], ROOT / "frontend")
    check("server-wheel", ["uv", "build", "--wheel", "--out-dir", "dist"])
    results["finished_at"] = datetime.now(UTC).isoformat()
    output.write_text(json.dumps(results, indent=2) + "\n")
    return int(any(row["exit_code"] for row in results["checks"].values()))


if __name__ == "__main__":
    sys.exit(main())
