"""Restore a dump of the isolated synthetic database and compare clinical evidence."""

import json
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

import psycopg
from psycopg import sql


def fingerprint(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id::text, digest, encode(sha256(wire),'hex') FROM labconnect_receipt ORDER BY id"
        )
        receipts = cur.fetchall()
        if not receipts or any(digest != measured for _, digest, measured in receipts):
            raise ValueError("Receipt hash verification failed.")
        cur.execute(
            "SELECT s.id, m.id, o.external_id, o.value, r.external_id, r.status, sr.external_id "
            "FROM labconnect_sourceanalyte s JOIN labconnect_mapping m ON m.id=s.mapping_id "
            "JOIN emr_observation o ON o.id=s.observation_id "
            "JOIN emr_diagnosticreport r ON r.id=o.diagnostic_report_id "
            "JOIN emr_servicerequest sr ON sr.id=r.service_request_id ORDER BY s.id"
        )
        results = cur.fetchall()
        if not results:
            raise ValueError("No posted clinical observations in this database.")
        return receipts, results


def check():
    name = "lc_restore_" + uuid.uuid4().hex
    url = os.environ["DATABASE_URL"]
    if os.environ["DJANGO_SETTINGS_MODULE"] != "deploy.demo_settings":
        raise RuntimeError("Restore check requires the synthetic demo")
    with psycopg.connect(url, autocommit=True) as source:
        if source.info.host != "127.0.0.1" or source.info.dbname != "labconnect":
            raise RuntimeError("Expected the isolated demo database.")
        source.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with tempfile.TemporaryFile(dir=os.environ["LC_STATE"]) as archive:
                base = ["docker", "compose", "exec", "-T", "db"]
                subprocess.run(
                    [*base, "pg_dump", "-U", "labconnect", "-Fc", "labconnect"],
                    check=True,
                    stdout=archive,
                )
                archive.seek(0)
                subprocess.run(
                    [
                        *base,
                        "pg_restore",
                        "-U",
                        "labconnect",
                        "--exit-on-error",
                        "--single-transaction",
                        "-d",
                        name,
                    ],
                    check=True,
                    stdin=archive,
                )
            before = fingerprint(source)
            with psycopg.connect(url, dbname=name) as restored:
                if fingerprint(restored) != before:
                    raise ValueError("Restored evidence differs from synthetic source")
            return {
                "status": "pass",
                "verified_receipt_hashes": len(before[0]),
                "verified_observation_mapping_order_links": len(before[1]),
            }
        finally:
            source.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


if __name__ == "__main__":
    result = check()
    (Path(os.environ["LC_ROOT"]) / "evidence/restore-check.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(json.dumps(result))
