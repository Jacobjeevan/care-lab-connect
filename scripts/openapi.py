"""Generate the v1 contract from registered CARE URLs, request serializers and wire vectors."""

import argparse
import base64
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import django
from jsonschema import Draft4Validator

django.setup()

from django.urls import URLResolver, resolve  # noqa: E402

from labconnect import clinical_views, inputs, urls  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "contracts/openapi-v1.json"
ID = "00000000-0000-4000-8000-000000000031"
TIME = "2026-04-15T06:22:30Z"
VECTORS = json.loads((ROOT / "tests/protocol/vectors/cbc.json").read_text())
RAW = VECTORS["result"].encode("ascii")
ENC = base64.b64encode(RAW).decode()
SHA = hashlib.sha256(RAW).hexdigest()
PROFILE = "cbc-hl7-v1"
DEVICE = {"device_id": ID}
CONNECTION = {"transport": "mllp", "listen": "127.0.0.1:7701", "peer_ip": "127.0.0.1"}
BINDING = {
    "name": "Synthetic CBC",
    "profile": PROFILE,
    "mode": "query",
    "capabilities": ["results", "query"],
    "connection": CONNECTION,
}
DEVICE_OUTPUT = {"id": ID, **BINDING, "paused": False, "status": "draft"}
ENROLLMENT = {
    "gateway_id": ID,
    "credential": "example-single-use-enrollment",
    "expires_at": TIME,
}
CUSTODY = {"receipt_id": ID, "status": "pending"}
COMMISSION = {"connection_ok": True, "barcode": "LC-00031", "receipt_id": ID}
MAPPING = {
    **DEVICE,
    "direction": "result",
    "source_code": "WBC",
    "definition_id": ID,
    "specimen_type": "EDTA",
    "method": "",
    "unit": "10*3/uL",
    "coding_system": "urn:ohc:lab-connect:cbc-hl7-v1",
}
# Each entry specifies request type, sample input, sample output and a public contract description.
EDGE = {
    "enroll": (
        inputs.Enrollment,
        {"credential": ENROLLMENT["credential"]},
        {
            "token": "example-gateway-credential",
            "gateway_id": ID,
            "contract_version": 1,
        },
        "Exchange a ten-minute single-use credential for the gateway bearer credential.",
    ),
    "config": (
        inputs.ConfigInput,
        {"devices": [{"id": ID, "queue_depth": 0, "connected": True}]},
        {"devices": [DEVICE_OUTPUT], "contract_version": 1},
        "Report instrument telemetry and fetch this gateway's assigned devices and capabilities.",
    ),
    "query": (
        inputs.QueryInput,
        {**DEVICE, "wire_b64": base64.b64encode(VECTORS["query"].encode()).decode()},
        {
            "wire_b64": base64.b64encode(
                b"\x0bMSH|^~\\&|CARE|LAB|CBC|LAB|20260415115159+0530||RSP^K11|CTX-02|P|2.5.1|||NE|NE\rMSA|AA|CTX-02\rQAK|TAG-04|NF\r\x1c\r"
            ).decode(),
            "deliveries": [],
        },
        "Resolve the scoped barcode with current CARE eligibility and render a native response.",
    ),
    "receipt": (
        inputs.ReceiptInput,
        {
            **DEVICE,
            "edge_id": ID,
            "digest": SHA,
            "profile": PROFILE,
            "captured_at": TIME,
            "wire_b64": ENC,
            "metadata": {"transport": "mllp"},
        },
        CUSTODY,
        "Commit exact wire bytes and pending processing. Replay the original edge ID and capture evidence.",
    ),
    "receipt-status": (
        inputs.ReceiptStatus,
        {**DEVICE, "receipt_id": ID},
        CUSTODY,
        "Read processing state independently from custody.",
    ),
    "lease": (
        inputs.EdgeDevice,
        DEVICE,
        {"assignment": None},
        "Lease one eligible push assignment or return null.",
    ),
    "confirm": (
        inputs.AttemptInput,
        {**DEVICE, "attempt_id": ID},
        {"authorized": False},
        "Recheck the current version and eligibility immediately before the first socket write.",
    ),
    "outcome": (
        inputs.OutcomeInput,
        {**DEVICE, "attempt_id": ID, "outcome": "unknown"},
        {"status": "unknown"},
        "Commit the exact instrument response or uncertain outcome. Replays must agree with prior evidence.",
    ),
}
OPERATOR = {
    "enroll": (
        inputs.GatewayName,
        {"name": "Synthetic bench gateway"},
        ENROLLMENT,
        "Create a facility gateway.",
    ),
    "rotate": (
        inputs.Empty,
        {},
        ENROLLMENT,
        "Invalidate the old token and issue a new enrollment credential.",
    ),
    "revoke": (
        inputs.Empty,
        {},
        {"revoked": True},
        "Revoke the gateway and both credentials.",
    ),
    "devices": (
        inputs.DeviceInput,
        {"gateway_id": ID, **BINDING},
        DEVICE_OUTPUT,
        "Bind an explicit local device and profile revision.",
    ),
    "mappings": (
        inputs.MappingInput,
        MAPPING,
        {"id": ID, "version": 1},
        "Approve an immutable order or result mapping revision.",
    ),
    "commission": (
        inputs.CommissionInput,
        COMMISSION,
        {
            **COMMISSION,
            "specimen_type": "EDTA",
            "analytes": [
                {"code": "WBC", "unit": "10*3/uL", "value": "4.500", "mapped": False}
            ],
        },
        "Verify a commissioning receipt and preview mapping coverage.",
    ),
    "activate": (
        inputs.ActivateInput,
        {"level": "simulated"},
        {**DEVICE_OUTPUT, "status": "simulated"},
        "Activate the tested capabilities subject to evidence level and assay approvals.",
    ),
    "profile-pause": (
        inputs.PauseInput,
        {"paused": True},
        {"profile": PROFILE, "paused": True},
        "Pause or resume every facility binding of a profile revision.",
    ),
    "pause": (
        inputs.PauseInput,
        {"paused": True},
        {**DEVICE_OUTPUT, "paused": True},
        "Pause or resume one instrument.",
    ),
    "send": (
        inputs.Empty,
        {},
        {"id": ID, "mode": "push", "status": "available"},
        "Queue assigned work for push delivery.",
    ),
    "rerun": (
        inputs.Reason,
        {"reason": "Bench supervisor approved repeat after instrument inspection"},
        {"id": ID, "mode": "query", "status": "available"},
        "Create a separately identified, audited repeat.",
    ),
    "resolve": (
        inputs.Resolution,
        {"reason": "Compared synthetic instrument log", "disposition": "not_run"},
        {"open": False},
        "Record a human decision and reconcile uncertain delivery.",
    ),
    "raw": (
        None,
        None,
        {"receipt_id": ID, "wire_b64": ENC, "digest": SHA, "profile": PROFILE},
        "Read role-restricted raw custody evidence.",
    ),
    "refresh": (
        inputs.Empty,
        {},
        {"refreshed": True},
        "Reconcile authoritative facility orders and specimens.",
    ),
    "dashboard": (
        None,
        None,
        {
            "demo": True,
            "permissions": {
                "manage": True,
                "read": True,
                "approve": True,
                "review": True,
            },
            "gateways": [],
            "devices": [],
            "mappings": [],
            "assignments": [],
            "receipts": [],
            "exceptions": [],
            "clinical_links": [],
        },
        "Read the facility worklist, latest telemetry, approvals and clinical links.",
    ),
}


OPERATOR.update(
    {
        "aliases": (
            clinical_views.Association,
            {"specimen_id": ID, "alias": "LC31"},
            {"status": "approved"},
            "Approve an exact short alias within the facility.",
        ),
        "routes": (
            clinical_views.Association,
            {
                "specimen_id": ID,
                "device_id": ID,
                "service_request_id": ID,
                "definition_id": ID,
            },
            {"status": "approved"},
            "Approve an explicit ordered analyte, aliquot and bench route.",
        ),
        "tube-links": (
            clinical_views.Association,
            {"specimen_id": ID, "service_request_id": ID},
            {"status": "approved"},
            "Approve another order for an existing tube and encounter.",
        ),
        "labconnect-provenance": (
            None,
            None,
            [
                {
                    "analyte_id": ID,
                    "observation_id": ID,
                    "receipt_id": ID,
                    "assignment_id": ID,
                    "profile": PROFILE,
                    "version": 1,
                    "mapping_id": ID,
                    "run_id": "RUN-55",
                    "received_at": TIME,
                    "captured_at": TIME,
                    "source": {"code": "WBC", "value": "4.500", "unit": "10*3/uL"},
                }
            ],
            "Read the source, receipt and interpretation provenance of an authorized CARE report.",
        ),
        "labconnect-tube": (
            clinical_views.TubeScan,
            {"accession": "LC-00031"},
            {
                "accession": "LC-00031",
                "specimen_id": ID,
                "service_request_id": ID,
                "encounter_id": ID,
            },
            "Resolve a tube for an authorized operator workflow.",
        ),
        "labconnect-clinical-cases": (
            None,
            None,
            [
                {
                    "id": ID,
                    "receipt_id": ID,
                    "code": "WBC",
                    "reason": "Check the approved result mapping.",
                    "device_id": ID,
                }
            ],
            "List facility clinical review cases.",
        ),
        "labconnect-clinical-decision": (
            clinical_views.Decision,
            {
                "action": "document_amendment",
                "note": "Reviewed according to local amendment procedure.",
                "preview": "0" * 64,
            },
            {"status": "amendment_documented"},
            "Decide a reviewed case against a specific preview hash.",
        ),
    }
)


def schema_for(example):
    if isinstance(example, dict):
        return {
            "type": "object",
            "properties": {k: schema_for(v) for k, v in example.items()},
        }
    if isinstance(example, list):
        return {"type": "array", "items": schema_for(example[0]) if example else {}}
    if isinstance(example, bool):
        return {"type": "boolean"}
    if isinstance(example, int):
        return {"type": "integer"}
    if example is None:
        return {"type": "object", "nullable": True}
    if example == ID:
        return {"type": "string", "format": "uuid"}
    if example == TIME:
        return {"type": "string", "format": "date-time"}
    return {"type": "string"}


def routes(patterns, prefix="/api/labconnect/"):
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from routes(p.url_patterns, route)
        else:
            if p.name == "labconnect-association":
                for action in ("aliases", "tube-links", "routes"):
                    yield (
                        re.sub(
                            r"<(?:uuid|slug):(\w+)>", r"{\1}", prefix + action + "/"
                        ),
                        p,
                    )
            else:
                yield re.sub(r"<(?:uuid|slug):(\w+)>", r"{\1}", route), p


def request_schema(cls):
    # DRF's mapper handles choice/min/max constraints and nested list serializers.
    from rest_framework.schemas.openapi import AutoSchema as DRFAutoSchema

    mapped = DRFAutoSchema().map_serializer(cls())
    for name, field in cls().fields.items():
        if isinstance(field, inputs.Wire):
            mapped["properties"][name].update(format="byte", maxLength=field.max_length)
    mapped["additionalProperties"] = False
    return mapped


def response_schema(action, example):
    schema = schema_for(example)
    if action == "confirm":
        schema["properties"]["wire_b64"] = {"type": "string", "format": "byte"}
    if action == "lease":
        schema["properties"]["assignment"].update(
            properties={
                "attempt_id": schema_for(ID),
                "delivery_id": schema_for(ID),
                "revision": {"type": "integer"},
                "wire_b64": {"type": "string", "format": "byte"},
            }
        )
    if action == "query":
        schema["properties"]["deliveries"]["items"] = schema_for(
            {"attempt_id": ID, "delivery_id": ID}
        )
    return schema


def build():
    out: dict[str, Any] = {
        "openapi": "3.0.3",
        "info": {
            "version": "1.0.0",
            "title": "CARE Lab Connect",
            "description": "Facility-scoped gateway and operator API. Raw wire bytes use standard base64. "
            "Times are ISO 8601 with an offset. A successful receipt means durable CARE custody.",
        },
        "paths": {},
        "components": {
            "securitySchemes": {
                "CARE": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
                "Gateway": {"type": "http", "scheme": "bearer"},
            },
            "schemas": {},
        },
    }
    for path, pattern in routes(urls.urlpatterns):
        kind = "edge" if "/edge/" in path else "operator"
        action = pattern.default_args.get("action", pattern.name)
        if action == "labconnect-association":
            action = path.rstrip("/").split("/")[-1]
        registry = EDGE if kind == "edge" else OPERATOR
        cls, req, res, description = registry[action]
        actual = re.sub(r"\{\w+\}", ID, path.replace("{profile}", PROFILE))
        assert resolve(actual).url_name == pattern.name, actual
        op: dict[str, Any] = {
            "operationId": pattern.name
            if pattern.name != "labconnect-association"
            else f"approve-{action}",
            "summary": description,
            "security": []
            if kind == "edge" and action == "enroll"
            else [{"Gateway" if kind == "edge" else "CARE": []}],
            "parameters": [
                {
                    "name": v,
                    "in": "path",
                    "required": True,
                    "schema": schema_for(PROFILE if v == "profile" else ID),
                }
                for v in re.findall(r"\{(\w+)\}", path)
            ],
            "responses": {
                "200": {
                    "description": "Operation completed.",
                    "content": {
                        "application/json": {
                            "schema": response_schema(action, res),
                            "example": res,
                        }
                    },
                },
            },
        }
        if action == "labconnect-provenance":
            op["parameters"].append(
                {
                    "name": "report",
                    "in": "query",
                    "required": True,
                    "schema": schema_for(ID),
                }
            )
        if kind == "edge":
            op["parameters"].append(
                {
                    "name": "X-LabConnect-Version",
                    "in": "header",
                    "required": False,
                    "schema": {"type": "string", "enum": ["1"]},
                }
            )
        if cls is not None:
            validated = cls(data=req)
            if not validated.is_valid():
                raise ValueError(
                    f"Invalid documented request for {path}: {list(validated.errors)}"
                )
            model = cls.__name__
            out["components"]["schemas"][model] = request_schema(cls)
            op["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/" + model},
                        "example": req,
                    }
                },
            }
        for code, detail in {
            "400": "Invalid request or profile.",
            "403": "Permission denied.",
            "404": "No matching scoped resource.",
            "409": "Conflicting evidence or outdated assignment.",
        }.items():
            op["responses"][code] = {
                "description": detail,
                "content": {
                    "application/json": {
                        "schema": {
                            "oneOf": [
                                {"type": "object"},
                                {"type": "array", "items": {"type": "string"}},
                            ]
                        },
                        "example": {"detail": detail},
                    }
                },
            }
        if action in {"aliases", "tube-links", "routes"}:
            op["responses"]["201"] = op["responses"].pop("200")
        out["paths"][path] = {"post" if cls else "get": op}
        if action == "labconnect-clinical-decision":
            preview = {
                "preview": "0" * 64,
                "id": ID,
                "disposition": "review",
                "reason": "Review source units.",
                "code": "WBC",
                "source": {"value": "4.50", "unit": "10*3/uL", "status": "F"},
                "receipt_id": ID,
                "can_reprocess": False,
            }
            out["paths"][path]["get"] = {
                "operationId": "previewCase",
                "summary": "Preview proposed changes for one unresolved analyte.",
                "parameters": op["parameters"],
                "security": op["security"],
                "responses": {
                    **op["responses"],
                    "200": {
                        "description": "Current evidence and comparison with original CARE values.",
                        "content": {
                            "application/json": {
                                "schema": schema_for(preview),
                                "example": preview,
                            }
                        },
                    },
                },
            }
    spec = json.loads((ROOT / "tests/schema/openapi-3.0-2024-10-18.json").read_text())
    errors = list(Draft4Validator(spec).iter_errors(out))
    if errors:
        bad = errors[0]
        raise ValueError(
            f"OpenAPI validation failed at {list(bad.path)}: {bad.message[:180]}"
        )
    return json.dumps(out, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    schema = build()
    if args.check:
        if not FILE.is_file() or schema != FILE.read_text():
            raise SystemExit(
                "Schema differs. Regenerate with python scripts/openapi.py"
            )
        print(
            f"Verified {len(json.loads(schema)['paths'])} registered paths and versioned schema"
        )
    else:
        FILE.write_text(schema)
