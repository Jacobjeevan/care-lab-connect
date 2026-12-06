"""Check normal standalone application and gateway logs against the synthetic lab's private fixtures."""

import base64
import hashlib
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".standalone-demo"
OUTPUT = ROOT / "evidence/standalone-log-check.json"
LOGS = ("console", "worker", "gateway", "care-proxy")
SENSITIVE_PATTERNS = (
    rb"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    rb"(?i)\bBearer\s+[A-Za-z0-9_.~-]{12,}",
    rb"(?i)\b(?:labconnect_session|labconnect_csrf)=[A-Za-z0-9]{12,}",
    rb"(?i)postgres(?:ql)?://[^\s/:@]+:[^\s/@]+@",
    rb"""(?i)["'](?:password|credential|access_token|refresh_token|wire_b64)["']\s*:\s*["'][A-Za-z0-9/+=._~-]{8,}""",
    rb"MSH\|\^~|OBX\|\d+\||H\|\\\^&\|",
)


def private_markers():
    seed = json.loads((STATE / "seed.json").read_text())
    markers = {str(record["accession"]).encode() for record in seed["orders"].values()}
    for key in ("patient", "encounter"):
        markers.add(str(seed[key]).encode())
    markers.add(f"Synthetic lab specimen {seed['site']}".encode())
    for filename in (
        "app-db",
        "app-secret",
        "care-db",
        "care-secret",
        "operator-password",
        "care-service.password",
    ):
        markers.add((STATE / filename).read_bytes().strip())
    for filename in ("operator.json", "care-actor.json"):
        markers.add(json.loads((STATE / filename).read_text())["password"].encode())

    gateway_digests: set[str] = set()
    with psycopg.connect(
        host="127.0.0.1",
        port=55440,
        user="labconnect",
        dbname="labconnect",
        password=(STATE / "app-db").read_text().strip(),
    ) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        for (value,) in conn.execute(
            "SELECT accession FROM standalone_parsedrun UNION SELECT accession FROM standalone_assignment "
            "UNION SELECT session_key FROM django_session"
        ):
            # The lab can also receive short control or calibrator identifiers.
            if len(value) >= 6:
                markers.add(value.encode())
        for token, enrollment in conn.execute(
            "SELECT token_digest, enrollment_digest FROM standalone_gateway"
        ):
            gateway_digests.update(d for d in (token, enrollment) if d)
        for (wire,) in conn.execute(
            "SELECT substring(wire FROM 1 FOR 36) FROM standalone_receipt"
        ):
            if len(wire) >= 12:
                # Choose a complete base64 quantum so this also matches a longer encoded frame.
                markers.add(base64.b64encode(bytes(wire)[: len(wire) // 3 * 3]))
    if not all(markers):
        raise ValueError("Empty fixture marker.")
    return markers, gateway_digests


def count_matches(log, markers, gateway_digests):
    # Include unlabelled, still-issued opaque gateway credentials without knowing their plaintext.
    digest_matches = sum(
        hashlib.sha256(value).hexdigest() in gateway_digests
        for value in set(
            re.findall(
                rb"(?<![A-Za-z0-9_-])(?:[A-Za-z0-9_-]{43}|[A-Za-z0-9_-]{64})(?![A-Za-z0-9_-])",
                log,
            )
        )
    )
    return (
        sum(sample in log for sample in markers)
        + sum(bool(re.search(pattern, log)) for pattern in SENSITIVE_PATTERNS)
        + digest_matches
    )


def run():
    if (
        os.environ.get("LABCONNECT_DEMO") != "true"
        or Path(os.environ.get("LC_STATE", "")).resolve() != STATE
    ):
        raise ValueError("Use the local synthetic standalone deployment.")
    markers, gateway_digests = private_markers()
    counts = {}
    for name in LOGS:
        with (STATE / f"{name}.log").open("rb") as stream:
            counts[name] = count_matches(stream.read(), markers, gateway_digests)
    return {
        "status": "fail" if any(counts.values()) else "pass",
        "matches_by_service": counts,
        "scope": "Synthetic accession, patient and encounter identifiers, native and encoded wire examples, configured secrets, issued gateway-token digests, headers, cookies and JWT patterns.",
    }


if __name__ == "__main__":
    try:
        result = run()
    except Exception as exc:
        result = {"status": "fail", "error": type(exc).__name__}
    result["checked_at"] = datetime.now(UTC).isoformat()
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    sys.exit(int(result["status"] != "pass"))
