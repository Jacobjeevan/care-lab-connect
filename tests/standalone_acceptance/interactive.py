"""Interactive synthetic instrument cycles using the running standalone verification bench."""

from decimal import Decimal
from uuid import uuid4

from simulators.reference import CBC, CHEM


def _report(bench, tube, expected):
    report = bench.assert_values(tube, expected)
    print(f"CARE DiagnosticReport {report['id']} — {report['status']}")
    for obs in report["observations"]:
        definition = obs["observation_definition"]
        label = definition.get("title") or definition.get("slug") or definition["id"]
        value = obs["value"]
        print(f"  {label}  {Decimal(str(value['value']))} {value['unit']['code']}")
    return {
        "report_status": report["status"],
        "observation_count": len(report["observations"]),
    }


def _cbc(bench, tube, mode, label):
    if mode == "push":
        answer = bench.push(tube)
        if answer["accession"] != tube["accession"]:
            raise AssertionError("Push was addressed to a different tube")
        print("Analyzer accepted the pushed order.")
    else:
        answer = bench.query(tube, f"Q-{label}")
        if answer["status"] != "OK":
            print(f"Reference analyzer returned {answer['status']}. No sample run.")
            return {"worklist_status": answer["status"], "order_codes": []}
    work = answer["work"]
    codes = [row["order_code"] for row in work]
    if sorted(codes) != sorted(CBC):
        raise AssertionError("Native worklist differs from the synthetic CBC panel")
    identities = {(row["work_id"], row["version"]) for row in work}
    if len(identities) != 1:
        raise AssertionError("Expected one ordered synthetic CBC panel")
    work_id, version = identities.pop()
    print("Analyzer worklist:", ", ".join(codes))
    reply = bench.result(
        tube, f"M-{label}", f"R-{label}", work_id=work_id, work_version=version
    )
    if reply["ack"] != "CA":
        raise AssertionError("Gateway declined result custody")
    return {
        "order_codes": codes,
        "result_custody": reply["ack"],
        **_report(bench, tube, CBC),
    }


def run(bench):
    print(
        "Synthetic reference bench. Enter scan, push, chemistry, label, "
        "scan LABEL or quit.",
        flush=True,
    )
    labels: dict[str, dict] = {}
    actions = []
    while True:
        try:
            args = input("lab> ").split()
        except EOFError:
            break
        if not args:
            continue
        if len(args) == 1 and args[0] in labels:
            args = ["scan", args[0]]
        action = args[0].lower()
        if action in {"quit", "exit"}:
            break
        if action not in {"label", "scan", "push", "chemistry"} or (
            len(args) != 1 and (action != "scan" or len(args) != 2)
        ):
            print("Enter scan, push, chemistry, label, scan LABEL or quit.")
            continue
        label = uuid4().hex[:12]
        if len(args) == 2:
            tube = labels.get(args[1])
            if tube is None:
                reply = bench.query({"accession": args[1]}, f"Q-{label}")
                print(
                    "Barcode lookup:",
                    reply["status"],
                    ", ".join(row["order_code"] for row in reply["work"]),
                )
                actions.append(
                    {
                        "action": "lookup",
                        "worklist_status": reply["status"],
                        "worklist_count": len(reply["work"]),
                    }
                )
                continue
        else:
            tube = bench.order("chem" if action == "chemistry" else "cbc", label)
            labels[tube["accession"]] = tube
        print(f"Synthetic tube {tube['accession']}")
        if action == "label":
            print("Scan or enter the printed barcode at the prompt.")
            actions.append({"action": "label"})
            continue
        if action == "chemistry":
            result = bench.serial(tube, f"M-{label}", f"R-{label}")
            if result["frames_acked"] < 1:
                raise AssertionError("Serial result custody was not acknowledged")
            print(f"Chemistry analyzer delivered {result['frames_acked']} ASTM frames.")
            row = {"frames_acked": result["frames_acked"], **_report(bench, tube, CHEM)}
        else:
            row = _cbc(bench, tube, action, label)
        actions.append({"action": action, **row})
    return {"actions": actions}
