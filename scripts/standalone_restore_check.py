"""Restore the private standalone demo database, verify custody and read back posted CARE links."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import django
import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".standalone-demo"
OUTPUT = ROOT / "evidence/standalone-restore-check.json"


class EvidenceError(Exception):
    """A safe, static explanation of a failed drill assertion."""


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def inspect_database(connection):
    # Hash row representations inside PostgreSQL. Clinical values and session data
    # never leave the database as part of the evidence report.
    tables = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    fingerprints = {}
    for (name,) in tables:
        digest = hashlib.sha256()
        count = 0
        statement = sql.SQL(
            "SELECT sha256(convert_to(to_jsonb(t)::text, 'UTF8')) FROM {} t ORDER BY 1"
        ).format(sql.Identifier("public", name))
        with connection.cursor(name="fingerprint") as cursor:
            cursor.execute(statement)
            for (row_hash,) in cursor:
                digest.update(bytes(row_hash))
                count += 1
        fingerprints[name] = (count, digest.digest())

    total, corrupt = connection.execute(
        "SELECT count(*), count(*) FILTER (WHERE digest <> encode(sha256(wire), 'hex')) "
        "FROM standalone_receipt"
    ).fetchone()
    require(
        total > 0 and corrupt == 0, "Missing custody samples or receipt hash mismatch."
    )
    posted = connection.execute(
        "SELECT a.patient_id, a.report_id, a.observation_id, w.service_request_id, "
        "m.definition_id, g.facility_id, "
        "(r.device_id = p.device_id AND w.device_id = p.device_id AND m.device_id = p.device_id "
        "AND v.id IS NOT NULL AND m.direction='result' AND m.source_code=a.code "
        "AND m.definition_id::text=a.expected->>'definition_id') AS intact "
        "FROM standalone_sourceanalyte a "
        "LEFT JOIN standalone_parsedrun p ON p.id=a.run_id "
        "LEFT JOIN standalone_receipt r ON r.id=a.receipt_id "
        "LEFT JOIN standalone_mapping m ON m.id=a.mapping_id "
        "LEFT JOIN standalone_assignment w ON w.id=a.assignment_id "
        "LEFT JOIN standalone_assignmentrevision v ON v.assignment_id=w.id AND v.revision=a.revision "
        "LEFT JOIN standalone_device d ON d.id=p.device_id "
        "LEFT JOIN standalone_gateway g ON g.id=d.gateway_id "
        "WHERE a.disposition='posted' ORDER BY a.id"
    ).fetchall()
    require(
        posted and all(all(row) for row in posted),
        "Missing or broken posted-analyte source links.",
    )
    return fingerprints, total, [row[:-1] for row in posted]


def verify_reports(posted):
    from standalone.care_api import client

    care = client()
    reports = {}
    for patient, report, observation, order, definition, facility in posted:
        key = (patient, report)
        if key not in reports:
            authority = care.order(order)
            require(
                authority
                and ((authority.get("encounter") or {}).get("patient") or {}).get("id")
                == str(patient),
                "Restored clinical order is outside its configured patient or CARE facility.",
            )
            reports[key] = care.report(patient, report)
        record = reports[key] or {}
        encounter = record.get("encounter") or {}
        candidates = [
            o for o in record.get("observations", []) if o.get("id") == str(observation)
        ]
        require(
            record.get("id") == str(report)
            and (encounter.get("patient") or {}).get("id") == str(patient)
            and str(facility) == care.facility
            and (record.get("service_request") or {}).get("id") == str(order)
            and len(candidates) == 1
            and (candidates[0].get("observation_definition") or {}).get("id")
            == str(definition),
            "Restored source link does not resolve to its stock CARE observation.",
        )
    return len(reports)


def run():
    require(
        os.environ.get("LABCONNECT_DEMO") == "true"
        and os.environ.get("DJANGO_SETTINGS_MODULE") == "lc_server.settings"
        and Path(os.environ.get("LC_STATE", "")).resolve() == STATE
        and os.environ.get("CARE_API_URL")
        in {"http://127.0.0.1:19081", "http://127.0.0.1:9000"},
        "Load the standalone demo environment and run app_env before this drill.",
    )
    sys.path.insert(0, str(ROOT))
    django.setup()
    credentials = {
        "host": "127.0.0.1",
        "port": 55440,
        "user": "labconnect",
        "password": (STATE / "app-db").read_text().strip(),
    }
    project = "lcsa" + hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:12]
    container = subprocess.check_output(
        [
            "docker",
            "ps",
            "-q",
            "--filter",
            "label=com.docker.compose.project=" + project,
            "--filter",
            "label=com.docker.compose.service=appdb",
        ],
        stderr=subprocess.DEVNULL,
        text=True,
    ).strip()
    require(
        re.fullmatch(r"[0-9a-f]{12,64}", container),
        "Unable to identify the isolated demo app database.",
    )
    command = ["docker", "exec", "-i", container]
    target = "lc_recovery_check_" + uuid.uuid4().hex
    with psycopg.connect(dbname="postgres", autocommit=True, **credentials) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
        try:
            with (
                psycopg.connect(dbname="labconnect", **credentials) as source,
                tempfile.TemporaryFile(dir=STATE) as archive,
            ):
                source.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                )
                # pg_dump reads the same snapshot as our source verification even
                # when the real worker updates telemetry, leases or receipt status.
                snapshot = source.execute("SELECT pg_export_snapshot()").fetchone()[0]
                subprocess.run(
                    [
                        *command,
                        "pg_dump",
                        "-U",
                        "labconnect",
                        "-Fc",
                        "--snapshot",
                        snapshot,
                        "labconnect",
                    ],
                    stdout=archive,
                    stderr=subprocess.DEVNULL,
                    check=True,
                )
                source_data = inspect_database(source)
                archive.seek(0)
                subprocess.run(
                    [
                        *command,
                        "pg_restore",
                        "--exit-on-error",
                        "--single-transaction",
                        "-U",
                        "labconnect",
                        "-d",
                        target,
                    ],
                    stdin=archive,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=True,
                )
            with psycopg.connect(dbname=target, **credentials) as restored:
                restored.execute("SET TRANSACTION READ ONLY")
                restored_data = inspect_database(restored)
            require(
                source_data == restored_data,
                "Restored private database evidence differs from the source snapshot.",
            )
            fingerprints, receipts, posted = restored_data
            reports = verify_reports(posted)
            return {
                "status": "pass",
                "private_tables_compared": len(fingerprints),
                "verified_receipt_hashes": receipts,
                "verified_source_to_care_observation_links": len(posted),
                "verified_stock_care_reports": reports,
            }
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target)))


if __name__ == "__main__":
    try:
        result = run()
    except Exception as exc:
        # Database driver, native tool or REST exception details can contain record
        # identifiers. Emit only our own static check failures or the error class.
        result = {
            "status": "fail",
            "check": str(exc) if isinstance(exc, EvidenceError) else type(exc).__name__,
        }
    result["checked_at"] = datetime.now(UTC).isoformat()
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    sys.exit(int(result["status"] != "pass"))
