"""ADX HL7 v2.3.1 family over MLLP (ADX-HEME-340, ADX-AUTOCHEM-200), per the vendor HL7 interface manuals.

Shared by the family: MLLP framing, MSH checks, OBX parsing and the ORM^O01/ORR^O02
worklist. A new model in the family is a profile only.
"""

import re
from datetime import datetime, timedelta, timezone

from ..catalog import ProtocolError
from ..common import MAX_WIRE, NUMBER, analyte, identifier, run, work_items
from . import Driver, register

CONFIG_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "description": "ADX HL7 v2.3.1 family: where this model puts the sample ID, which OBX are not results, and how it asks for work.",
    "properties": {
        "sample_field": {"enum": ["OBR-2", "OBR-3"]},
        "specimen": {"type": "string", "minLength": 1},
        "specimen_field": {"const": "OBR-15"},
        "specimens": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": {"type": "string", "minLength": 1},
        },
        "kind_field": {"const": "MSH-16"},
        "not_results": {"type": "string", "minLength": 1, "format": "regex"},
        "worklist": {"enum": ["none", "orm-o01"]},
        "order_item": {"type": "string", "minLength": 1},
    },
    "required": ["sample_field", "not_results", "worklist"],
    "oneOf": [
        {"required": ["specimen"], "not": {"required": ["specimen_field"]}},
        {
            "required": ["specimen_field", "specimens"],
            "not": {"required": ["specimen"]},
        },
    ],
    "allOf": [
        {
            "if": {"properties": {"worklist": {"const": "orm-o01"}}},
            "then": {"required": ["order_item"]},
        }
    ],
}


# Per model, in the profile's "driver_config" block
# and each assay's source_codes: where the sample ID is, which OBX are not results, and
# the names or codes each assay arrives under (plain "Lymph#" or coded "731-0^LYM#^LN").
def _adx_model(cfg):
    codes = {
        alias.upper().replace(" ", ""): a["code"]
        for a in cfg["assays"]
        for alias in a["source_codes"]
    }
    return cfg["driver_config"], codes, re.compile(cfg["driver_config"]["not_results"])


def _adx_records(wire):
    if (
        not isinstance(wire, bytes)
        or len(wire) > MAX_WIRE
        or not wire.startswith(b"\x0b")
        or not wire.endswith(b"\x1c\r")
    ):
        raise ProtocolError("invalid_mllp")
    try:
        # MSH-18 UNICODE means UTF-8; the last segment's CR before FS is optional in practice.
        text = wire[1:-2].decode("utf-8").removesuffix("\r")
    except UnicodeDecodeError as exc:
        raise ProtocolError("invalid_record_encoding") from exc
    if re.search(r"[\x00-\x0c\x0e-\x1f\x7f]", text):
        raise ProtocolError("invalid_record_encoding")
    return [line.split("|") for line in text.split("\r")]


def _adx_header(row, kind):
    if (
        len(row) < 12
        or row[:2] != ["MSH", "^~\\&"]
        or row[8] != kind
        or row[10] not in {"P", "Q"}
        or row[11] != "2.3.1"
    ):
        raise ProtocolError("unsupported_header")
    return identifier(row[9]), row[10]


def _field(row, index):
    return row[index].split("^")[0].strip() if len(row) > index else ""


def _adxanalyte(row, time, codes):
    row = row + [""] * (15 - len(row))
    key = _field(row, 3).upper().replace(" ", "")
    # shortcut: unknown names are made identifier-safe for review; add them to the profile's source_codes once seen on a bench.
    code = (
        codes.get(key)
        or re.sub(
            r"[^A-Za-z0-9_.:/-]", "_", key.replace("#", "_N").replace("%", "_PER")
        )[:96]
    )
    raw = row[5]
    kind = "NM" if raw == "" or NUMBER.fullmatch(raw) else "ST"
    # Unit spelling only, no value change: UCUM writes 10*9/L, and 1 um^3 is exactly 1 fL.
    unit = re.sub(r"^10\^([0-9]+)/", r"10*\1/", row[6].strip())
    unit = "fL" if unit in {"um^3", "um3"} else unit
    # UCUM is case-sensitive: the AutoChem writes deciliter as "dl", UCUM as "dL".
    unit = re.sub(r"/dl$", "/dL", unit)
    obx_time = row[14] or time
    return analyte(code, raw, unit, row[7], row[8], row[11], obx_time, kind)


# MSH-16 on chemistry models (E-LAB manual): 0 sample, 1 calibration, 2 QC.
KINDS = {"0": "P", "1": "C", "2": "Q"}


def _adx_specimen(hl7, obr):
    if "specimen" in hl7:
        return hl7["specimen"]
    name = obr[15].strip().casefold()
    found = [v for k, v in hl7["specimens"].items() if k.casefold() == name]
    if not found:
        raise ProtocolError("unmapped_specimen")
    return found[0]


def _adx_setpoints(obr, codes, role, tested):
    # QC and calibration carry no OBX: one value per level in OBR-20 (QC) or OBR-18 (STD response).
    test = _field(obr, 2)
    code = codes.get(test.upper()) or "TEST_" + re.sub(r"[^A-Za-z0-9]", "_", test)[:80]
    values = obr[20 if role == "Q" else 18].split("^")
    return [
        analyte(f"{code}_{i}", v.strip(), "", "", "", "F", tested, "NM")
        for i, v in enumerate(values, 1)
    ]


def _adx_result(cfg, wire):
    hl7, codes, not_result = _adx_model(cfg)
    rows = _adx_records(wire)
    msg, role = _adx_header(rows[0], "ORU^R01")
    if hl7.get("kind_field") == "MSH-16":
        head = rows[0] + [""] * 16  # MSH-n is split index n-1
        if head[15] not in KINDS:
            raise ProtocolError("unsupported_header")
        role = KINDS[head[15]]
    at = [i for i, r in enumerate(rows) if r[0] == "OBR"]
    if len(at) != 1:
        raise ProtocolError("invalid_oru_layout")
    obr = rows[at[0]] + [""] * 21
    # Short TS forms are legal HL7 but not an exact instant; keep them out of instrument_time.
    tested = obr[7] if re.fullmatch(r"[0-9]{14}", obr[7]) else ""
    if hl7.get("kind_field") and role != "P":
        test = _field(obr, 2)
        analytes = _adx_setpoints(obr, codes, role, tested)
        sent = re.sub(r"[^0-9]", "", rows[0][6])
        kind = "QC" if role == "Q" else "CAL"
        run_id = f"{kind}-{test}:{tested}" if tested else f"{kind}-{test}"
        return run(
            f"{msg}.{sent}" if sent else msg,
            run_id,
            f"{kind}-{test}",
            "QC",
            role,
            analytes,
            "",
        )
    accession = _field(obr, int(hl7["sample_field"].removeprefix("OBR-")))
    analytes = [
        _adxanalyte(r, tested, codes)
        for r in rows[at[0] + 1 :]
        if r[0] == "OBX"
        and len(r) > 3
        and r[2] == "NM"
        and not not_result.search(r[3].upper().replace(" ", ""))
    ]
    run_id = f"{accession}:{tested}" if tested else accession
    # MSH-10 is a small counter that can restart; MSH-7 keeps distinct messages distinct.
    sent = re.sub(r"[^0-9]", "", rows[0][6])
    message_id = f"{msg}.{sent}" if sent else msg
    return run(
        message_id, run_id, accession, _adx_specimen(hl7, obr), role, analytes, ""
    )


def _adx_query(wire):
    rows = _adx_records(wire)
    msg, role = _adx_header(rows[0], "ORM^O01")
    orc = [r for r in rows if r[0] == "ORC"]
    if role != "P" or len(orc) != 1:
        raise ProtocolError("invalid_query_layout")
    accession = _field(orc[0], 3) or _field(orc[0], 2)
    return dict(accession=identifier(accession), query_id=msg, message_id=msg)


def _adx_query_response(cfg, query, work, status):
    msg = identifier(query["message_id"])
    accession = identifier(query["accession"])
    work_items(cfg, work, accession)  # validates scope and assay qualification
    # One panel per tube: ORR carries the tube and the model's order item, not per-assay rows.
    rows = [f"MSA|AA|{msg}"] if status == "ok" else [f"MSA|AE|{msg}"]
    if status == "ok":
        rows += [
            f"ORC|AF|{accession}|{accession}",
            f"OBR|1|{accession}|{accession}|{cfg['driver_config']['order_item']}",
        ]
    time = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime(
        "%Y%m%d%H%M%S"
    )
    header = f"MSH|^~\\&|LIS||||{time}||ORR^O02|{msg}|P|2.3.1||||||UNICODE"
    out = b"\x0b" + "\r".join([header, *rows]).encode("utf-8") + b"\r\x1c\r"
    if len(out) > MAX_WIRE:
        raise ProtocolError("too_many_work_items")
    return out


def _made_up(original, reference):
    """A plausible value from the reference range that is never the original."""
    bounds = [float(n) for n in re.findall(r"[0-9]+(?:\.[0-9]+)?", reference)]
    low, high = bounds if len(bounds) == 2 else (1.0, 3.0)
    for value in (low + high) / 2, low + (high - low) / 4, low + (high - low) * 3 / 4:
        text = f"{value:.2f}".rstrip("0").rstrip(".")
        if not NUMBER.fullmatch(original) or float(original) != float(text):
            return text
    raise ProtocolError("invalid_reference_range")


def _adx_deidentified_copy(cfg, wire, sample_id, control_id, sent):
    if _adx_result(cfg, wire)["sample_kind"] != "patient":
        raise ProtocolError("test_copy_not_patient")
    hl7, _, not_result = _adx_model(cfg)
    rows = _adx_records(wire)
    # Only MSH, an empty PID, the OBR fields the driver reads and result OBX survive.
    msh = rows[0] + [""] * 10
    msh[6], msh[9] = sent, identifier(control_id)
    source = next(r for r in rows if r[0] == "OBR") + [""] * 21
    obr = ["OBR", "1"] + [""] * 14
    obr[int(hl7["sample_field"].removeprefix("OBR-"))] = identifier(sample_id)
    obr[7] = sent
    if "specimen_field" in hl7:
        obr[15] = source[15]
    results = [
        r + [""] * 12
        for r in rows
        if r[0] == "OBX"
        and len(r) > 3
        and r[2] == "NM"
        and not not_result.search(r[3].upper().replace(" ", ""))
    ]
    obx = [
        [
            "OBX",
            str(n),
            "NM",
            r[3],
            "",
            _made_up(r[5], r[7]),
            r[6],
            r[7],
            "N",
            "",
            "",
            "F",
        ]
        for n, r in enumerate(results, 1)
    ]
    segments = [msh[: len(rows[0])], ["PID", "1"], obr, *obx]
    out = b"\x0b" + "\r".join("|".join(r) for r in segments).encode() + b"\r\x1c\r"
    if _adx_result(cfg, out)["accession"] != sample_id:
        raise ProtocolError("test_copy_mismatch")
    return out


@register
class ADXHL7(Driver):
    name = "adx-hl7-2.3.1"
    config_schema = CONFIG_SCHEMA

    def check_profile(self, cfg):
        super().check_profile(cfg)
        if any(not a.get("source_codes") for a in cfg["assays"]):
            raise ProtocolError("adx_assay_without_source_codes")

    def parse_result(self, cfg, wire):
        return _adx_result(cfg, wire)

    def parse_query(self, cfg, wire):
        if cfg["driver_config"]["worklist"] != "orm-o01":
            raise ProtocolError("query_unsupported")
        return _adx_query(wire)

    def render_query_response(self, cfg, query, work, status):
        return _adx_query_response(cfg, query, work, status)

    def deidentified_copy(self, cfg, wire, sample_id, control_id, sent):
        return _adx_deidentified_copy(cfg, wire, sample_id, control_id, sent)
