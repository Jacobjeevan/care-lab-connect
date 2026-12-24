"""ADX-AUTOCHEM-200 on the HL7 v2.3.1 base (E-LAB ES-480/380/200 manual): the sample kind
is in MSH-16, and QC/calibration values are in the OBR, not in OBX."""

import re

from ..catalog import ProtocolError
from ..common import analyte, run
from . import register
from .hl7_231 import HL7v231, _field, _header, _message_id, _model, _records, _tested

# MSH-16 on the AutoChem (E-LAB manual): 0 sample, 1 calibration, 2 QC.
KINDS = {"0": "P", "1": "C", "2": "Q"}


@register
class ADXAutoChem200(HL7v231):
    name = "adx-autochem-200"

    def role(self, msh, role):
        head = msh + [""] * 16  # MSH-n is split index n-1
        if head[15] not in KINDS:
            raise ProtocolError("unsupported_header")
        return KINDS[head[15]]

    def parse_result(self, cfg, wire):
        rows = _records(wire)
        msg, role = _header(rows[0], "ORU^R01")
        role = self.role(rows[0], role)
        if role == "P":
            return super().parse_result(cfg, wire)
        # QC and calibration carry no OBX: one value per level in OBR-20 (QC) or OBR-18 (STD response).
        _, codes, _ = _model(cfg)
        obr = rows[self.result_obrs(rows, role)[0]] + [""] * 21
        tested = _tested(obr)
        test = _field(obr, 2)
        code = (
            codes.get(test.upper()) or "TEST_" + re.sub(r"[^A-Za-z0-9]", "_", test)[:80]
        )
        analytes = [
            analyte(f"{code}_{i}", v.strip(), "", "", "", "F", tested, "NM")
            for i, v in enumerate(obr[20 if role == "Q" else 18].split("^"), 1)
        ]
        kind = "QC" if role == "Q" else "CAL"
        run_id = f"{kind}-{test}:{tested}" if tested else f"{kind}-{test}"
        return run(
            _message_id(msg, rows[0]),
            run_id,
            f"{kind}-{test}",
            "QC",
            role,
            analytes,
            "",
        )
