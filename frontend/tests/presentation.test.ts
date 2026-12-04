import test from "node:test";
import assert from "node:assert/strict";
import { elapsed, label, oldest } from "../src/presentation.ts";

test("shows custody, processing, instrument acceptance and posting as distinct events", () => {
  assert.equal(
    new Set(
      ["received", "pending", "acknowledged", "posted", "unknown"].map(label),
    ).size,
    5,
  );
  assert.equal(label("unknown"), "Outcome unknown");
});
test("queue age uses oldest dated item across instruments", () => {
  const early = "2025-01-01T00:00:00Z";
  assert.equal(oldest(["invalid", "2026-01-01T00:00:00Z", null, early]), early);
  assert.equal(oldest([null, "invalid"]), null);
  assert.equal(elapsed(null), "—");
  assert.equal(elapsed(early, Date.parse(early) + 12 * 60_000), "12 min");
});
