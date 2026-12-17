// (Step 43, I5b-2) A Lighthouse instance's page showing another instance's app (DESIGN.md, step 43): a server and two
// instances of it, a and b (tests/two_instances.py's bed, started here, Notepad installed on both), Notepad opened on
// a. b's page lists it "on a", opens its panel -- the panel's files b's, its connection and its routes carried to a
// through the server's router -- and a note typed there is a's: kept by a's backend, shown in a's page too, b's
// backend never started. Chromium alone: the bed is one for the spec, not a worker's.
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { popupPage } from "./sidebar";
import { closeUnasked } from "./settings-app";

const ROOT = path.resolve(import.meta.dirname, "../../..");
const PY = process.env.LIGHTHOUSE_PYTHON || path.join(ROOT, ".venv", "bin", "python");
type Bed = { a: string; b: string; homes: { a: string; b: string }; instance: string; app: string; group: string };

let bed: ChildProcessWithoutNullStreams | null = null;
let said: Bed | null = null;
let root = "";

test.beforeAll(async ({ browserName }) => {
  if (browserName !== "chromium") return;
  test.setTimeout(300_000);
  root = fs.mkdtempSync(path.join(os.tmpdir(), "gx-2i-e2e-"));
  const env: Record<string, string | undefined> = { ...process.env, PYTHONPATH: ROOT, GX_TESTING: "1" };
  for (const k of Object.keys(env)) if (k.startsWith("LIGHTHOUSE_") && k !== "LIGHTHOUSE_PYTHON") delete env[k];
  bed = spawn(
    PY,
    [path.join(ROOT, "tests", "two_instances.py"), "serve", root, path.join(ROOT, "tests", "apps", "notepad")],
    {
      cwd: ROOT,
      env,
    },
  );
  let out = "";
  let err = "";
  bed.stderr.on("data", (d) => (err += String(d)));
  said = await new Promise<Bed>((ok, fail) => {
    bed!.stdout.on("data", (d) => {
      out += String(d);
      const line = out.split("\n").find((l) => l.startsWith("{"));
      if (line) ok(JSON.parse(line) as Bed);
    });
    bed!.on("exit", (code) => fail(new Error(`the bed ended (${code}): ${err.slice(-2000)}`)));
  });
});

test.afterAll(async () => {
  if (!bed) return;
  const ended = new Promise((ok) => bed!.on("exit", ok));
  bed.stdin.end();
  await Promise.race([ended, new Promise((ok) => setTimeout(ok, 120_000))]);
  fs.rmSync(root, { recursive: true, force: true });
});

/** Open the app from its dock entry and return its panel and dock button. */
async function opened(page: Page, url: string, instance: string) {
  await page.goto(`${url}/`);
  await closeUnasked(page); // (the bed's homes have no model set: Settings opened over the page)
  const side = page.frameLocator("#slot-side iframe");
  const dock = side.locator(`.dock-entry[data-instance="${instance}"]`).getByRole("button", { name: "Open Notepad" });
  await expect(dock).toBeVisible({ timeout: 60_000 });
  await dock.click();
  const pane = page.locator(`.app-pane[data-app=notepad]`);
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1, { timeout: 60_000 });
  return { dock, panel };
}

/** The instance's location and status are shown in its dock menu. */
async function dockNote(page: Page, dock: Locator) {
  await dock.click({ button: "right" });
  const menu = popupPage(page);
  const entry = menu.getByRole("menuitem").filter({ has: menu.getByText("work", { exact: true }) });
  await expect(entry).toBeVisible();
  const [note = ""] = await entry.locator(".at").allTextContents();
  await entry.press("Escape");
  return note.trim();
}

test("b's page opens a's Notepad: carried to a, typed into, kept by a's backend", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "one bed for the spec: Chromium's");
  test.setTimeout(240_000);
  const s = said!;
  const onB = await opened(page, s.b, s.instance);
  await expect.poll(() => dockNote(page, onB.dock)).toBe("on a");
  await onB.panel.locator("#text").fill("from b's page");
  await onB.panel.locator("#add button").click();
  await expect(onB.panel.locator("#notes li", { hasText: "from b's page" })).toHaveCount(1);
  const pageA = await page.context().newPage();
  const onA = await opened(pageA, s.a, s.instance);
  // The dock menu puts the peer location first, before any local folder or status.
  expect(await dockNote(pageA, onA.dock)).not.toMatch(/^on\s+\S/);
  await expect(onA.panel.locator("#notes li", { hasText: "from b's page" })).toHaveCount(1);
  expect(fs.existsSync(path.join(s.homes.b, "apps", "notepad", "data"))).toBe(false); // (b's backend never ran)
  await pageA.close();
  // a stopped: b's panel says so over its frame, plainly, and its row "not running"
  const env = { ...process.env, PYTHONPATH: ROOT, GX_TESTING: "1", LIGHTHOUSE_HOME: s.homes.a };
  await new Promise((ok) =>
    spawn(PY, ["-m", "lighthouse.cli", "--home", s.homes.a, "stop", "--all"], { cwd: ROOT, env }).on("exit", ok),
  );
  await expect(page.locator(".app-pane[data-app=notepad] .app-down")).toHaveText(
    "Notepad runs on a, another Lighthouse of this server, which isn't running now. It comes back here when a runs again.",
    { timeout: 60_000 },
  );
  await expect.poll(() => dockNote(page, onB.dock), { timeout: 30_000 }).toBe("on a · not running");
});
