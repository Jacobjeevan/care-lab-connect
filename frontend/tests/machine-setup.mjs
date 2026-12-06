// Exercise an unchanged real binding. Fixture provisioning owns commissioning
// and downstream clinical posting. This journey never reroutes the live bench.
import assert from "node:assert/strict";
import { expect } from "@playwright/test";

export async function verifyMachineSetup(page, seed, shot) {
  const fixture = seed.setup_devices.cbc;
  const machineSelector = page.getByLabel("Machine", { exact: true });
  const search = page.getByLabel("Find CARE activities", { exact: true });
  const review = page.getByRole("button", {
    name: "Review requirements",
    exact: true,
  });
  const save = page.getByRole("button", {
    name: "Save machine setup",
    exact: true,
  });
  const machineApi = "/devices/" + fixture.id + "/activities/";
  const fromMachine = (suffix) => (res) =>
    res.request().method() === "POST" &&
    new URL(res.url()).pathname.endsWith(machineApi + suffix);

  await page.getByRole("tab", { name: "Bench overview", exact: true }).click();
  const overview = page.getByRole("region", { name: "Automatic operation" });
  await expect(
    overview.getByRole("columnheader", { name: "Last complete CARE sync" }),
  ).toBeVisible();
  await overview.getByRole("button", { name: "Configure a machine" }).click();
  await machineSelector.selectOption(fixture.id);
  const activityName = "Synthetic CBC panel";
  await search.fill(activityName);
  const activity = page.getByRole("checkbox", {
    name: new RegExp(
      "^" + activityName + " " + fixture.activity_slug + "(?: · v|$)",
    ),
  });
  await expect(activity).toBeChecked();
  await activity.uncheck();
  await review.click();
  const detach = page.getByRole("checkbox", { name: /Remove all activities/ });
  await expect(detach).toBeVisible();
  await expect(save).toBeDisabled();
  await activity.check();
  await expect(detach).toHaveCount(0);
  await shot("machine-selected");
  const previewResponse = page.waitForResponse(fromMachine("preview/"));
  await review.click();
  const response = await previewResponse;
  assert.equal(response.status(), 200);
  const preview = await response.json();
  assert.deepEqual(preview.blockers, []);
  assert.deepEqual(
    preview.activities.map((a) => a.id),
    [fixture.activity_id],
  );
  const requirements = page.getByRole("region", {
    name: "Requirements for " + activityName,
  });
  await expect(
    requirements.getByText("CARE specimen requirements", { exact: true }),
  ).toBeVisible();
  for (const specimen of preview.activities[0].specimens)
    await expect(
      requirements.getByText(specimen.title, { exact: false }).first(),
    ).toContainText(specimen.type);
  assert.ok(preview.activities[0].specimens.length > 0);
  for (const code of ["WBC", "HGB", "PLT"]) {
    const row = preview.activities[0].observations.find(
      (r) => r.id === seed.definitions[code].id,
    );
    assert.ok(row);
    await expect(
      requirements.getByRole("combobox", {
        name: "Instrument assay for " + row.title,
      }),
    ).toHaveValue(code);
  }
  await expect(save).toBeEnabled();
  // Confirming a changed mapping requires a fresh preview. Restore the approved
  // selection before saving so the synthetic bench keeps its original identity.
  const wbc = preview.activities[0].observations.find(
    (r) => r.id === seed.definitions.WBC.id,
  );
  const source = requirements.getByRole("combobox", {
    name: "Instrument assay for " + wbc.title,
  });
  if (wbc.choices.includes("PLT")) {
    await source.selectOption("PLT");
    await expect(save).toBeDisabled();
    const checkConflict = page.waitForResponse(fromMachine("preview/"));
    await page
      .getByRole("button", { name: "Review changes", exact: true })
      .click();
    assert.ok((await (await checkConflict).json()).blockers.length > 0);
    await expect(save).toBeDisabled();
    await source.selectOption("WBC");
    await page
      .getByRole("button", { name: "Review changes", exact: true })
      .click();
    await expect(save).toBeEnabled();
  }
  await requirements.scrollIntoViewIfNeeded();
  await shot("machine-requirements");
  const approved = page.waitForResponse(fromMachine(""));
  await save.click();
  const approval = await approved;
  assert.equal(approval.status(), 200);
  const sent = approval.request().postDataJSON();
  assert.equal(sent.expected_revision, preview.expected_revision);
  assert.ok(sent.preview_token);
  assert.deepEqual(sent.activities, [
    { id: fixture.activity_id, slug: fixture.activity_slug },
  ]);
  await expect(
    page.getByText("Machine setup saved.", { exact: true }),
  ).toBeVisible();
  await shot("machine-saved");
  await page.reload();
  await machineSelector.selectOption(fixture.id);
  await search.fill(activityName);
  await expect(activity).toBeChecked();
  await expect(
    page.getByText("Saved activities", { exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Bench overview", exact: true }).click();
  await expect(
    overview.getByRole("row").filter({ hasText: activityName }).first(),
  ).toBeVisible();
  await shot("automatic-operation");
}
