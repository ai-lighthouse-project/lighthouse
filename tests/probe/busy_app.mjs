// busy_app.py's driver: whether a busy app's panel slows the page and Chat -- each side's page (with ?sidebar) loaded
// in ENGINE, and, with BUSY=1, the Sidebar's frame made busy (an init script there: its main thread spun 200 ms, let go
// 100 ms, over and over: an app's panel doing heavy work); then, N times each, from the input sent to the first frame
// that shows its answer (one clock: performance.timeOrigin + now, the driver's Date.now the same):
//
//   pageKey    the palette's key (⌘⇧Space) to its box drawn, in the page
//   pagePress  the logo pressed to its menu drawn, in the page
//   chatPress  Chat's History button pressed to its search box drawn, in Chat's frame
//   chatKey    a letter typed in History's search box to it drawn there
//
// and the renderer processes the page's documents take: Chromium's own count (CDP), else the engine's content
// processes counted by name. Inputs go by the mouse's place and the keyboard (not locators, which ask the page first).
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const pw = createRequire(path.join(process.cwd(), "package.json"))(
  "@playwright/test",
);
const SIDES = JSON.parse(process.env.SIDES);
const { OUT } = process.env;
const N = Number(process.env.SAMPLES || 15);
const ENGINE = process.env.ENGINE || "chromium";
const MAC = process.platform === "darwin";

const WATCH = (busy) => {
  const now = () => performance.timeOrigin + performance.now();
  const W = (window.__W = {});
  const seen = (el) => !!el && el.getClientRects().length > 0;
  const tests = {
    palette: () => seen(document.querySelector(".palette-q")),
    about: () => {
      const a = document.getElementById("about");
      return !!a && !a.hidden && seen(a);
    },
    history: () =>
      seen(document.querySelector('input[aria-label="Search the history"]')),
    typed: () =>
      (
        document.querySelector('input[aria-label="Search the history"]')
          ?.value || ""
      ).includes("x"),
  };
  const was = {};
  const look = () => {
    for (const [k, test] of Object.entries(tests)) {
      let on = false;
      try {
        on = test();
      } catch {
        on = false;
      }
      if (on && !was[k]) (W[k] ||= []).push(now());
      was[k] = on;
    }
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
  if (busy && location.origin === busy)
    (function spin() {
      const t = performance.now();
      while (performance.now() - t < 200);
      setTimeout(spin, 100);
    })();
};

/** The first time `what` came to show in document `doc`, after `t0`. */
async function shown(doc, what, t0) {
  const end = Date.now() + 20000;
  while (Date.now() < end) {
    const at = await doc.evaluate(
      ([k, t]) => (window.__W[k] || []).find((x) => x > t) || null,
      [what, t0],
    );
    if (at) return at - t0;
    await new Promise((r) => setTimeout(r, 15));
  }
  throw new Error(`${what}: never shown`);
}
const middle = async (loc) => {
  const b = await loc.boundingBox();
  return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
};

/** The engine's content processes now, by name (Chromium counts its own, through CDP; the desktop app, Electron's). */
async function processes(browser) {
  if (ENGINE === "electron")
    return browser.evaluate(
      ({ app }) => app.getAppMetrics().filter((m) => m.type === "Tab").length,
    );
  if (ENGINE === "chromium") {
    const s = await browser.newBrowserCDPSession();
    const { processInfo } = await s.send("SystemInfo.getProcessInfo");
    return processInfo.filter((p) => p.type === "renderer").length;
  }
  const ps = execFileSync("ps", ["-A", "-o", "command="], {
    encoding: "utf8",
  }).split("\n");
  const mark =
    ENGINE === "firefox"
      ? /ms-playwright\/firefox.*-contentproc|ms-playwright\/firefox.*-isForBrowser/
      : /ms-playwright\/webkit.*WebContent/;
  return ps.filter((l) => mark.test(l)).length;
}

// the desktop app (frontend/desktop, built: its dist/), shown this side's platform: its home and port
const DESKTOP = path.resolve(process.cwd(), "../desktop");
async function desktop(url) {
  const home = (await (await fetch(url + "api/home")).json()).home;
  const env = { ...process.env, LIGHTHOUSE_APPS_INDEX: "" };
  for (const k of [
    "LIGHTHOUSE_AGENT",
    "LIGHTHOUSE_PLATFORM",
    "LIGHTHOUSE_STUB_HARNESS",
    "ANTHROPIC_BASE_URL",
  ])
    delete env[k];
  const app = await pw._electron.launch({
    executablePath: path.join(
      DESKTOP,
      "node_modules/electron/dist/Electron.app/Contents/MacOS/Electron",
    ),
    args: [DESKTOP, "--home", home, "--port", new URL(url).port],
    env,
  });
  const page = await app.firstWindow();
  await page.waitForURL((u) => u.protocol === "http:", { timeout: 60000 }); // (the platform's page, not its note)
  await page.setViewportSize({ width: 1300, height: 900 }).catch(() => {});
  return { browser: app, page };
}

async function side(url, busy) {
  const electron = ENGINE === "electron";
  const made = electron ? await desktop(url) : null;
  const browser = made
    ? made.browser
    : await pw[ENGINE].launch(
        ENGINE === "chromium" ? { channel: "chrome" } : {},
      );
  const out = { pageKey: [], pagePress: [], chatPress: [], chatKey: [] };
  try {
    // the Sidebar's origin, as this home has it (its port kept for it): what is made busy
    const look = made
      ? made.page
      : await browser.newPage({ viewport: { width: 1300, height: 900 } });
    await look.goto(url + "?sidebar");
    const sideEl = look.locator("#slot-side iframe");
    await sideEl.waitFor({ timeout: 30000 });
    const origin = new URL(await sideEl.getAttribute("src")).origin;
    if (!made) await look.close();
    const before = made ? 0 : await processes(browser);
    const context = made
      ? made.page.context()
      : await browser.newContext({ viewport: { width: 1300, height: 900 } });
    await context.addInitScript(WATCH, busy ? origin : "");
    const page = made ? made.page : await context.newPage();
    await page.goto(url + "?sidebar");
    await page
      .frameLocator("#slot-side iframe")
      .locator("#agents .agent")
      .first()
      .waitFor({ timeout: 30000 });
    const chat = page.frameLocator("#pane-here iframe.app-frame");
    await chat.locator("#main").first().waitFor({ timeout: 30000 });
    await page.waitForTimeout(1500);
    out.processes =
      (await processes(browser)) -
      (ENGINE === "chromium" || electron ? 0 : before);
    const top = page.mainFrame();
    const chatDoc = await (
      await page.locator("#pane-here iframe.app-frame").elementHandle()
    ).contentFrame();
    const logo = await middle(page.locator("#about-btn"));
    // the page's own ground: the top bar, right of its tabs
    const bar = await page.locator("#about-btn").boundingBox();
    const ground = { x: 1100, y: bar.y + bar.height / 2 };
    const historyBtn = await middle(
      chat.getByRole("button", { name: "History" }).first(),
    );
    const chatBtn = await middle(
      chat.getByRole("button", { name: "Chat", exact: true }).first(),
    );
    // (where History's search box is: History shown once, before)
    await page.mouse.click(historyBtn.x, historyBtn.y);
    const search = await middle(
      chat.locator('input[aria-label="Search the history"]'),
    );
    await page.mouse.click(chatBtn.x, chatBtn.y);
    for (let i = 0; i < N; i++) {
      await page.waitForTimeout(80 + ((i * 37) % 120)); // (pressed at another moment of the busy app's turn each time)
      // the page: a key, then a press
      await page.mouse.click(ground.x, ground.y); // (the keyboard the page's: a press on its own ground)
      let t0 = Date.now();
      await page.keyboard.press(
        MAC ? "Meta+Shift+Space" : "Control+Shift+Space",
      );
      out.pageKey.push(await shown(top, "palette", t0));
      await page.keyboard.press("Escape");
      await page.waitForTimeout(150);
      t0 = Date.now();
      await page.mouse.click(logo.x, logo.y);
      out.pagePress.push(await shown(top, "about", t0));
      await page.keyboard.press("Escape");
      await page.waitForTimeout(150);
      // Chat: a press, then a key
      t0 = Date.now();
      await page.mouse.click(historyBtn.x, historyBtn.y);
      out.chatPress.push(await shown(chatDoc, "history", t0));
      await page.mouse.click(search.x, search.y);
      await page.waitForTimeout(100);
      t0 = Date.now();
      await page.keyboard.press("x");
      out.chatKey.push(await shown(chatDoc, "typed", t0));
      await page.keyboard.press("Backspace");
      await page.mouse.click(chatBtn.x, chatBtn.y);
      await page.waitForTimeout(150);
    }
    if (!made) await context.close();
  } finally {
    await browser.close();
  }
  return out;
}

const quantile = (a, q) =>
  [...a].sort((x, y) => x - y)[
    Math.min(a.length - 1, Math.floor(a.length * q))
  ];
const result = { engine: ENGINE, runs: {}, summary: {} };
for (const [name, url] of Object.entries(SIDES))
  for (const busy of [false, true]) {
    const k = `${name}${busy ? "+busy" : ""}`;
    try {
      const got = await side(url, busy);
      result.runs[k] = got;
      result.summary[k] = { processes: got.processes };
      for (const m of ["pageKey", "pagePress", "chatPress", "chatKey"])
        result.summary[k][m] =
          `${quantile(got[m], 0.5).toFixed(1)} (${quantile(got[m], 0.9).toFixed(1)})`;
    } catch (e) {
      console.error(`${k}: ${e.message.split("\n").slice(0, 3).join(" | ")}`);
    }
    console.log(k, JSON.stringify(result.summary[k]));
  }
fs.writeFileSync(OUT, JSON.stringify(result, null, 1));
