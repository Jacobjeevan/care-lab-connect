"""Mock ADX-HEME-340: dials the LIS like the real analyzer and sends a CBC result.

Replays the field capture from 2026-12-07 (tests/protocol/vectors/adx-heme-340.json)
with a fresh sample number, message id and time. Stdlib only, so it runs on the host,
in a VM or in a container.

    python3 simulators/mock_adx340.py                         # 127.0.0.1:2575, one result
    python3 simulators/mock_adx340.py --host 192.168.0.50 --sample 2001 --count 3
    python3 simulators/mock_adx340.py --source 127.0.0.2      # dial from another IP
"""

import argparse
import json
import socket
import time
from datetime import datetime
from pathlib import Path

VECTORS = (
    Path(__file__).resolve().parent.parent / "tests/protocol/vectors/adx-heme-340.json"
)


def message(sample, msg_id, now):
    segs = json.loads(VECTORS.read_text())["field"].strip("\x0b\x1c\r").split("\r")
    stamp = now.strftime("%Y%m%d%H%M%S")
    out = []
    for seg in segs:
        f = seg.split("|")
        if f[0] == "MSH":
            f[6], f[9] = stamp, str(msg_id)
        elif f[0] == "OBR":
            f[3], f[7] = (
                f"{sample} ",
                stamp,
            )  # the real analyzer pads OBR-3 with a space
        out.append("|".join(f))
    return b"\x0b" + ("\r".join(out) + "\r").encode() + b"\x1c\r"


def send(host, port, frame, source=None, timeout=10):
    with socket.create_connection(
        (host, port), timeout, (source, 0) if source else None
    ) as s:
        print(f"connected {s.getsockname()[0]} -> {host}:{port}")
        s.sendall(frame)
        reply = b""
        while not reply.endswith(b"\x1c\r"):
            block = s.recv(4096)
            if not block:
                raise ConnectionError("LIS closed the connection without an ACK")
            reply += block
    msa = next(
        (x for x in reply.decode(errors="replace").split("\r") if x.startswith("MSA")),
        "",
    )
    return msa


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--host", default="127.0.0.1", help="LIS / gateway address")
    p.add_argument("--port", type=int, default=2575)
    p.add_argument(
        "--sample", type=int, default=1041, help="first sample number (OBR-3)"
    )
    p.add_argument(
        "--count", type=int, default=1, help="results to send, sample number +1 each"
    )
    p.add_argument(
        "--interval", type=float, default=2.0, help="seconds between results"
    )
    p.add_argument("--source", help="local IP to dial from (test the wrong-IP refusal)")
    a = p.parse_args()
    for i in range(a.count):
        if i:
            time.sleep(a.interval)
        try:
            msa = send(
                a.host, a.port, message(a.sample + i, i + 1, datetime.now()), a.source
            )
        except OSError as e:
            raise SystemExit(
                f"sample {a.sample + i}: not delivered ({e}). Check the console's Connection panel."
            )
        print(f"sample {a.sample + i}: {msa or 'reply had no MSA'}")


if __name__ == "__main__":
    main()
