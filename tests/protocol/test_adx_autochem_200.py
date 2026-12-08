"""ADX-AUTOCHEM-200, draft from the E-LAB chemistry HL7 manual and the site's LIS code table.

No capture yet: units are assumed (mg/dL, U/L ...) and the specimen names in OBR-15 are the
manual's. Replace the vectors with a real capture before marking anything simulated.
"""

import json
import unittest
from pathlib import Path

from labconnect.protocol import ProtocolError, get_profile, parse_query, parse_result

AC = "adx-autochem-200-v1"
HERE = Path(__file__).resolve().parent
V = {
    k: v.encode("utf-8")
    for k, v in json.loads(
        (HERE / "vectors" / "adx-autochem-200.json").read_text()
    ).items()
    if k != "provenance"
}


def analytes(run):
    return {a["code"]: a for a in run["analytes"]}


class AdxAutochem200Tests(unittest.TestCase):
    def test_sample_result(self):
        run = parse_result(AC, V["result"])
        self.assertEqual(
            (run["accession"], run["run_id"], run["sample_kind"], run["specimen_type"]),
            ("AC1001", "AC1001:20261208105253", "patient", "SER"),
        )
        self.assertEqual(run["message_id"], "1.20261208110202")
        got = analytes(run)
        self.assertEqual(list(got), ["GLU", "CREA", "ALT"])
        self.assertEqual(
            (got["CREA"]["value"], got["CREA"]["unit"], got["CREA"]["flags"]),
            ("1.42", "mg/dL", "H"),
        )
        # Every result maps to a profile assay with the same unit.
        units = {
            (a["code"], a["specimen"]): a["unit"] for a in get_profile(AC)["assays"]
        }
        for code, a in got.items():
            self.assertEqual(units[(code, run["specimen_type"])], a["unit"])

    def test_lowercase_deciliter_is_ucum(self):
        # Field capture 2026-12-08: the AutoChem sends "mg/dl" and "g/dl".
        wire = V["result"].replace(b"|mg/dL|", b"|mg/dl|")
        self.assertEqual(analytes(parse_result(AC, wire))["CREA"]["unit"], "mg/dL")

    def test_site_code_table(self):
        # The Test Code On LIS table photographed on 2026-12-08: codes 1..27, unique.
        codes = [c for a in get_profile(AC)["assays"] for c in a["source_codes"]]
        self.assertEqual(codes, [str(i) for i in range(1, 28)])

    def test_specimen_is_per_sample(self):
        wb = V["result"].replace(b"| Serum|", b"|Whole Blood|", 1)
        self.assertEqual(parse_result(AC, wb)["specimen_type"], "LP15247-7")
        for name in (b"|Urine|", b"||"):
            with self.subTest(name=name), self.assertRaises(ProtocolError):
                parse_result(AC, V["result"].replace(b"| Serum|", name, 1))

    def test_qc_and_calibration_are_withheld(self):
        qc = parse_result(AC, V["qc"])
        self.assertEqual(qc["sample_kind"], "control")
        self.assertEqual(
            {a["code"]: a["value"] for a in qc["analytes"]},
            {"AST_1": "44.1", "AST_2": "56.3"},
        )
        cal = parse_result(AC, V["calibration"])
        self.assertEqual(cal["sample_kind"], "calibrator")
        self.assertEqual(
            [a["code"] for a in cal["analytes"]], ["ASO_1", "ASO_2", "ASO_3"]
        )

    def test_rejects_malformed(self):
        wire = V["result"]
        for bad in (
            wire[1:],
            wire.replace(b"|2.3.1|", b"|2.5.1|"),
            wire.replace(b"||||0||UNICODE", b"||||7||UNICODE", 1),
            wire.replace(b"OBR|1|", b"OBX|1|"),
            wire.replace(b"GLUCOSE|98.5", b"GLUCOSE|9\x018.5"),
        ):
            with self.subTest(bad=bad[:40]), self.assertRaises(ProtocolError):
                parse_result(AC, bad)

    def test_query_not_handled_by_server(self):
        # The gateway answers QRY^Q02 "not found" itself until DSR^Q03 is built.
        with self.assertRaises(ProtocolError):
            parse_query(AC, V["query"])


if __name__ == "__main__":
    unittest.main()
