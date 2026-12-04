"""Install the built wheel outside the source tree and exercise CARE registration."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(os.environ["LC_ROOT"])
(wheel,) = (root / "dist").glob("care_labconnect-*.whl")
with tempfile.TemporaryDirectory(dir=os.environ["LC_STATE"]) as target:
    subprocess.run(
        ["uv", "pip", "install", "--target", target, "--no-deps", str(wheel)],
        check=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from pathlib import Path
import django
django.setup()
from django.apps import apps
from django.urls import resolve
from importlib.resources import files
from labconnect.protocol import get_profile
assert Path(apps.get_app_config("labconnect").path).parent == Path.cwd()
assert resolve("/api/labconnect/v1/edge/enroll/").url_name == "lc-edge-enroll"
assert get_profile("cbc-hl7-v1")["capabilities"]["push"]["supported"]
assert files("labconnect.migrations").joinpath("0003_authorityevent.py").is_file()
print("Installed wheel, migrations, profiles and registered CARE URL verified")
""",
        ],
        cwd=target,
        env={
            **os.environ,
            "PYTHONPATH": target + os.pathsep + os.environ["PYTHONPATH"],
        },
        check=True,
    )
