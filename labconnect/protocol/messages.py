"""Clinical and worklist semantics for the two OHC synthetic reference drivers."""

import re
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

from .catalog import ProtocolError, get_profile

_MAX = 1024 * 1024
_ID = re.compile(r"[a-zA-Z0-9_.:/-]{1,96}\Z")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\Z")
_ROLES = {"P": "patient", "Q": "control", "C": "calibrator"}


def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ProtocolError("invalid_identifier")
    return value


def _records(data):
    if not data.endswith(b"\r") or not re.fullmatch(rb"[ -~\r]+", data):
        raise ProtocolError("invalid_record_encoding")
    return [line.split("|") for line in data[:-1].decode("ascii").split("\r")]


def _mllp(wire):
    if (
        not isinstance(wire, bytes)
        or len(wire) > _MAX
        or not wire.startswith(b"\x0b")
        or not wire.endswith(b"\x1c\r")
    ):
        raise ProtocolError("invalid_mllp")
    return _records(wire[1:-2])


def _header(row, kind, commit, application):
    if (
        len(row) != 16
        or row[:2] != ["MSH", "^~\\&"]
        or row[8] != kind
        or row[10:12] != ["P", "2.5.1"]
        or row[14:16] != [commit, application]
    ):
        raise ProtocolError("unsupported_header")
    return _id(row[9])


def _timestamp(value):
    if value == "":
        return ""
    if not re.fullmatch(r"[0-9]{14}(?:[+-][0-9]{4})?", value):
        raise ProtocolError("invalid_instrument_time")
    try:
        if len(value) == 14:
            dt = datetime.strptime(value, "%Y%m%d%H%M%S").replace(
                tzinfo=timezone(timedelta(hours=5, minutes=30))
            )
        else:
            dt = datetime.strptime(value, "%Y%m%d%H%M%S%z")
    except ValueError as exc:
        raise ProtocolError("invalid_instrument_time") from exc
    return dt.isoformat()


def _analyte(code, raw, unit, interval, flags, status, time, kind):
    if status not in {"P", "F", "C"} or kind not in {"NM", "SN", "ST", "CWE"}:
        raise ProtocolError("unsupported_value_or_status")
    if "\\" in "".join((raw, unit, interval, flags)) or "~" in raw:
        raise ProtocolError("unsupported_escape_or_repetition")
    if len(raw) > 512:
        raise ProtocolError("value_too_long")
    comp = ""
    value = raw
    typ = {"NM": "numeric", "SN": "numeric", "ST": "text", "CWE": "coded"}[kind]
    if raw == "":
        typ = "missing"
    elif typ == "numeric":
        if kind == "SN":
            parts = raw.split("^")
            if len(parts) != 2 or parts[0] not in {"<", ">", "<=", ">="}:
                raise ProtocolError("invalid_comparator")
            comp, value = parts
        if not _NUMBER.fullmatch(value) or not Decimal(value).is_finite():
            raise ProtocolError("invalid_decimal")
    return dict(
        code=_id(code),
        value=value,
        raw_value=raw,
        comparator=comp,
        unit=unit,
        reference_range=interval,
        flags=flags,
        status=status,
        instrument_time=_timestamp(time),
        raw_instrument_time=time,
        value_type=typ,
    )


def _run(message_id, run_id, accession, specimen_type, role, analytes, echo):
    if (
        role not in _ROLES
        or not analytes
        or len({a["code"] for a in analytes}) != len(analytes)
    ):
        raise ProtocolError("invalid_run")
    work_id = work_version = None
    if echo:
        pieces = echo.split("^")
        if len(pieces) != 2 or not re.fullmatch(r"[1-9][0-9]{0,8}", pieces[1]):
            raise ProtocolError("invalid_work_reference")
        work_id, work_version = _id(pieces[0]), int(pieces[1])
    return dict(
        work_id=work_id,
        work_version=work_version,
        message_id=_id(message_id),
        run_id=_id(run_id),
        accession=_id(accession),
        specimen_type=_id(specimen_type),
        sample_kind=_ROLES[role],
        analytes=analytes,
    )


def _hl7_result(wire):
    rows = _mllp(wire)
    if (
        len(rows) < 4
        or rows[1][0] != "SPM"
        or len(rows[1]) != 12
        or rows[2][0] != "OBR"
        or len(rows[2]) != 4
    ):
        raise ProtocolError("invalid_oru_layout")
    msg = _header(rows[0], "ORU^R01", "AL", "NE")
    analytes = []
    for index, r in enumerate(rows[3:], 1):
        if len(r) != 15 or r[:2] != ["OBX", str(index)]:
            raise ProtocolError("invalid_obx")
        analytes.append(_analyte(r[3], r[5], r[6], r[7], r[8], r[11], r[14], r[2]))
    return _run(
        msg, rows[2][3], rows[1][2], rows[1][4], rows[1][11], analytes, rows[2][2]
    )


def _astm_payload(wire):
    if (
        not isinstance(wire, bytes)
        or len(wire) > _MAX
        or not wire.startswith(b"\x05")
        or not wire.endswith(b"\x04")
    ):
        raise ProtocolError("incomplete_astm_session")
    pos, expected = 1, 1
    chunks = []
    previous = b""
    complete = False
    while pos < len(wire) - 1:
        m = _ASTM.match(wire, pos)
        if not m:
            raise ProtocolError("invalid_astm_frame")
        pos = m.end()
        seq, chunk, term, check = m.groups()
        if sum(seq + chunk + term) % 256 != int(check, 16):
            raise ProtocolError("invalid_astm_checksum")
        if previous == m[0]:
            continue
        if complete or int(seq) != expected:
            raise ProtocolError("astm_frame_sequence")
        previous = m[0]
        expected = (expected + 1) % 8
        chunks.append(chunk)
        complete = term == b"\x03"
    if not complete:
        raise ProtocolError("incomplete_astm_session")
    return b"".join(chunks)


_ASTM = re.compile(rb"\x02([0-7])([ -~\r]{1,240})([\x17\x03])([A-F0-9]{2})\r\n")


def _chem_result(wire):
    rows = _records(_astm_payload(wire))
    if (
        len(rows) < 4
        or len(rows[0]) != 3
        or rows[0][:2] != ["H", "\\^&"]
        or len(rows[1]) not in {6, 7}
        or rows[1][:2] != ["O", "1"]
        or rows[-1] != ["L", "1", "N"]
    ):
        raise ProtocolError("invalid_chem_record_layout")
    analytes = []
    for index, row in enumerate(rows[2:-1], 1):
        if (
            len(row) != 10
            or row[:2] != ["R", str(index)]
            or not row[2].startswith("^^^")
        ):
            raise ProtocolError("invalid_chem_analyte")
        analytes.append(_analyte(row[2][3:], *row[3:]))
    return _run(
        rows[0][2],
        rows[1][3],
        rows[1][2],
        rows[1][4],
        rows[1][5],
        analytes,
        rows[1][6] if len(rows[1]) == 7 else "",
    )


def parse_result(profile, wire):
    driver = get_profile(profile)["driver"]
    return (_hl7_result if driver == "lc-hl7-2.5.1" else _chem_result)(wire)


def parse_query(profile, wire):
    if not get_profile(profile)["capabilities"]["query"]["supported"]:
        raise ProtocolError("query_unsupported")
    rows = _mllp(wire)
    if len(rows) != 2 or len(rows[1]) != 4 or rows[1][:2] != ["QPD", "LC-WORK"]:
        raise ProtocolError("invalid_query_layout")
    message_id = _header(rows[0], "QBP^Q11", "NE", "AL")
    return dict(
        accession=_id(rows[1][3]), query_id=_id(rows[1][2]), message_id=message_id
    )


def _output(kind, control, segments, commit="NE", app="NE"):
    time = datetime.now(UTC).strftime("%Y%m%d%H%M%S+0000")
    header = [
        "MSH",
        "^~\\&",
        "CARE",
        "LAB",
        "CBC",
        "LAB",
        time,
        "",
        kind,
        control,
        "P",
        "2.5.1",
        "",
        "",
        commit,
        app,
    ]
    body = "\r".join("|".join(seg) for seg in [header, *segments]) + "\r"
    out = b"\x0b" + body.encode("ascii") + b"\x1c\r"
    if len(out) > _MAX:
        raise ProtocolError("too_many_work_items")
    return out


def _work_rows(profile, work, accession):
    qualified = {(a["code"], a["specimen"]) for a in profile["assays"]}
    seen = set()
    revisions: dict[str, str] = {}
    rows = []
    for w in work:
        version = w["version"]
        if type(version) is not int or version <= 0 or w["accession"] != accession:
            raise ProtocolError("invalid_assignment_version_or_scope")
        key = (
            _id(str(w["work_id"])),
            str(version),
            _id(w["order_code"]),
            _id(w["specimen_type"]),
        )
        if key in seen or key[2:] not in qualified:
            raise ProtocolError("duplicate_or_unqualified_order")
        if revisions.setdefault(key[0], key[1]) != key[1]:
            raise ProtocolError("mixed_work_revisions")
        seen.add(key)
        rows.append(["ZWO", *key])
    return rows


def render_query_response(profile, query, work, status):
    cfg = get_profile(profile)
    if not cfg["capabilities"]["query"]["supported"] or status not in {
        "ok",
        "empty",
        "unknown",
        "unavailable",
    }:
        raise ProtocolError("invalid_query_response")
    if (status == "ok") != bool(work):
        raise ProtocolError("inconsistent_query_status")
    msg, qid = _id(query["message_id"]), _id(query["query_id"])
    unavailable = status == "unavailable"
    qak = {"ok": "OK", "empty": "NF", "unknown": "NF", "unavailable": "AE"}[status]
    rows = [["MSA", "AE" if unavailable else "AA", msg], ["QAK", qid, qak]]
    if unavailable:
        rows.append(["ERR", "", "", "207^UNAVAILABLE"])
    rows.extend(_work_rows(cfg, work, _id(query["accession"])))
    return _output("RSP^K11", msg, rows)


def render_order(profile, work):
    cfg = get_profile(profile)
    if not cfg["capabilities"]["push"]["supported"] or not work:
        raise ProtocolError("push_unsupported_or_empty")
    accession = _id(work[0]["accession"])
    rows = _work_rows(cfg, work, accession)
    if len({(r[1], r[2], r[4]) for r in rows}) != 1:
        raise ProtocolError("push_requires_one_assignment")
    control = f"{rows[0][1]}.{rows[0][2]}"
    return _output(
        "OML^O21", control, [["SPM", "1", accession, "", rows[0][4]], *rows], app="AL"
    )


def parse_ack(profile, wire):
    if not get_profile(profile)["capabilities"]["push"]["supported"]:
        raise ProtocolError("push_unsupported")
    rows = _mllp(wire)
    if (
        len(rows) != 2
        or len(rows[1]) != 3
        or rows[1][0] != "MSA"
        or rows[1][1] not in {"AA", "AE", "AR"}
    ):
        raise ProtocolError("invalid_application_ack")
    _header(rows[0], "ORL^O22", "NE", "NE")
    return dict(message_id=_id(rows[1][2]), code=rows[1][1])
