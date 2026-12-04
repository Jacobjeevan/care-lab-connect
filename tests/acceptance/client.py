"""Authenticated CARE HTTP client for the isolated synthetic acceptance run."""

import json
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".demo"
OPERATOR = STATE / "operator.json"
SEED = STATE / "seed.json"


def guard_demo():
    url = os.environ.get("CARE_URL", "")
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != "deploy.demo_settings"
        or urlsplit(url).hostname not in ("127.0.0.1", "localhost")
        or os.environ.get("LABCONNECT_TENANT") != "labconnect-synthetic"
    ):
        raise RuntimeError("Source deploy/env.sh for the isolated synthetic deployment")


def private_json(path, data):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


class Care:
    def __init__(self, operator):
        guard_demo()
        self.url = os.environ["CARE_URL"].rstrip("/")
        self.session = requests.Session()
        self.session.trust_env = False
        token = self.post(
            "/api/v1/auth/login/", {k: operator[k] for k in ("username", "password")}
        )
        self.session.headers.update({"Authorization": f"Bearer {token['access']}"})
        self.facility = operator["facility_id"]

    def request(self, method, path, data=None):
        response = self.session.request(method, self.url + path, json=data, timeout=30)
        if not response.ok:
            # Retain HTTP status and safe validation categories. Request/response
            # payloads may contain credentials and must never enter the evidence.
            detail = "request rejected"
            try:
                detail = response.json().get("detail", detail)
                if not isinstance(detail, str) or len(detail) > 256:
                    detail = "invalid request"
            except (ValueError, AttributeError):
                pass
            raise RuntimeError(
                f"{method} {path}: HTTP {response.status_code} ({detail})"
            )
        return response.json() if response.content else None

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, data):
        return self.request("POST", path, data)

    @property
    def lab(self):
        return f"/api/labconnect/v1/facilities/{self.facility}/"

    @property
    def core(self):
        return f"/api/v1/facility/{self.facility}/"
