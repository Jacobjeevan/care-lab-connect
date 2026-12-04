import assert from "node:assert/strict";
import { readFile, writeFile, mkdtemp, rm } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { existsSync } from "node:fs";
import { chromium } from "@playwright/test";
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
const evidence = new URL(
  "../../evidence/frontend-operator.json",
  import.meta.url,
);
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
  assert.equal(
    await page
      .locator(".lc")
      .evaluate((el) => getComputedStyle(el).getPropertyValue("--ink").trim()),
    "#153a38",
  );
  await capture();
  stage = "configuration";
  await page
    .getByRole("button", { name: "Facility setup", exact: true })
    .click();
  await page.getByRole("heading", { name: "Facility gateways" }).waitFor();
  events.push("Opened the gateway setup and commissioning controls");
  stage = "mapping approvals";
  await page
    .getByRole("button", { name: "Mapping approvals", exact: true })
    .click();
  await page.getByRole("heading", { name: "Approved mappings" }).waitFor();
  events.push("Opened facility assay mapping approvals");
  await capture();
  stage = "worklist";
  await page.getByRole("button", { name: "Worklist", exact: true }).click();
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
    const routing = page
      .locator("section")
      .filter({ has: page.getByRole("heading", { name: "Tube routing" }) });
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
    await row.getByRole("button", { name: "Result provenance" }).click();
    const provenance = page.locator("section").filter({
      has: page.getByRole("heading", {
        name: "Instrument result provenance",
      }),
    });
    await provenance
      .getByText(/14\.00 g\/dL/)
      .first()
      .waitFor();
    events.push(
      "Verified the assigned CBC run retained its source haemoglobin value and unit",
    );
    await capture();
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
  process.exitCode = 1;
} finally {
  await context.close();
  await browser.close();
  if (frames) await rm(frames, { recursive: true, force: true });
}
