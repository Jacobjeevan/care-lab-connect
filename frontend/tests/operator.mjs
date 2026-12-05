import assert from "node:assert/strict";
import { readFile, writeFile, mkdir, mkdtemp, rm } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { existsSync } from "node:fs";
import { chromium, expect } from "@playwright/test";
const origin = process.env.LAB_UI_URL || "http://127.0.0.1:3000";
if (!["127.0.0.1", "localhost", "[::1]"].includes(new URL(origin).hostname))
  throw new Error("Use a local synthetic demo for browser acceptance");
const record = process.argv.includes("--record");
const frames = record
  ? await mkdtemp(join(tmpdir(), "labconnect-replay-"))
  : null;
let frameCount = 0;
const account = JSON.parse(
  await readFile(
    process.env.LAB_OPERATOR_FILE ||
      new URL("../../.demo/operator.json", import.meta.url),
    "utf8",
  ),
);
const evidence =
  process.env.LAB_UI_EVIDENCE ||
  new URL("../../evidence/frontend-operator.json", import.meta.url);
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  headless: true,
  args: ["--disable-dev-shm-usage"],
});
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
  serviceWorkers: "block",
});
await context.route("**/*", (route) =>
  new URL(route.request().url()).origin === origin ||
  route.request().url().startsWith("data:")
    ? route.continue()
    : route.abort(),
);
const page = await context.newPage();
page.setDefaultTimeout(15000);
const events = [];
const screenshotDirectory = process.env.LAB_UI_SCREENSHOTS;
if (screenshotDirectory) await mkdir(screenshotDirectory, { recursive: true });

async function saveScreenshot(name) {
  if (screenshotDirectory)
    await page.screenshot({
      path: join(screenshotDirectory, name + ".png"),
      animations: "disabled",
    });
}

const tab = (name) =>
  page
    .getByRole("tablist", { name: "Lab Connect sections" })
    .getByRole("tab", { name, exact: true });

async function visitTab(name) {
  const target = tab(name);
  await target.click();
  assert.equal(await target.getAttribute("aria-selected"), "true", name);
  await page.getByRole("tabpanel", { name, exact: true }).waitFor();
}

async function verifyStyleIsolation() {
  const result = await page.evaluate(() => {
    const sheets = Array.from(document.styleSheets).filter(
      (sheet) =>
        sheet.href &&
        new URL(sheet.href).pathname.startsWith("/plugs/labconnect/"),
    );
    const trigger = document.querySelector('[data-sidebar="trigger"]');
    if (!trigger || trigger.closest(".lc"))
      throw new Error("CARE sidebar trigger missing");
    const nodes = [document.documentElement, document.body, trigger];
    // Include tokens and representative inherited, layout, and form-control rules.
    const properties = [
      "color",
      "background-color",
      "font-family",
      "font-size",
      "line-height",
      "padding-left",
      "border-radius",
      "border-style",
      "outline-width",
      "--primary",
      "--background",
      "--sidebar",
    ];
    const snapshot = () =>
      nodes.map((node) => {
        const style = getComputedStyle(node);
        return Object.fromEntries(
          properties.map((key) => [key, style.getPropertyValue(key)]),
        );
      });
    const enabled = snapshot();
    const prior = sheets.map((sheet) => sheet.disabled);
    try {
      for (const sheet of sheets) sheet.disabled = true;
      const disabled = snapshot();
      return { sheetCount: sheets.length, enabled, disabled };
    } finally {
      sheets.forEach((sheet, i) => {
        sheet.disabled = prior[i];
      });
    }
  });
  assert.ok(
    result.sheetCount > 0,
    "Federated Lab Connect styles must be present",
  );
  assert.deepEqual(
    result.enabled,
    result.disabled,
    "Lab Connect stylesheet changed the CARE host",
  );
}

async function verifyMobile() {
  await page.setViewportSize({ width: 390, height: 844 });
  try {
    for (const name of [
      "Bench overview",
      "Worklist",
      "Clinical review",
      "Mapping approvals",
      "Facility setup",
    ]) {
      await visitTab(name);
      const widths = await page.locator(".lc").evaluate((root) => ({
        page: document.documentElement.scrollWidth,
        viewport: innerWidth,
        panel: root.getBoundingClientRect().width,
      }));
      assert.ok(
        widths.page <= widths.viewport + 1 &&
          widths.panel <= widths.viewport + 1,
        name + " overflows the mobile viewport: " + JSON.stringify(widths),
      );
      if (name === "Bench overview") await saveScreenshot("mobile-overview");
      if (name === "Worklist") {
        const filter = page.getByLabel("Find accession");
        await filter.fill("NO-SUCH-DEMO-TUBE");
        await page
          .getByText("No matching assignments.", { exact: true })
          .waitFor();
        await filter.fill("");
      }
    }
    events.push(
      "Navigated all five sections at 390px, checked page width, and used the worklist filter",
    );
  } finally {
    await page.setViewportSize({ width: 1440, height: 1000 });
  }
}

const mode = process.argv.includes("--smoke") ? "smoke" : "report-review";
let stage = "CARE sign-in";
try {
  await page.goto(origin + "/login");
  await page.locator("input[name=username]").fill(account.username);
  await page.locator("input[name=password]").fill(account.password);
  const login = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      /\/auth\/login\/?$/.test(new URL(res.url()).pathname),
  );
  await page.locator("form button[type=submit]").click();
  assert.equal((await login).status(), 200);
  await page.waitForFunction(() => !!localStorage.getItem("care_access_token"));
  events.push(
    "Signed in with a facility-scoped CARE user through the staff login form",
  );
  stage = "facility sidebar";
  await page.goto(origin + "/facility/" + account.facility_id + "/overview");
  const nav = page.getByRole("link", { name: "Lab Connect", exact: true });
  await nav.first().click();
  stage = "live instrument dashboard";
  await page
    .getByRole("heading", { name: "Lab Connect", exact: true })
    .waitFor();
  await page.getByText("Synthetic demo", { exact: true }).waitFor();
  await page
    .getByRole("heading", { name: "Instruments", exact: true })
    .waitFor();
  events.push(
    "Opened federated Lab Connect from CARE facility navigation and fetched the scoped dashboard",
  );
  const capture = async () => {
    await page.locator("#app-loading").waitFor({ state: "hidden" });
    if (frames)
      await page.screenshot({
        path: join(frames, `frame-${++frameCount}.png`),
        animations: "disabled",
      });
  };
  stage = "CARE UI primitives and host isolation";
  await page.locator('.lc [data-slot="button"]').first().waitFor();
  await page.locator('.lc [data-slot="card"]').first().waitFor();
  await verifyStyleIsolation();
  events.push(
    "Rendered CARE UI cards and buttons with isolated styles inside the facility shell",
  );
  await capture();
  await saveScreenshot("desktop-overview");

  stage = "keyboard sections";
  await tab("Bench overview").focus();
  await page.keyboard.press("ArrowRight");
  assert.ok(
    await tab("Worklist").evaluate(
      (element) => element === document.activeElement,
    ),
    "ArrowRight should focus the adjacent worklist tab",
  );
  await page.keyboard.press("Enter");
  await page.getByRole("tabpanel", { name: "Worklist", exact: true }).waitFor();
  assert.equal(await tab("Worklist").getAttribute("aria-selected"), "true");
  events.push("Selected an associated tab panel using the keyboard");
  stage = "mobile facility console";
  await verifyMobile();

  stage = "configuration";
  await visitTab("Facility setup");
  await page.getByRole("heading", { name: "Facility gateways" }).waitFor();
  events.push("Opened the gateway setup and commissioning controls");
  stage = "mapping approvals";
  await visitTab("Mapping approvals");
  await page.getByRole("heading", { name: "Approved mappings" }).waitFor();
  events.push("Opened facility assay mapping approvals");
  stage = "native facility navigation history";
  await page.reload();
  await page
    .getByRole("tabpanel", { name: "Mapping approvals", exact: true })
    .waitFor();
  await page.goBack();
  await page
    .getByRole("tabpanel", { name: "Facility setup", exact: true })
    .waitFor();
  await page.goForward();
  await page
    .getByRole("tabpanel", { name: "Mapping approvals", exact: true })
    .waitFor();
  events.push(
    "Retained the facility section on reload and restored it through browser Back and Forward",
  );
  await capture();
  stage = "worklist";
  await visitTab("Worklist");
  await page.getByRole("heading", { name: "Assigned work" }).waitFor();
  if (mode === "report-review") {
    const seed = JSON.parse(
      await readFile(
        process.env.LAB_SEED_FILE ||
          new URL("../../.demo/seed.json", import.meta.url),
        "utf8",
      ),
    );
    assert.equal(seed.facility_id, account.facility_id);
    const item = seed.orders.send;
    stage = "tube lookup and alias approval";
    const scan = page.getByLabel("Scan CARE tube");
    await scan.fill(item.accession);
    await page.getByRole("button", { name: "Look up tube" }).click();
    const routing = page.getByRole("region", {
      name: "Tube routing",
      exact: true,
    });
    await routing.getByText("Scanned accession").waitFor();
    await routing
      .getByLabel("Tube action", { exact: true })
      .selectOption("aliases");
    const alias = "UI" + item.specimen.replaceAll("-", "").slice(-12);
    await routing.getByLabel("Short barcode", { exact: true }).fill(alias);
    await routing
      .getByRole("button", { name: "Approve short barcode" })
      .click();
    await page.getByText("Tube assignment saved.", { exact: true }).waitFor();
    await scan.fill(alias);
    await routing.getByRole("button", { name: "Look up tube" }).click();
    await routing.getByText(item.accession, { exact: true }).waitFor();
    events.push(
      "Approved a synthetic short barcode and verified it resolved to the original tube",
    );
    await page.getByLabel("Find accession").fill(item.accession);
    const row = page
      .getByRole("row")
      .filter({ has: page.getByText(item.accession, { exact: true }) })
      .filter({
        has: page.getByRole("link", { name: "View CARE report", exact: true }),
      })
      .first();
    stage = "keyboard decision cancellation";
    const rerun = row.getByRole("button", {
      name: "Request rerun",
      exact: true,
    });
    let requests = 0;
    const countReruns = (request) => {
      if (
        request.method() === "POST" &&
        /\/assignments\/[^/]+\/rerun\/$/.test(new URL(request.url()).pathname)
      )
        requests++;
    };
    page.on("request", countReruns);
    try {
      await rerun.focus();
      await page.keyboard.press("Enter");
      const dialog = page.getByRole("dialog", {
        name: "Authorize a new run",
        exact: true,
      });
      await dialog.waitFor();
      assert.ok(
        await dialog.evaluate((el) => {
          const bounds = el.getBoundingClientRect();
          return (
            el.closest(".lc-portal") &&
            getComputedStyle(el).position === "fixed" &&
            bounds.left >= 0 &&
            bounds.right <= innerWidth &&
            bounds.top >= 0 &&
            bounds.bottom <= innerHeight
          );
        }),
        "The decision should be visible within the styled modal portal",
      );
      await saveScreenshot("desktop-decision");
      assert.ok(
        await dialog
          .getByRole("button", { name: "Authorize rerun", exact: true })
          .isDisabled(),
        "A reason is required before a rerun can be authorized",
      );
      await expect(
        dialog.getByRole("textbox", {
          name: "Reason for repeating this assay",
        }),
      ).toBeFocused();
      for (let i = 0; i < 4; i++) {
        await page.keyboard.press("Tab");
        // Base UI briefly focuses its hidden guard before wrapping onto the first control.
        await expect(dialog.locator(":focus")).toHaveCount(1, {
          timeout: 1000,
        });
      }
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "hidden" });
      await expect(rerun).toBeFocused();
      assert.equal(requests, 0, "Cancel must not authorize a rerun");
      events.push(
        "Opened and dismissed a keyboard-accessible rerun decision without sending a clinical action",
      );
    } finally {
      page.off("request", countReruns);
    }
    stage = "result provenance";
    await row.getByRole("button", { name: "Result provenance" }).click();
    const provenance = page.getByRole("region", {
      name: "Instrument result provenance",
      exact: true,
    });
    await provenance
      .getByText(/14\.00 g\/dL/)
      .first()
      .waitFor();
    events.push(
      "Verified the assigned CBC run retained its source haemoglobin value and unit",
    );
    await capture();
    await saveScreenshot("desktop-worklist");
    stage = "preliminary clinical report";
    const open = row
      .getByRole("link", { name: "View CARE report", exact: true })
      .first();
    await open.click();
    await page.getByText("Preliminary", { exact: true }).first().waitFor();
    assert.match(
      new URL(page.url()).pathname,
      /\/patient\/[^/]+\/diagnostic_reports\//,
    );
    await page.getByText("Test Results", { exact: true }).first().waitFor();
    const resultRows = await page.getByRole("row").allTextContents();
    assert.ok(
      resultRows.some((text) => /14(?:\.0+)?\s*g\/dL/.test(text)),
      "Expected the synthetic haemoglobin observation in the native report table",
    );
    await capture();
    events.push(
      "Followed assigned work to its native CARE diagnostic report and verified preliminary status",
    );
  }
  if (frames) {
    execFileSync("ffmpeg", [
      "-nostdin",
      "-loglevel",
      "error",
      "-y",
      "-framerate",
      "1/3",
      "-start_number",
      "1",
      "-i",
      join(frames, "frame-%d.png"),
      "-vf",
      "scale=1152:-2",
      "-c:v",
      "libx264",
      "-r",
      "12",
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart",
      fileURLToPath(
        new URL("../../evidence/console-demo.mp4", import.meta.url),
      ),
    ]);
  }
  await writeFile(
    evidence,
    JSON.stringify(
      { status: "pass", mode, chromium: browser.version(), events },
      null,
      2,
    ) + "\n",
  );
  console.log(`Passed ${events.length} CARE browser checks (${mode}).`);
} catch (e) {
  const error = e instanceof Error ? e.name : "Error";
  await writeFile(
    evidence,
    JSON.stringify({ status: "failed", mode, stage, error, events }, null, 2) +
      "\n",
  );
  console.error(`Failed CARE browser check: ${stage} (${error})`);
  if (screenshotDirectory && stage !== "CARE sign-in") {
    await saveScreenshot("failed-check");
    if (e instanceof Error) console.error(e.message);
  }
  process.exitCode = 1;
} finally {
  await context.close();
  await browser.close();
  if (frames) await rm(frames, { recursive: true, force: true });
}
