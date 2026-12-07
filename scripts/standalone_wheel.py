"""Install the release wheel outside the checkout and request its Django console."""

import hashlib
import importlib.util
import json
import os
import platform
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    wheel = ROOT / "dist" / f"care_labconnect-{version}-py3-none-any.whl"
    installer = (
        [sys.executable, "-m", "pip", "install"]
        if importlib.util.find_spec("pip")
        else ["uv", "pip", "install"]
    )
    assets = {
        path.relative_to(ROOT).as_posix(): path
        for directory in ["standalone/templates", "standalone/static"]
        for path in (ROOT / directory).rglob("*")
        if path.is_file()
    }
    with zipfile.ZipFile(wheel) as archive:
        bundled = {
            name
            for name in archive.namelist()
            if name.startswith(("standalone/templates/", "standalone/static/"))
            and not name.endswith("/")
        }
        assert set(assets) == bundled and all(
            archive.read(name) == assets[name].read_bytes() for name in bundled
        ), "Wheel console contents differ from the source"
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "installed"
        subprocess.run(
            [
                *installer,
                "--no-index",
                "--no-deps",
                "--target",
                str(target),
                str(wheel),
            ],
            cwd=tmp,
            check=True,
        )
        subprocess.run(
            [sys.executable, "-I", __file__, "--probe", str(target), version],
            cwd=tmp,
            env={**os.environ, "LABCONNECT_ALLOWED_HOSTS": "localhost"},
            check=True,
        )
    evidence = {
        "status": "pass",
        "verified_at": datetime.now(UTC).isoformat(),
        "version": version,
        "python": platform.python_version(),
        "wheel": {
            "filename": wheel.name,
            "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        },
        "runtime_lock_sha256": hashlib.sha256(
            (ROOT / "deploy/standalone/requirements.lock").read_bytes()
        ).hexdigest(),
        "standalone_package_and_profile_loaded_from_wheel": True,
        "server_rendered_login_and_csrf": True,
        "installed_stylesheets_served": True,
        "ui_resources_equal_checkout": True,
        "static_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in sorted(assets.items())
            if name.startswith("standalone/static/")
        },
        "packaged_templates": sum(
            name.startswith("standalone/templates/") for name in assets
        ),
        "packaged_static_files": sum(
            name.startswith("standalone/static/") for name in assets
        ),
        "command": "python scripts/standalone_wheel.py",
    }
    (ROOT / "evidence/standalone-wheel.json").write_text(
        json.dumps(evidence, indent=2) + "\n"
    )


def probe(target, version):
    # The checkout is outside cwd and isolated mode ignores user path settings.
    sys.path.insert(0, str(target))
    sys.path.append(str(Path(__file__).resolve().parent))
    import django
    from standalone_smoke_html import LoginPage

    django.setup()
    from importlib.metadata import version as installed_version

    from django.test import Client
    from django.urls import resolve

    import profiles
    import standalone
    from labconnect.protocol import get_profile

    assert Path(standalone.__file__).is_relative_to(target)
    assert Path(profiles.__file__).is_relative_to(target)
    assert installed_version("care-labconnect") == version
    assert get_profile("cbc-hl7-v1")["capabilities"]["query"]["supported"]
    assert resolve("/api/labconnect/v1/edge/enroll/").url_name

    client = Client(HTTP_HOST="localhost")
    response = client.get("/login", secure=True, follow=True)
    assert response.status_code == 200
    login = LoginPage(response.content)
    for url in [
        *login.styles,
        "/static/standalone/care-logo.svg",
        "/THIRD_PARTY_NOTICES.txt",
    ]:
        response = client.get(url, secure=True)
        assert response.status_code == 200
        if url.endswith(".css"):
            assert "text/css" in response.headers["Content-Type"]
        body = (
            b"".join(response.streaming_content)
            if response.streaming
            else response.content
        )
        path = target / "standalone/static/standalone" / url.rsplit("/", 1)[-1]
        assert body == path.read_bytes()
    print("Installed wheel served the login form, CSRF token, stylesheets and profile.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--probe"]:
        probe(Path(sys.argv[2]), sys.argv[3])
    else:
        main()
