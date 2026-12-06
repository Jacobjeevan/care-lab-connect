const labels: Record<string, string> = {
  draft: "Draft",
  simulated: "Simulator verified",
  bench_verified: "Bench verified",
  results: "Results only",
  query: "Barcode query",
  push: "Order delivery",
  available: "Available",
  claimed: "Claimed by gateway",
  delivery_pending: "Awaiting delivery",
  unknown: "Outcome unknown",
  sent_unknown: "Outcome unknown",
  acknowledged: "Instrument accepted",
  pending: "Awaiting processing",
  received: "Receipt recorded",
  processed: "Processed",
  posted: "Preliminary results posted",
  reconciliation: "Needs reconciliation",
  reconciled: "Reconciled",
};

export function label(value: string) {
  return (
    labels[value] ??
    value.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase())
  );
}

export function oldest(values: (string | null)[]): string | null {
  const valid = values.filter(
    (v): v is string => !!v && Number.isFinite(Date.parse(v)),
  );
  return valid.sort((a, b) => Date.parse(a) - Date.parse(b))[0] ?? null;
}

export function elapsed(stamp: string | null, now = Date.now()): string {
  if (!stamp) return "—";
  const minutes = Math.floor((now - Date.parse(stamp)) / 60_000);
  if (!Number.isFinite(minutes)) return "—";
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} hr`;
  return `${Math.floor(minutes / 1440)} d`;
}

export function time(value: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  return new Date(value).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
