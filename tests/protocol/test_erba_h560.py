"""Erba H560, draft from Erba Mannheim's HL7 v2.3.1 LIS protocol (H560/H360/ELITE 580).

No capture yet: the vectors are the manual's own examples.
"""

import unittest

from labconnect.protocol import (
    ProtocolError,
    get_profile,
    parse_query,
    parse_result,
    render_query_response,
)
from tests.protocol._vectors import analytes, load

H560 = "erba-h560-v1"
V = load("erba-h560")


def wire(text):
    return b"\x0b" + text.encode() + b"\r\x1c\r"


class ErbaH560Tests(unittest.TestCase):
    def test_manual_sample_message(self):
        run = parse_result(H560, V["result"])
        self.assertEqual(
            (run["accession"], run["run_id"], run["sample_kind"], run["specimen_type"]),
            ("5", "5:20140918105930", "patient", "LP15247-7"),
        )
        self.assertEqual(
            run["message_id"], "2849dc32654641d2b5c8ae229cf4f061.20140927131905"
        )
        got = analytes(run)
        # Modes, age, alarms, *ALY/*LIC, histogram lines and bitmaps are not results;
        # the trailing Manual Count OBR for the same sample is accepted.
        self.assertNotIn("30525-0", got)
        self.assertFalse(any(c.startswith(("15", "100")) for c in got))
        self.assertEqual((got["WBC"]["value"], got["WBC"]["unit"]), ("5.51", "10*9/L"))
        self.assertEqual(
            got["PCT"]["value"], "0.183"
        )  # sent as 10002, Table 9 says 11003
        self.assertEqual(got["32207-3"]["unit"], "")  # PDW has no unit: left for review

    def test_units_match_profile_except_analyzer_settings(self):
        units = {a["code"]: a["unit"] for a in get_profile(H560)["assays"]}
        got = analytes(parse_result(H560, V["result"]))
        differ = {c for c, a in got.items() if units.get(c) != a["unit"]}
        # The manual's example reports HGB/MCHC in g/L; the profile expects g/dL.
        self.assertEqual(differ, {"HGB", "MCHC", "32207-3"})
        self.assertEqual(set(units) - set(got), {"PLCR", "PLCC"})

    def test_qc_is_control_and_keeps_the_first_counting_result(self):
        run = parse_result(H560, V["qc"])
        self.assertEqual((run["sample_kind"], run["accession"]), ("control", "QCFILE1"))
        self.assertEqual(analytes(run)["WBC"]["value"], "7.12")

    def test_second_obr_for_another_sample_is_refused(self):
        text = V["result"].decode()[1:-3].replace("OBR|2||5|", "OBR|2||6|")
        with self.assertRaisesRegex(ProtocolError, "invalid_oru_layout"):
            parse_result(H560, wire(text))

    def test_unbarcoded_sample_is_refused(self):
        with self.assertRaises(ProtocolError):
            parse_result(H560, V["result"].replace(b"OBR|1||5|", b"OBR|1|||", 1))

    def test_barcode_query(self):
        query = parse_query(H560, V["query"])
        self.assertEqual((query["accession"], query["message_id"]), ("SampleID1", "4"))
        work = [
            dict(
                work_id="w1",
                version=1,
                order_code="WBC",
                specimen_type="LP15247-7",
                accession="SampleID1",
            )
        ]
        rows = render_query_response(H560, query, work, "ok")[1:-3].split(b"\r")
        # Manual 3.3.3: ORC-1 AF, ORC-2 and OBR-2 both the sample ID.
        self.assertEqual(rows[0].split(b"|")[8:12], [b"ORR^O02", b"4", b"P", b"2.3.1"])
        self.assertEqual(rows[1], b"MSA|AA|4")
        self.assertEqual(rows[2].split(b"|")[:3], [b"ORC", b"AF", b"SampleID1"])
        self.assertEqual(
            rows[3].split(b"|")[:5],
            [b"OBR", b"1", b"SampleID1", b"SampleID1", b"01001^Automated Count^99MRC"],
        )
        missing = render_query_response(H560, query, [], "unknown")
        self.assertIn(b"\rMSA|AE|4\r", missing)
