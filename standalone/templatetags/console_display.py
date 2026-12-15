"""Formatting shared by the server-rendered laboratory console."""

from datetime import UTC, datetime

from django import template
from django.utils.dateparse import parse_datetime

register = template.Library()

LABELS = {
    "bench_verified": "Verified on a real analyzer",
    "simulated": "Verified with simulator",
    "query": "Analyzer looks up orders by barcode",
    "push": "Orders sent automatically",
    "results": "Results only",
    "claimed": "Picked up by lab PC",
    "delivery_pending": "Waiting to be delivered",
    "unknown": "Outcome unknown",
    "sent_unknown": "Outcome unknown",
    "acknowledged": "Analyzer accepted",
    "pending": "Waiting to be processed",
    "received": "Message received",
    "posted": "Preliminary results sent to CARE",
    "reconciliation": "Needs checking at the bench",
    "active": "Live",
    "needs_activity": "Needs tests checked",
    "commissioning": "Test sample",
    "legacy": "Older setup",
    "revoked": "Revoked",
}


@register.filter
def status_label(value):
    if not value:
        return "—"
    return LABELS.get(value, str(value).replace("_", " ").capitalize())


@register.filter
def status_tone(value):
    if value in {
        "posted",
        "completed",
        "bench_verified",
        "acknowledged",
        "reconciled",
        "active",
    }:
        return "success"
    if value in {
        "unknown",
        "sent_unknown",
        "reconciliation",
        "paused",
        "needs_activity",
        "commissioning",
        "review",
        "withheld",
    }:
        return "warning"
    if value in {"rejected", "revoked"}:
        return "danger"
    if value in {"simulated", "available", "pending", "delivery_pending"}:
        return "info"
    return "neutral"


def timestamp(value):
    if isinstance(value, str):
        try:
            value = parse_datetime(value)
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    return value.astimezone(UTC)


@register.filter
def display_time(value):
    when = timestamp(value)
    return when.strftime("%d %b %Y, %H:%M UTC") if when else "—"


def elapsed(when, now):
    if when is None:
        return "—"
    minutes = int((now - when).total_seconds() // 60)
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 1440:
        return f"{minutes // 60} hr"
    return f"{minutes // 1440} d"
