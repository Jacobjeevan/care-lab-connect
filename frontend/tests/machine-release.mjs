// Run after build:standalone. This isolated UI fixture exercises the revoked
// state without revoking the commissioned site used for native acceptance.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, expect } from "@playwright/test";

const dist = fileURLToPath(new URL("../dist-standalone/", import.meta.url));
const origin = "http://127.0.0.1:3999";
const rights = { read: true, approve: true, manage: true, review: true };
const device = {
  id: "machine",
  name: "Retired CBC",
  gateway_id: "gateway",
  profile: "cbc-hl7-v1",
  mode: "query",
  status: "simulated",
  automation: { state: "revoked", mode: "query" },
  activity_revision: 4,
  activities: [
    { id: "a", slug: "cbc", title: "CBC panel" },
    { id: "b", slug: "indices", title: "Indices panel" },
  ],
  capabilities: [],
  queue_depth: 0,
};
const requests = [];
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
});
try {
  const page = await browser.newPage();
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    assert.equal(url.origin, origin);
    const path = url.pathname;
    if (path.startsWith("/assets/"))
      return route.fulfill({ path: join(dist, "assets", basename(path)) });
    if (!path.startsWith("/api/"))
      return route.fulfill({ path: join(dist, "index.html") });
    if (path.endsWith("/auth/session/"))
      return route.fulfill({
        json: {
          authenticated: true,
          csrf_token: "fixture",
          username: "Reviewer",
          tenant: "test",
          facility_id: "facility",
          facility_name: "Synthetic laboratory",
          permissions: rights,
        },
      });
    if (path.endsWith("/dashboard/"))
      return route.fulfill({
        json: {
          activity_setup: true,
          devices: [device],
          gateways: [{ id: "gateway", revoked: true }],
          permissions: rights,
          mappings: [],
          assignments: [],
          exceptions: [],
          receipts: [],
          clinical_links: [],
        },
      });
    requests.push({
      path,
      method: route.request().method(),
      body: route.request().postDataJSON(),
    });
    if (path.endsWith("/activities/preview/"))
      return route.fulfill({
        json: {
          activities: [],
          assays: [],
          blockers: [],
          expected_revision: 4,
          preview_token: "release-preview",
        },
      });
    if (path.endsWith("/devices/machine/activities/")) {
      device.activities = [];
      device.activity_revision++;
      return route.fulfill({
        json: { activities: [], activity_revision: device.activity_revision },
      });
    }
    return route.fulfill({
      status: 404,
      json: { detail: "Unknown fixture route" },
    });
  });
  await page.goto(origin + "/facilities/facility?tab=machine-setup");
  await expect(
    page.getByText("This machine’s gateway is no longer authorized.", {
      exact: false,
    }),
  ).toBeVisible();
  await expect(page.getByLabel("Find CARE activities")).toHaveCount(0);
  const review = page.getByRole("button", {
    name: "Review requirements",
    exact: true,
  });
  const save = page.getByRole("button", {
    name: "Save machine setup",
    exact: true,
  });
  await expect(review).toBeDisabled();
  await page
    .getByRole("button", { name: "Remove CBC panel", exact: true })
    .click();
  await expect(review).toBeDisabled();
  await page
    .getByRole("button", { name: "Remove Indices panel", exact: true })
    .click();
  await review.click();
  await expect(save).toBeDisabled();
  await page.getByRole("checkbox", { name: /Remove all activities/ }).check();
  await save.click();
  await expect(
    page.getByText("Machine setup saved. Automatic routing is on hold.", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(review).toHaveCount(0);
  assert.deepEqual(requests, [
    {
      path: "/api/labconnect/v1/facilities/facility/devices/machine/activities/preview/",
      method: "POST",
      body: { activities: [], overrides: [] },
    },
    {
      path: "/api/labconnect/v1/facilities/facility/devices/machine/activities/",
      method: "POST",
      body: {
        activities: [],
        overrides: [],
        preview_token: "release-preview",
        expected_revision: 4,
      },
    },
  ]);
  console.log(
    "Verified a revoked machine can release all saved activities only after explicit confirmation.",
  );
} finally {
  await browser.close();
}
