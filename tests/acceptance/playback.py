"""Print the timestamped instrument and CARE events recorded during live acceptance."""

import argparse
import json
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--file",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "evidence" / "acceptance.json",
    )
    parser.add_argument(
        "--delay", type=float, default=0.4, help="Seconds between recorded events"
    )
    args = parser.parse_args()
    report = json.loads(args.file.read_text())
    if not report.get("trace"):
        raise SystemExit("No recorded events. Run make acceptance first.")
    for event in report["trace"]:
        print(
            event["at"],
            event["operation"],
            json.dumps(
                {k: v for k, v in event.items() if k not in {"at", "operation"}},
                sort_keys=True,
            ),
            flush=True,
        )
        time.sleep(max(0, args.delay))


if __name__ == "__main__":
    main()
