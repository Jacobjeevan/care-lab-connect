"""Process-death and WAN recovery on the same bound native instruments."""

import socket
import time
from uuid import uuid4

from simulators.reference import CHEM


def _wait(check, description, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.15)
    raise TimeoutError(description)


def verify_recovery(bench):
    run = uuid4().hex[:10]
    tube = bench.order("cbc", f"outage{run}")
    chemistry = bench.order("chem", f"restore{run}")

    def withheld():
        return bench.rows("receipts", device_id=bench.devices["cbc"], status="withheld")

    before = {row["id"] for row in withheld()}
    count = 8
    bench.relay.online.clear()
    try:
        response = bench.query(tube, f"OFF-{run}")
        if response["status"] != "AE" or response["work"]:
            raise AssertionError("Offline query exposed a clinically valid worklist")
        for i in range(count):
            receipt = bench.result(
                tube,
                f"QC-M-{run}-{i}",
                f"QC-R-{run}-{i}",
                values={"WBC": "5.00"},
                sample_kind="control",
            )
            if receipt["ack"] != "CA":
                raise AssertionError("Gateway declined custody during the outage")
        bench.edge.stop(crash=True)
        bench.edge.start()

        def receiver_ready():
            if bench.edge.process.poll() is not None:
                raise RuntimeError("Gateway process exited during offline restart")
            try:
                with socket.create_connection(("127.0.0.1", bench.scan_port), 0.3):
                    return True
            except OSError:
                return False

        _wait(receiver_ready, "Offline instrument receiver did not reopen")
        response = bench.query(tube, f"BOOT-{run}")
        if response["status"] != "AE" or response["work"]:
            raise AssertionError("Restarted gateway presented stale work")
    finally:
        start = time.monotonic()
        bench.relay.online.set()

    def drained():
        held = withheld()
        return sum(row["id"] not in before for row in held) == count

    _wait(drained, "Offline control receipts did not return to standalone custody", 90)
    elapsed = time.monotonic() - start
    serial = bench.serial(chemistry, f"CM-{run}", f"CR-{run}")
    if serial["frames_acked"] < 1:
        raise AssertionError("Retained serial connection did not resume after SIGKILL")
    report = bench.assert_values(chemistry, CHEM)
    if report["status"] != "preliminary":
        raise AssertionError("Post-restart serial result did not reach clinical review")
    return {
        "offline_queries": 2,
        "held_control_receipts": count,
        "recovery_seconds": round(elapsed, 3),
        "receipts_per_second": round(count / elapsed, 2),
        "retained_pty_frames_acked": serial["frames_acked"],
        "post_restart_report_status": report["status"],
    }
