import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, expect } from "@playwright/test";

const root = fileURLToPath(new URL("../../", import.meta.url));
const origin = new URL(process.env.LAB_UI_URL || "http://127.0.0.1:3000")
  .origin;
const isLocal = (url) =>
  ["localhost", "127.0.0.1", "[::1]"].includes(new URL(url).hostname);
assert.ok(
  isLocal(origin),
  "Use the isolated synthetic demo for the operator journey.",
);
const state = resolve(process.env.LC_STATE || join(root, ".standalone-demo"));
const json = async (path) => JSON.parse(await readFile(path, "utf8"));
const account = await json(
  process.env.LAB_OPERATOR_FILE || join(state, "operator.json"),
);
const smoke = process.argv.includes("--smoke");
const seed = smoke
  ? undefined
  : await json(process.env.LAB_SEED_FILE || join(state, "seed.json"));
const evidence =
  process.env.LAB_UI_EVIDENCE ||
  join(root, "evidence/standalone-operator.json");
const movie =
  process.env.LAB_UI_MOVIE || join(root, "evidence/standalone-console.mp4");
const frames = process.argv.includes("--record")
  ? await mkdtemp(join(tmpdir(), "lab-connect-standalone-"))
  : null;
const screenshots = process.env.LAB_UI_SCREENSHOTS;
if (screenshots) await mkdir(screenshots, { recursive: true });
const events = [];
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM_PATH ||
    (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined),
  args: ["--disable-dev-shm-usage"],
});
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
  serviceWorkers: "block",
});
const page = await context.newPage();
page.setDefaultTimeout(20000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.name));
const apiHeaders = [];
page.on("request", (request) => {
  const url = new URL(request.url());
  if (url.origin === origin && url.pathname.startsWith("/api/")) {
    const headers = request.headers();
    apiHeaders.push({
      path: url.pathname,
      method: request.method(),
      authorization: !!headers.authorization,
      csrf: !!headers["x-csrftoken"],
    });
  }
});
let careOrigin;
let clinicalNavigation = false;
await context.route("**/*", (route) => {
  const url = new URL(route.request().url());
  return url.origin === origin ||
    (clinicalNavigation && url.origin === careOrigin) ||
    url.protocol === "data:"
    ? route.continue()
    : route.abort();
});
let shotCount = 0;
async function shot(name) {
  if (screenshots)
    await page.screenshot({
      path: join(screenshots, name + ".png"),
      animations: "disabled",
    });
  if (frames)
    await page.screenshot({
      path: join(frames, "frame-" + String(++shotCount) + ".png"),
      animations: "disabled",
    });
}
const tab = (name) => page.getByRole("tab", { name, exact: true });
async function visit(name) {
  await tab(name).click();
  await expect(page.getByRole("tabpanel", { name, exact: true })).toBeVisible();
}
async function outcome(status, stage) {
  await mkdir(dirname(evidence), { recursive: true });
  await writeFile(
    evidence,
    JSON.stringify(
      {
        status,
        mode: smoke ? "smoke" : "standalone",
        chromium: browser.version(),
        ...(stage ? { stage } : {}),
        events,
      },
      null,
      2,
    ) + "\n",
  );
}
let stage = "operator login";
try {
  await page.goto(origin);
  await expect(
    page.getByRole("heading", { name: "Operator sign in" }),
  ).toBeVisible();
  await expect(page).toHaveURL(origin + "/login");
  await page.getByLabel("Username", { exact: true }).fill(account.username);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  const loggedIn = page.waitForResponse(
    (r) => r.url() === origin + "/api/labconnect/v1/auth/login/",
  );
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const response = await loggedIn;
  assert.equal(response.status(), 200);
  const session = await response.json();
  assert.equal(session.authenticated, true);
  assert.equal(session.facility_id, account.facility_id);
  assert.equal(session.username, account.username);
  assert.ok(session.tenant && session.facility_name);
  assert.ok(isLocal(session.care_web_url));
  careOrigin = new URL(session.care_web_url).origin;
  assert.notEqual(origin, careOrigin);
  await expect(page).toHaveURL(origin + "/facilities/" + account.facility_id);
  await expect(
    page.getByRole("heading", { name: "Instruments", exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("Organization and facility")).toContainText(
    session.facility_name,
  );
  assert.deepEqual(await page.evaluate(() => Object.keys(localStorage)), []);
  events.push(
    "Signed in with a local Lab Connect operator and opened only the configured tenant and facility",
  );
  await shot("standalone-overview");

  stage = "accessible sections and device setup";
  await tab("Bench overview").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await expect(tab("Worklist")).toHaveAttribute("aria-selected", "true");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const name of [
    "Bench overview",
    "Worklist",
    "Clinical review",
    "Mapping approvals",
    "Facility setup",
  ]) {
    await visit(name);
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
      name + " overflows the mobile viewport",
    );
    if (name === "Bench overview") await shot("standalone-mobile");
  }
  await expect(
    page.getByRole("heading", { name: "Facility gateways" }),
  ).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await visit("Mapping approvals");
  await page.reload();
  await expect(tab("Mapping approvals")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.goBack();
  await expect(tab("Facility setup")).toHaveAttribute("aria-selected", "true");
  await page.goForward();
  await expect(tab("Mapping approvals")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  events.push(
    "Navigated all five Care UI sections on mobile, restored a deep link, and operated tabs by keyboard",
  );

  if (seed) {
    assert.equal(seed.facility_id, session.facility_id);
    stage = "public CARE definition catalog";
    const definitions = page.waitForResponse(
      (r) =>
        new URL(r.url()).pathname.endsWith("/definitions/") &&
        new URL(r.url()).searchParams.get("title") === "Haemoglobin",
    );
    await page
      .getByLabel("Find CARE definition", { exact: true })
      .fill("Haemoglobin");
    const found = await definitions;
    assert.equal(found.status(), 200);
    assert.ok(
      (await found.json()).results.some(
        (definition) => definition.id === seed.definitions.HGB.id,
      ),
    );
    const chooser = page.getByLabel("CARE observation definition", {
      exact: true,
    });
    await expect(
      chooser.locator("option", { hasText: "Haemoglobin" }),
    ).toHaveCount(1);
    events.push(
      "Searched the facility definition catalog using the middleware's API",
    );
    await visit("Worklist");
    const item = seed.orders.send;
    stage = "tube lookup and short barcode approval";
    const routing = page.getByRole("region", {
      name: "Tube routing",
      exact: true,
    });
    const scan = routing.getByLabel("Scan CARE tube");
    await scan.fill(item.accession);
    await routing.getByRole("button", { name: "Look up tube" }).click();
    await expect(routing.getByText("Scanned accession")).toBeVisible();
    await routing
      .getByLabel("Tube action", { exact: true })
      .selectOption("aliases");
    const alias = "UI" + item.specimen.replaceAll("-", "").slice(-12);
    await routing.getByLabel("Short barcode", { exact: true }).fill(alias);
    await routing
      .getByRole("button", { name: "Approve short barcode" })
      .click();
    await expect(
      page.getByText("Tube assignment saved.", { exact: true }),
    ).toBeVisible();
    await scan.fill(alias);
    await routing.getByRole("button", { name: "Look up tube" }).click();
    await expect(
      routing.getByText(item.accession, { exact: true }),
    ).toBeVisible();
    events.push(
      "Approved a synthetic short barcode and rescanned it to recover the same CARE tube",
    );
    stage = "assigned work and observation provenance";
    await page.getByLabel("Find accession").fill(item.accession);
    const row = page
      .getByRole("row")
      .filter({ has: page.getByText(item.accession, { exact: true }) })
      .filter({ has: page.getByRole("link", { name: "View CARE report" }) })
      .first();
    const orderUrl = new URL(
      await row
        .getByRole("link", { name: /Open CARE order/ })
        .first()
        .getAttribute("href"),
    );
    assert.equal(orderUrl.origin, careOrigin);
    await row.getByRole("button", { name: "Result provenance" }).click();
    await expect(
      page
        .getByRole("region", { name: "Instrument result provenance" })
        .getByText(/14(?:\.0+)?\s*g\/dL/)
        .first(),
    ).toBeVisible();
    await shot("standalone-worklist");
    events.push(
      "Traced the outbound CBC work item to its recorded haemoglobin value of 14.00 g/dL",
    );

    stage = "independent stock CARE clinical records";
    const reportLink = row
      .getByRole("link", { name: "View CARE report" })
      .first();
    const reportUrl = new URL(await reportLink.getAttribute("href"));
    assert.equal(reportUrl.origin, careOrigin);
    assert.match(reportUrl.pathname, /\/diagnostic_reports\/[^/]+$/);
    clinicalNavigation = true;
    const nativeRequest = page.waitForRequest(
      (request) =>
        request.isNavigationRequest() && request.url() === reportUrl.href,
    );
    await reportLink.click();
    const nativeHeaders = await (await nativeRequest).allHeaders();
    assert.ok(!nativeHeaders.authorization && !nativeHeaders.referer);
    assert.doesNotMatch(
      nativeHeaders.cookie || "",
      /labconnect_(csrf|session)=/,
    );
    await page.waitForURL((url) => url.origin === careOrigin);
    assert.equal(
      await page.evaluate(() => localStorage.getItem("care_access_token")),
      null,
    );
    await page.goto(careOrigin + "/login");
    await expect(page.locator("input[name=username]")).toBeVisible();
    // The seeded clinical user signs into the independent CARE frontend. The
    // bridge service account and its server-side credentials never enter this client.
    const actor = await json(
      process.env.LAB_CARE_ACTOR_FILE || join(state, "care-actor.json"),
    );
    await page.locator("input[name=username]").fill(actor.username);
    await page.locator("input[name=password]").fill(actor.password);
    const careLogin = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/auth/login/"),
    );
    await page.locator("form button[type=submit]").click();
    assert.equal((await careLogin).status(), 200);
    await page.waitForFunction(() =>
      Boolean(localStorage.getItem("care_access_token")),
    );
    await page.goto(reportUrl.href);
    await expect(
      page.getByText("Test Results", { exact: true }).first(),
    ).toBeVisible();
    await expect(
      page.getByText("Preliminary", { exact: true }).first(),
    ).toBeVisible();
    assert.ok(
      (await page.getByRole("row").allTextContents()).some((text) =>
        /14(?:\.0+)?\s*g\/dL/.test(text),
      ),
    );
    await shot("stock-care-report");
    events.push(
      "Followed an absolute link into stock CARE, signed in as a separate clinical user, and verified the preliminary diagnostic report",
    );
    await page.goto(origin);
    await expect(
      page.getByRole("heading", { name: "Instruments", exact: true }),
    ).toBeVisible();
    assert.deepEqual(await page.evaluate(() => Object.keys(localStorage)), []);
  }

  stage = "session logout and transport isolation";
  const secondTab = await context.newPage();
  await secondTab.goto(origin);
  await expect(
    secondTab.getByRole("heading", { name: "Instruments", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(
    page.getByRole("heading", { name: "Operator sign in" }),
  ).toBeVisible();
  await expect(
    secondTab.getByRole("heading", { name: "Operator sign in" }),
  ).toBeVisible();
  await secondTab.close();
  await page.goto(
    origin + "/facilities/" + account.facility_id + "?tab=worklist",
  );
  await expect(
    page.getByRole("heading", { name: "Operator sign in" }),
  ).toBeVisible();
  assert.ok(apiHeaders.length > 4);
  assert.ok(
    apiHeaders.every(
      (request) =>
        request.path.startsWith("/api/labconnect/v1/") &&
        !request.authorization,
    ),
  );
  assert.ok(
    apiHeaders
      .filter((request) => request.method === "POST")
      .every((request) => request.csrf),
  );
  assert.deepEqual(errors, []);
  events.push(
    "Confirmed all middleware writes carried CSRF protection, no CARE bearer was sent to Lab Connect, and logout closed the protected deep link",
  );

  if (frames) {
    await mkdir(dirname(movie), { recursive: true });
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
      "scale=1152:720:force_original_aspect_ratio=decrease,pad=1152:720:(ow-iw)/2:(oh-ih)/2",
      "-c:v",
      "libx264",
      "-r",
      "12",
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart",
      movie,
    ]);
  }
  await outcome("pass");
  console.log("Passed " + events.length + " standalone operator checks.");
} catch (error) {
  await outcome("failed", stage);
  console.error("Standalone operator check failed at " + stage);
  throw error;
} finally {
  await browser.close();
  if (frames) await rm(frames, { recursive: true, force: true });
}
