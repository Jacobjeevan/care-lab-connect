"""Presentation of the scoped dashboard for the bench overview."""

from collections import Counter

from django.utils import timezone

from labconnect.protocol import ProtocolError, get_profile

from .templatetags.console_display import elapsed, timestamp


def _model(profile):
    try:
        return get_profile(profile)["model"]
    except ProtocolError:
        return profile


def page_context(request, tab, dashboard, api):
    devices = dashboard["devices"]
    names = {str(d["id"]): d["name"] for d in devices}
    gateways = {str(g["id"]): g for g in dashboard["gateways"]}
    issues = []
    held = set()
    for issue in dashboard["exceptions"]:
        if issue["code"] == "clinical_review" and issue["open"]:
            # Held results are reviewed by sample in Clinical review; one row per analyzer.
            if issue["device_id"] in held:
                continue
            held.add(issue["device_id"])
            issue = {
                **issue,
                "detail": "Results are held for a decision. Review them by sample.",
            }
        if issue["open"]:
            detail = issue["detail"]
            issues.append(
                {
                    **issue,
                    "instrument": names.get(str(issue["device_id"]), "Unassigned"),
                    "message": detail.get("message", "")
                    if isinstance(detail, dict)
                    else detail,
                }
            )
    counts = Counter(str(issue["device_id"]) for issue in issues)
    pending_since = [
        stamp for d in devices if (stamp := timestamp(d.get("oldest_pending")))
    ]
    rows = []
    for device in devices:
        connected = device.get("telemetry", {}).get("connected")
        connection_label = {
            True: "Last reported connected",
            False: "Last reported disconnected",
            None: "Analyzer status not reported",
        }[connected]
        rows.append(
            {
                **device,
                "connection_label": connection_label,
                "model": _model(device.get("profile", "")),
                "gateway_seen": gateways.get(str(device["gateway_id"]), {}).get(
                    "last_seen"
                ),
                "open_issues": counts[str(device["id"])],
            }
        )
    return {
        "instruments": rows,
        "pending_count": sum(d["queue_depth"] for d in devices),
        "oldest_pending": elapsed(min(pending_since, default=None), timezone.now()),
        "open_issues": issues,
        "recent_receipts": [
            {**r, "instrument": names.get(str(r["device_id"]), "Unassigned")}
            for r in dashboard["receipts"]
        ],
    }
