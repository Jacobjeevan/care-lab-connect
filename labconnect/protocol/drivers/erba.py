"""Erba Mannheim models on the HL7 v2.3.1 base (H560; the manual also covers H360 and ELITE 580)."""

from ..catalog import ProtocolError
from . import register
from .hl7_231 import HL7v231


@register
class ErbaH560(HL7v231):
    name = "erba-h560"

    def result_obrs(self, rows, role):
        # A sample may add a Manual Count OBR (checked to be the same sample); QC sends
        # one OBR per counting result (X-R: two results and their mean) and keeps the first.
        at = [i for i, r in enumerate(rows) if r[0] == "OBR"]
        if not at:
            raise ProtocolError("invalid_oru_layout")
        return at if role == "P" else at[:1]
