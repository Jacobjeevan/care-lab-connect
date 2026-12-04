"""Apply one facility's instrument configuration through the authenticated CARE API."""

import argparse
import getpass
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import requests
from jsonschema import ValidationError

from labconnect.protocol import ProtocolError, validate_site


class ConfigError(Exception):
    pass


class Operator:
    def __init__(self, origin, token, facility):
        parts = urlsplit(origin)
        loopback = parts.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not parts.hostname
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
            or parts.path not in {"", "/"}
            or (parts.scheme != "https" and not (loopback and parts.scheme == "http"))
        ):
            raise ConfigError(
                "Use a CARE HTTPS origin. Loopback HTTP is supported for the demo."
            )
        self.base = (
            origin.rstrip("/") + f"/api/labconnect/v1/facilities/{UUID(facility)}/"
        )
        self.session = requests.Session()
        self.session.headers.update(Authorization="Bearer " + token)

    def call(self, route, data=None):
        response = self.session.request(
            "GET" if data is None else "POST",
            self.base + route,
            json=data,
            timeout=(5, 25),
            allow_redirects=False,
        )
        if not 200 <= response.status_code < 300:
            raise ConfigError(
                f"CARE returned HTTP {response.status_code} for {route}. Check scope, approvals and expected versions."
            )
        return response.json()


def apply(
    operator, config, stage, *, barcode=None, receipt_id=None, connection_checked=False
):
    """Run one resumable operator action. CARE owns authorization and audit."""
    validate_site(config)
    snapshot = operator.call("dashboard/")
    gateway = config["gateway_id"]
    if not any(g["id"] == gateway and not g["revoked"] for g in snapshot["gateways"]):
        raise ConfigError("The selected gateway is absent or revoked at this facility.")
    fields = dict(
        name=config["device"],
        profile=config["profile"],
        mode=config["mode"],
        connection=config["connection"],
        capabilities=config["capabilities"],
    )
    candidates = [
        d
        for d in snapshot["devices"]
        if d["gateway_id"] == gateway and d["name"] == fields["name"]
    ]
    if stage == "bind" and not candidates:
        return operator.call("devices/", {"gateway_id": gateway, **fields})
    if len(candidates) != 1 or any(candidates[0][k] != v for k, v in fields.items()):
        raise ConfigError(
            "The manifest must match one bound instrument, connection and profile exactly."
        )
    device = candidates[0]
    ident = device["id"]
    if stage == "bind":
        return {"id": ident, "status": device["status"]}
    if stage == "commission":
        if not receipt_id or not barcode or not connection_checked:
            raise ConfigError(
                "Commission requires the actual test receipt, scanned barcode and confirmed connection."
            )
        operator.call(
            f"devices/{ident}/commission/",
            {
                "receipt_id": str(UUID(receipt_id)),
                "barcode": barcode,
                "connection_ok": True,
            },
        )
        return {"id": ident, "commissioned": True}
    if not device["commissioning"].get("receipt_id"):
        raise ConfigError(
            "Complete and record the commissioning run before approving this manifest."
        )
    if stage in {"approve-order", "approve-result"}:
        direction = stage.removeprefix("approve-")
        approvals = []
        for mapping in config[direction + "_mappings"]:
            result = operator.call(
                "mappings/", {"device_id": ident, "direction": direction, **mapping}
            )
            approvals.append(
                {
                    "source_code": mapping["source_code"],
                    "id": result["id"],
                    "version": result["version"],
                }
            )
        return {"id": ident, "direction": direction, "approvals": approvals}
    if stage == "activate-simulation":
        return operator.call(f"devices/{ident}/activate/", {"level": "simulated"})
    raise ConfigError("Unknown commissioning action.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=[
            "check",
            "bind",
            "commission",
            "approve-order",
            "approve-result",
            "activate-simulation",
        ],
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--care", help="CARE HTTPS origin")
    parser.add_argument(
        "--token-file",
        type=Path,
        help="Private file containing the current operator's CARE access token. Otherwise prompt.",
    )
    parser.add_argument("--receipt-id")
    parser.add_argument("--barcode")
    parser.add_argument("--connection-checked", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = validate_site(json.loads(args.manifest.read_text()))
        if args.action == "check":
            print(
                f"Validated {config['profile']} for facility {config['facility_id']}."
            )
            return 0
        if not args.care:
            parser.error("Set --care to the intended CARE origin.")
        token = (
            args.token_file.read_text().strip()
            if args.token_file
            else getpass.getpass("CARE operator access token: ")
        )
        op = Operator(args.care, token, config["facility_id"])
        try:
            result = apply(
                op,
                config,
                args.action,
                barcode=args.barcode,
                receipt_id=args.receipt_id,
                connection_checked=args.connection_checked,
            )
        finally:
            op.session.close()
        print(json.dumps(result))
        return 0
    except (
        OSError,
        ValueError,
        ValidationError,
        ProtocolError,
        ConfigError,
        requests.RequestException,
    ) as exc:
        # Validation and HTTP bodies may contain sensitive input. Emit only safe categories.
        print(
            str(exc)
            if isinstance(exc, ConfigError)
            else f"Invalid configuration or connection ({type(exc).__name__}).",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
