"""Ensure synthetic source payloads and generated secrets are absent from service logs."""

import json
import os
import re
from pathlib import Path

root = Path(os.environ["LC_ROOT"])
state = Path(os.environ["LC_STATE"])
login = json.loads((state / "operator.json").read_text())
seed = json.loads((state / "seed.json").read_text())
needles = [
    login["password"],
    os.environ["LABCONNECT_DB_PASSWORD"],
    os.environ["DJANGO_SECRET_KEY"],
    "MSH|^~",
    "OBX|1|",
    "H|\\^&",
    "Authorization: Bearer ",
]
needles.extend(item["accession"] for item in seed["orders"].values())
pattern = re.compile(
    rb"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
)
counts = {}
for name in ("api", "worker", "terminology", "ui"):
    log = (state / f"{name}.log").read_bytes()
    counts[name] = sum(1 for sample in needles if sample.encode() in log) + bool(
        pattern.search(log)
    )
result = {
    "checked": list(counts),
    "status": "fail" if any(counts.values()) else "pass",
    "matches_by_service": counts,
    "scope": "Synthetic accessions, configured secrets, JWT pattern and literal protocol segments",
}
(root / "evidence/log-check.json").write_text(json.dumps(result, indent=2) + "\n")
if any(counts.values()):
    raise SystemExit(
        "Sensitive markers in service logs. See evidence/log-check.json for affected service."
    )
