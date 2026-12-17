// busy_app.py --memory's driver: what the page's documents take, every shipped panel open -- the page loaded with the
// Sidebar's frame (?sidebar, or QUERY), Chat's pane shown, a new tab (the Launcher), the Monitor opened and closed,
// Groups' frame, Notifications', Settings opened -- in Chrome or the desktop app (ENGINE chromium | electron): its renderer processes,
// and their physical footprint summed (macOS's `footprint`: what Activity Monitor calls Memory), ROUNDS times each.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const pw = createRequire(path.join(process.cwd(), "package.json"))(
  "@playwright/test",
);
const SIDES = JSON.parse(process.env.SIDES);
const { OUT } = process.env;
const ROUNDS = Number(process.env.ROUNDS || 3);
const ENGINE = process.env.ENGINE || "chromium";
const DESKTOP = path.resolve(process.cwd(), "../desktop");

/** The renderers' process ids now. */
async function renderers(browser) {
  if (ENGINE === "electron")
    return browser.evaluate(({ app }) =>
      app
        .getAppMetrics()
        .filter((m) => m.type === "Tab")
        .map((m) => m.pid),
    );
  const s = await browser.newBrowserCDPSession();
  const { processInfo } = await s.send("SystemInfo.getProcessInfo");
  return processInfo.filter((p) => p.type === "renderer").map((p) => p.id);
}
/** Their physical footprint, summed, in MB. */
function footprint(pids) {
  const out = execFileSync(
    "footprint",
    ["-f", "bytes", ...pids.flatMap((p) => ["-p", String(p)])],
    { encoding: "utf8" },
  );
  return (
    [...out.matchAll(/phys_footprint: (\d+) B/g)].reduce(
      (n, m) => n + Number(m[1]),
      0,
    ) /
    2 ** 20
  );
}

async function open(url) {
  if (ENGINE !== "electron") {
    const browser = await pw.chromium.launch({ channel: "chrome" });
    const page = await browser.newPage({
      viewport: { width: 1300, height: 900 },
    });
    return { browser, page };
  }
  const home = (await (await fetch(url + "api/home")).json()).home;
  const env = { ...process.env, LIGHTHOUSE_APPS_INDEX: "" };
  for (const k of [
    "LIGHTHOUSE_AGENT",
    "LIGHTHOUSE_PLATFORM",
    "LIGHTHOUSE_STUB_HARNESS",
    "ANTHROPIC_BASE_URL",
  ])
    delete env[k];
  const browser = await pw._electron.launch({
    executablePath: path.join(
      DESKTOP,
      "node_modules/electron/dist/Electron.app/Contents/MacOS/Electron",
    ),
    args: [DESKTOP, "--home", home, "--port", new URL(url).port],
    env,
  });
  const page = await browser.firstWindow();
  await page.waitForURL((u) => u.protocol === "http:", { timeout: 60000 });
  await page.setViewportSize({ width: 1300, height: 900 }).catch(() => {});
  return { browser, page };
}

// The page's address's query (QUERY; "?sidebar" by default): "" for each checkout's own -- the page's own list before
// the Sidebar was the list everywhere, the Sidebar's frame after.
const QUERY = process.env.QUERY ?? "?sidebar";

async function round(url) {
  const { browser, page } = await open(url);
  try {
    await page.goto(url + QUERY);
    await page.waitForTimeout(1500);
    await page.goto(url + QUERY); // (loaded again: what the first load kept, as a page reloaded has)
    await page.locator(".lay-tabs:visible .lay-tab").first().click(); // (the actor's tab: a round before left another)
    await page
      .locator("#slot-side > .app-pane[data-app=sidebar], #agents .agent")
      .first()
      .waitFor({ timeout: 30000 });
    const framed = await page
      .locator("#slot-side > .app-pane[data-app=sidebar]")
      .count();
    await (framed ? page.frameLocator("#slot-side iframe") : page)
      .locator("#agents .agent")
      .first()
      .waitFor({ timeout: 30000 });
    await page
      .frameLocator("#pane-here iframe.app-frame")
      .locator("#main")
      .first()
      .waitFor({ timeout: 30000 })
      .catch(async (e) => {
        await page.screenshot({ path: `${OUT}.failed.png` });
        throw e;
      });
    await page.waitForTimeout(1500);
    await page.locator(".lay-tab-add").click(); // the Launcher, in sight
    await page
      .frameLocator(".work > .lay-empty .app-pane[data-app=launcher] iframe")
      .locator("textarea.nt-text")
      .waitFor();
    await page.locator(".lay-tabs:visible .lay-tab").first().click();
    await page.locator("#top-full .lb-full").click(); // the Monitor
    await page
      .frameLocator("#slot-overlay .app-pane[data-app=monitor] iframe")
      .locator(".m-card")
      .first()
      .waitFor();
    await page.keyboard.press("Escape");
    await page.locator("#about-btn").click(); // Settings
    await page.locator("#open-settings").click();
    await page
      .frameLocator('.app-pane[data-app="settings"] iframe')
      .locator("#cfg-model-name")
      .waitFor();
    await page.waitForTimeout(3000); // (settled)
    const pids = await renderers(browser);
    return { processes: pids.length, mb: footprint(pids) };
  } finally {
    await browser.close();
  }
}

const result = {};
for (const [name, url] of Object.entries(SIDES)) {
  const runs = [];
  for (let i = 0; i < ROUNDS; i++) runs.push(await round(url));
  const mbs = runs.map((r) => r.mb).sort((a, b) => a - b);
  result[name] = {
    processes: runs.map((r) => r.processes),
    mb: mbs.map((m) => +m.toFixed(1)),
    median: +mbs[Math.floor(mbs.length / 2)].toFixed(1),
  };
  console.log(name, JSON.stringify(result[name]));
}
fs.writeFileSync(OUT, JSON.stringify({ engine: ENGINE, ...result }, null, 1));
