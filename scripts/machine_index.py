"""Refresh the shipped profile tables in docs/machines.md from the release manifests."""

import argparse
import json
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEGIN = "<!-- BEGIN PROFILE INDEX -->"
END = "<!-- END PROFILE INDEX -->"
TRANSPORT_NAMES = {
    "tcp-mllp": "MLLP/TCP",
    "serial-astm": "ASTM serial",
    "tcp-astm": "ASTM/TCP",
}
DIRECTION_NAMES = {"query": "Barcode query", "push": "Order push"}


def literal(value):
    return "<code>" + escape(value).replace("|", "&#124;") + "</code>"


def table(headings, rows):
    return "\n".join(
        "| " + " | ".join(row) + " |"
        for row in [headings, ["---"] * len(headings), *rows]
    )


def profile_tables(directory):
    schema = json.loads((directory / "profile.schema.json").read_text())
    profile_id = re.compile(schema["properties"]["id"]["pattern"])
    directions = schema["properties"]["capabilities"]["required"]
    codings = json.loads((directory / "reference-clinical-codings.json").read_text())
    machines, assays = [], []
    for path in sorted(directory.glob("*.json")):
        if not profile_id.fullmatch(path.stem):
            continue
        profile = json.loads(path.read_text())
        if profile["id"] != path.stem or not path.stem.endswith(
            f"-v{profile['revision']}"
        ):
            raise ValueError(f"Profile filename and declared revision disagree: {path}")
        model = escape(profile["model"]).replace("|", "&#124;")
        link = f"[{model}](../profiles/{path.name})"
        transport = profile["transport"]
        row = [
            f"{link}<br>{literal(profile['firmware'])}",
            TRANSPORT_NAMES.get(transport, transport),
        ]
        for direction in directions:
            capability = profile["capabilities"][direction]
            row.append(
                capability["evidence"].capitalize() if capability["supported"] else "No"
            )
        machines.append(row)
        for assay in profile["assays"]:
            coding = codings.get(path.stem, {}).get(assay["code"], {})
            loinc = (
                coding.get("code")
                if coding.get("system") == "http://loinc.org"
                else None
            )
            assays.append(
                [
                    literal(path.stem),
                    literal(assay["code"]),
                    literal(assay["specimen"]),
                    literal(assay["unit"]) if assay["unit"] else "none (text)",
                    literal(loinc) if loinc else "—",
                ]
            )
    if not machines:
        raise ValueError(f"No revisioned profile manifests found in {directory}")
    return "\n\n".join(
        [
            table(
                [
                    "Model and firmware",
                    "Connection",
                    *(DIRECTION_NAMES.get(d, d.capitalize()) for d in directions),
                ],
                machines,
            ),
            table(
                [
                    "Profile",
                    "Instrument assay",
                    "Specimen",
                    "Unit (UCUM)",
                    "Reference LOINC",
                ],
                assays,
            ),
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Report stale tables without writing."
    )
    args = parser.parse_args()
    path = ROOT / "docs/machines.md"
    document = path.read_bytes().decode("utf-8")
    before, _, rest = document.partition(BEGIN)
    _, closing, after = rest.partition(END)
    if document.count(BEGIN) != 1 or document.count(END) != 1 or not closing:
        parser.exit(
            1, f"{path} must contain one ordered pair of profile index markers.\n"
        )
    tables = profile_tables(ROOT / "profiles")
    expected = f"{before}{BEGIN}\n\n{tables}\n\n{END}{after}"
    if document != expected:
        if args.check:
            parser.exit(
                1, "Machine index is stale. Run python scripts/machine_index.py.\n"
            )
        path.write_bytes(expected.encode("utf-8"))


if __name__ == "__main__":
    main()
