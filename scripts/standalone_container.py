"""Build the production image and exercise the shipped Compose stack in isolation."""

import hashlib
import http.client
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
from http.cookies import SimpleCookie
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy/standalone"
IMAGE = "care-labconnect-server:0.3.0"
AUTH = "/api/labconnect/v1/auth/"


def smoke(directory):
    build = ["docker", "build", "-f", str(DEPLOY / "Dockerfile"), "-t", IMAGE]
    if build_ca := os.getenv("LABCONNECT_BUILD_CA"):
        build.extend(["--secret", f"id=build_ca,src={Path(build_ca).resolve()}"])
    subprocess.run([*build, "."], cwd=ROOT, check=True)
    secret, password, facility = secrets.token_hex(32), secrets.token_hex(32), uuid4()
    values = {
        "LABCONNECT_SECRET_KEY": secrets.token_hex(32),
        "LABCONNECT_POSTGRES_PASSWORD": secret,
        "LABCONNECT_DATABASE_URL": f"postgresql://labconnect:{secret}@db:5432/labconnect",
        "LABCONNECT_TENANT": "container-smoke",
        "LABCONNECT_FACILITY_ID": str(facility),
        "LABCONNECT_ALLOWED_HOSTS": "localhost",
        "LABCONNECT_TRUSTED_ORIGINS": "https://localhost",
        "LABCONNECT_TRUST_PROXY": "true",
        "LABCONNECT_DEMO": "false",
        "LABCONNECT_PORT": "0",
        "CARE_API_URL": "https://care-api.example.invalid",
        "CARE_WEB_URL": "https://care.example.invalid",
        "CARE_SERVICE_USERNAME": "smoke",
        "CARE_SERVICE_PASSWORD": secrets.token_hex(32),
        "CARE_LOCATION_IDS": str(uuid4()),
    }
    env_file = directory / "smoke.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    compose_cmd = [
        "docker",
        "compose",
        "-p",
        "lcprod" + uuid4().hex[:12],
        "-f",
        str(DEPLOY / "compose.yaml"),
        "--env-file",
        str(env_file),
    ]
    env = {k: v for k, v in os.environ.items() if k not in values}
    env["LABCONNECT_ENV_FILE"] = str(env_file)

    def compose(*args, stdin=None):
        return subprocess.run(
            [*compose_cmd, *args],
            env=env,
            input=stdin,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout.strip()

    cookies: SimpleCookie = SimpleCookie()

    def request(path, data=None, csrf=""):
        # The app receives this protocol header from its TLS-terminating reverse proxy.
        headers = {"Host": "localhost", "X-Forwarded-Proto": "https"}
        if cookies:
            headers["Cookie"] = "; ".join(f"{k}={m.value}" for k, m in cookies.items())
        if data is not None:
            headers.update(
                {
                    "Content-Type": "application/json",
                    "Origin": "https://localhost",
                    "X-CSRFToken": csrf,
                }
            )
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request(
                "POST" if data is not None else "GET",
                path,
                body=json.dumps(data) if data is not None else None,
                headers=headers,
            )
            response = connection.getresponse()
            for name, value in response.getheaders():
                if name.lower() == "set-cookie":
                    cookies.load(value)
            body = response.read()
            if response.status != 200:
                raise AssertionError(f"{path} returned HTTP {response.status}")
            return body
        finally:
            connection.close()

    def ready():
        for _ in range(60):
            try:
                if json.loads(request("/health/"))["mode"] == "standalone":
                    return
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.5)
        raise RuntimeError("Production web service did not become ready")

    try:
        compose("up", "-d", "--no-build")
        port = int(compose("port", "web", "8000").rsplit(":", 1)[1])
        ready()
        html = request("/login").decode()

        asset = re.search(r'<script[^>]+src="([^"]+\.js)"', html)
        assert asset and len(request(asset[1])) > 10000
        assert len(request("/THIRD_PARTY_NOTICES.txt")) > 100
        assert compose("exec", "-T", "web", "id", "-u") == "10001"
        web = compose("ps", "-q", "web")
        readonly = subprocess.check_output(
            ["docker", "inspect", "-f", "{{.HostConfig.ReadonlyRootfs}}", web],
            text=True,
        ).strip()
        assert readonly == "true"
        compose(
            "exec",
            "-T",
            "web",
            "labconnect-server",
            "labconnect_operator",
            "smoke",
            "--roles",
            "read",
            "--password-stdin",
            stdin=password + "\n",
        )
        csrf = json.loads(request(AUTH + "session/"))["csrf_token"]
        signed = json.loads(
            request(AUTH + "login/", {"username": "smoke", "password": password}, csrf)
        )
        assert signed["authenticated"] and signed["facility_id"] == str(facility)
        assert (
            cookies["labconnect_session"]["secure"]
            and cookies["labconnect_session"]["httponly"]
        )
        assert (
            cookies["labconnect_csrf"]["secure"]
            and not cookies["labconnect_session"]["domain"]
        )
        assert (
            json.loads(request(f"/api/labconnect/v1/facilities/{facility}/dashboard/"))[
                "gateways"
            ]
            == []
        )
        compose("restart", "worker", "web")
        port = int(compose("port", "web", "8000").rsplit(":", 1)[1])
        ready()
        assert json.loads(request(AUTH + "session/"))["authenticated"]
        assert {"web", "worker", "db"} <= set(
            compose("ps", "--services", "--status", "running").splitlines()
        )
        print(
            "Verified the production image, migrations, worker, compiled console and local operator session."
        )
        return {
            "status": "pass",
            "command": "python3 scripts/standalone_container.py",
            "image": IMAGE,
            "docker_image_id": subprocess.check_output(
                ["docker", "image", "inspect", "-f", "{{.Id}}", IMAGE], text=True
            ).strip(),
            "server_lock_sha256": hashlib.sha256(
                (DEPLOY / "requirements.lock").read_bytes()
            ).hexdigest(),
            "nonroot_uid": 10001,
            "read_only_root": True,
            "demo_mode": False,
            "secure_host_session_and_csrf": True,
            "local_role_login_over_proxy_boundary": True,
            "session_survived_web_and_worker_restart": True,
            "compiled_console_asset": True,
        }
    finally:
        compose("down", "-v", "--remove-orphans")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        report = smoke(Path(tmp))
    (ROOT / "evidence/standalone-containers.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
