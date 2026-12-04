"""Synthetic bench peers. No imports from the production profile drivers or agent."""

import argparse
import json
import os
import select
import socket
import time

UNITS = {
    "WBC": "10*3/uL",
    "HGB": "g/dL",
    "PLT": "10*3/uL",
    "GLU": "mg/dL",
    "CREA": "mg/dL",
}
CBC = {"WBC": "5.20", "HGB": "14.00", "PLT": "220"}
CHEM = {"GLU": "99.00", "CREA": "1.10"}
ROLE = {"patient": "P", "control": "Q", "calibrator": "C"}
CLOCK = "20260314101500+0530"
TIMEOUT = 5


class ExchangeError(Exception):
    """A peer returned an unexpected response or broke the transport contract."""


def _field(val):
    text = str(val)
    if not text.isascii() or any(
        ord(c) < 32 or ord(c) == 127 or c == "|" for c in text
    ):
        raise ValueError("illegal synthetic data field")
    return text


def _framed(segments):
    return (
        b"\x0b"
        + b"".join(
            ("|".join(_field(s) if s != "" else "" for s in row) + "\r").encode()
            for row in segments
        )
        + b"\x1c\r"
    )


def _frame_read(conn):
    data = bytearray()
    deadline = time.monotonic() + TIMEOUT
    while not data.endswith(b"\x1c\r"):
        timeout = deadline - time.monotonic()
        if timeout <= 0:
            raise TimeoutError("MLLP response missed the simulator deadline")
        conn.settimeout(timeout)
        block = conn.recv(8192)
        if not block:
            raise ExchangeError("connection closed mid-exchange")
        data.extend(block)
        if len(data) > 1048576:
            raise ExchangeError("MLLP message exceeded profile limit")
    if not data.startswith(b"\x0b") or not data.endswith(b"\r\x1c\r"):
        raise ExchangeError("incorrect MLLP envelope")
    return [line.split("|") for line in data[1:-3].decode("ascii").split("\r")]


def _header(kind, message, commit, application):
    return [
        "MSH",
        "^~\\&",
        "CBC",
        "LAB",
        "CARE",
        "LAB",
        CLOCK,
        "",
        kind,
        message,
        "P",
        "2.5.1",
        "",
        "",
        commit,
        application,
    ]


def _exchange(host, port, segments):
    with socket.create_connection((host, port), timeout=TIMEOUT) as conn:
        conn.sendall(_framed(segments))
        return _frame_read(conn)


def _work(rows):
    work = []
    for row in rows:
        if len(row) != 5 or row[0] != "ZWO":
            raise ExchangeError("malformed worklist entry")
        work.append(
            dict(
                work_id=row[1],
                version=int(row[2]),
                order_code=row[3],
                specimen_type=row[4],
            )
        )
    return work


def cbc_query(host, port, accession, query_id="Q1"):
    msg = "M-" + query_id
    rows = _exchange(
        host,
        port,
        [_header("QBP^Q11", msg, "NE", "AL"), ["QPD", "LC-WORK", query_id, accession]],
    )
    if (
        len(rows) < 3
        or rows[0][8] != "RSP^K11"
        or rows[1][:1] != ["MSA"]
        or rows[1][2] != msg
        or rows[2][:2] != ["QAK", query_id]
    ):
        raise ExchangeError("uncorrelated query response")
    status = rows[2][2]
    if status == "AE":
        if rows[1][1] != "AE" or rows[3:] != [["ERR", "", "", "207^UNAVAILABLE"]]:
            raise ExchangeError("invalid unavailable response")
        work = []
    else:
        if status not in {"OK", "NF"} or rows[1][1] != "AA":
            raise ExchangeError("unsupported query acknowledgement")
        work = _work(rows[3:])
        if bool(work) != (status == "OK"):
            raise ExchangeError("worklist disagrees with status")
    return dict(status=status, work=work, message_id=msg)


def _work_echo(work_id, work_version):
    if work_id is None and work_version is None:
        return ""
    if not work_id or type(work_version) is not int or work_version < 1:
        raise ValueError("work_id and positive work_version must be supplied together")
    return f"{work_id}^{work_version}"


def cbc_result(
    host,
    port,
    accession,
    message_id="M1",
    run_id="R1",
    values=None,
    sample_kind="patient",
    status="F",
    work_id=None,
    work_version=None,
):
    segments = [
        _header("ORU^R01", message_id, "AL", "NE"),
        ["SPM", "1", accession, "", "EDTA", "", "", "", "", "", "", ROLE[sample_kind]],
        ["OBR", "1", _work_echo(work_id, work_version), run_id],
    ]
    for n, (code, literal) in enumerate((CBC if values is None else values).items(), 1):
        segments.append(
            [
                "OBX",
                n,
                "NM",
                code,
                "",
                literal,
                UNITS.get(code, "1"),
                "",
                "N",
                "",
                "",
                status,
                "",
                "",
                CLOCK,
            ]
        )
    rows = _exchange(host, port, segments)
    if (
        len(rows) < 2
        or rows[0][8] != "ACK^R01"
        or rows[1][0] != "MSA"
        or rows[1][2] != message_id
    ):
        raise ExchangeError("uncorrelated result acknowledgement")
    if rows[1][1] not in {"CA", "CE", "CR"}:
        raise ExchangeError("expected durable commit acknowledgement")
    return dict(ack=rows[1][1], message_id=message_id)


def receive_push(listener, ack="AA", before_ack=None):
    listener.settimeout(15)
    conn, _ = listener.accept()
    with conn:
        rows = _frame_read(conn)
        if (
            len(rows) < 3
            or rows[0][8] != "OML^O21"
            or rows[0][14:16] != ["NE", "AL"]
            or rows[1][0] != "SPM"
        ):
            raise ExchangeError("invalid push")
        msg, accession = rows[0][9], rows[1][2]
        work = _work(rows[2:])
        if any(f"{r['work_id']}.{r['version']}" != msg for r in work):
            raise ExchangeError("order identity mismatch")
        if before_ack is not None:
            before_ack()
        if ack is not None:
            if ack not in {"AA", "AR", "AE"}:
                raise ValueError("invalid simulator ack")
            conn.sendall(
                _framed([_header("ORL^O22", "A-" + msg, "NE", "NE"), ["MSA", ack, msg]])
            )
    return dict(message_id=msg, work=work, accession=accession)


def _send_block(fd, block):
    for _ in range(4):
        offset = 0
        while offset < len(block):
            offset += os.write(fd, block[offset:])
        if not select.select([fd], [], [], TIMEOUT)[0]:
            continue
        reply = os.read(fd, 1)
        if reply == b"\x06":
            return
        if reply != b"\x15":
            raise ExchangeError("unexpected serial control byte")
    raise ExchangeError("serial block was never acknowledged")


def chem_result(
    fd,
    accession,
    message_id="CM1",
    run_id="CR1",
    values=None,
    sample_kind="patient",
    status="F",
    work_id=None,
    work_version=None,
):
    records = [
        ["H", "\\^&", message_id],
        ["O", "1", accession, run_id, "SERUM", ROLE[sample_kind]],
    ]
    echo = _work_echo(work_id, work_version)
    if echo:
        records[1].append(echo)
    for n, (code, literal) in enumerate(
        (CHEM if values is None else values).items(), 1
    ):
        records.append(
            [
                "R",
                n,
                "^^^" + code,
                literal,
                UNITS.get(code, "1"),
                "",
                "N",
                status,
                CLOCK,
                "NM",
            ]
        )
    records.append(["L", "1", "N"])
    body = "".join(
        "|".join(_field(s) if s != "" else "" for s in record) + "\r"
        for record in records
    ).encode()
    blocks = [body[i : i + 128] for i in range(0, len(body), 128)]
    _send_block(fd, b"\x05")
    for idx, chunk in enumerate(blocks):
        text = (
            str((1 + idx) % 8).encode()
            + chunk
            + (b"\x03" if idx == len(blocks) - 1 else b"\x17")
        )
        checksum = ("%02X" % (sum(text) & 255)).encode()
        _send_block(fd, b"\x02" + text + checksum + b"\r\n")
    os.write(fd, b"\x04")
    return dict(frames_acked=len(blocks))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=["query", "results", "listen-push", "serial-results"]
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=24001)
    parser.add_argument("--accession", default="DEMO-001")
    parser.add_argument("--message-id", default="M1")
    parser.add_argument("--run-id", default="R1")
    parser.add_argument("--query-id", default="Q1")
    parser.add_argument("--tty", help="serial analyzer side of an isolated lab link")
    args = parser.parse_args()
    if args.operation == "query":
        result = cbc_query(args.host, args.port, args.accession, args.query_id)
    elif args.operation == "results":
        result = cbc_result(
            args.host, args.port, args.accession, args.message_id, args.run_id
        )
    elif args.operation == "listen-push":
        with socket.create_server((args.host, args.port)) as listener:
            result = receive_push(listener)
    else:
        if not args.tty:
            parser.error("serial-results requires --tty")
        import termios
        import tty

        fd = os.open(args.tty, os.O_RDWR | os.O_NOCTTY)
        original = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            result = chem_result(fd, args.accession, args.message_id, args.run_id)
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, original)
            os.close(fd)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
