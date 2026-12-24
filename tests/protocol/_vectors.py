import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    data = json.loads((HERE / "vectors" / f"{name}.json").read_text())
    return {k: v.encode("latin-1") for k, v in data.items() if k != "provenance"}


def analytes(run):
    return {a["code"]: a for a in run["analytes"]}


QUALITATIVE = "qualitative-astm-tcp-v1"


def qualitative_profile():
    """Serve a synthetic ASTM-over-TCP profile with unitless (text) assays as QUALITATIVE."""
    from unittest import mock

    from labconnect.protocol import catalog

    real = catalog._load
    profile = catalog.get_profile("chem-astm-v1")
    profile.update(id=QUALITATIVE, transport="tcp-astm", device_roles=["tcp-client"])
    profile["assays"] += [
        dict(code=c, unit="", specimen="SPT", flags=["N"], source_codes=[c])
        for c in ("MTB", "MTB_TRACE", "RIF")
    ]
    return mock.patch.object(
        catalog, "_load", lambda p: profile if p == QUALITATIVE else real(p)
    )
