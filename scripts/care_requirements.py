"""Export the pinned CARE lock for the native Linux development venv."""

import json
import sys
from pathlib import Path

lock = json.loads(Path(sys.argv[1]).read_text())
packages = dict(lock["default"])
for name in (
    "ruff",
    "model-bakery",
    "faker",
    "freezegun",
    "django-extensions",
    "mypy",
    "mypy-extensions",
    "types-requests",
    "pathspec",
    "librt",
    "tblib",
):
    if name in lock["develop"]:
        packages[name] = lock["develop"][name]
# CARE locks the locally compiled libpq adapter. Use its same-version wheel.
del packages["psycopg-c"]
packages["psycopg-binary"] = {"version": packages["psycopg"]["version"]}
for name, metadata in sorted(packages.items()):
    if name == "python-magic":
        print(
            "python-magic @ https://github.com/ohcnetwork/python-magic-bin/releases/download/v0.1/"
            "python_magic-0.4.28-py2.py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
        )
    else:
        print(
            name
            + metadata["version"]
            + (" ; " + metadata["markers"] if "markers" in metadata else "")
        )
