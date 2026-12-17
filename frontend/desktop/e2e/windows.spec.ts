// A window of its own, in the app (DESIGN.md, "Step 29"; main.ts's openWindow, browsers.ts's addWindow and dropWindow):
// an actor's pane taken out of the app's window from its menu is a second window of the app's -- a whole Lighthouse since
// 29.3, its list, top bar and tabs, starting with that pane -- closed once its last tab is; a Browser's panel taken out
// so takes its native page along -- drawn over the panel in the new window -- and hands it back to the app's window,
// still open, as that window closes. Its code built again (relaunch.ts), the app relaunches once the user lets go of the
// mouse, its window kept with its tabs and opened again as it starts. Dragged out (29.2: drag-out.ts), a snapshot of it
// follows the pointer out of the window -- the pointer the app reads played here -- the window it would open loaded out
// of sight, then shown with what was dragged where the snapshot was; however the drag ends, nothing is left. A screen
// tab, its Browser's page with it, in a window of its own. (29.3) The windows together: a click on what another holds
// goes there; a tab over another window's bar, its snapshot out of sight; put there, closed where it came from. (29.4) A
// link clicked to an app whose links open in a new window: that app's panel in a window of its own, handed the link
// there, smaller than the app's window and over it -- clicked in a window in full screen, opened over that one, then
// able to be in full screen (29.8: a window dragged out of one in full screen too); no model set, Settings is opened in the app's window alone. A real platform from this checkout (its harnesses
// stubbed), the Browser app (e2e/apps.ts), a local test site.
import { _electron as electron, expect, test, type ElectronApplication, type Page } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { closePanel, panelMenu } from "../../../lighthouse/testing/e2e/test.ts";
import { appsEnv, BROWSER_APP, NO_BROWSER_APP } from "./apps.ts";
import { appWindow, chat, headFree, ONE_PROCESS, platformShown, sidebar, sidebarPopupPage } from "./page.ts";
import { configureHome } from "./home.ts";
import { portsOf } from "./ports.ts";
import { systemCall } from "./system.ts";

const DESKTOP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(DESKTOP, "..", ".."); // the repository: this folder is its frontend/desktop/
const PYTHON = process.env.LIGHTHOUSE_PYTHON || "";
test.skip(!PYTHON, "LIGHTHOUSE_PYTHON (a Python with ag's platform packages) is needed to run real platforms");
test.skip(!BROWSER_APP, NO_BROWSER_APP);

let scratch = "";
let home = "";
let port = 0;
let site = "";
let key = ""; // the Browser's instance
let agent = ""; // its actor
let platform: ChildProcess | null = null;
let siteServer: http.Server | null = null;
const ports = portsOf("windows");

function env(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (v !== undefined) out[k] = v;
  for (const k of ["LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_STUB_HARNESS", "ANTHROPIC_BASE_URL"]) delete out[k];
  out.LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM = "1"; // its agent daemon stopped with the test's platform
  Object.assign(out, appsEnv(true)); // no index of apps; the Browser app (e2e/apps.ts)
  return out;
}

const origins: Record<string, string> = {};
async function originOf(app: string): Promise<URL> {
  if (!origins[app]) {
    const got = (await ask("/api/apps")) as { apps?: { name: string; origin: string }[] };
    for (const a of got.apps || []) origins[a.name] = a.origin;
  }
  if (!origins[app]) throw new Error(`${app}: no such app listed`);
  return new URL(origins[app]);
}
/** A request to the platform (`app`: to that app's own origin, as its panel makes one): its JSON answer. */
async function ask(route: string, body?: unknown, app?: string): Promise<Record<string, unknown>> {
  const at = app ? Number((await originOf(app)).port) : port;
  return new Promise((resolve, reject) => {
    const data = body === undefined ? undefined : JSON.stringify(body);
    const host = `127.0.0.1:${at}`;
    const req = http.request(
      {
        host: "127.0.0.1",
        port: at,
        path: route,
        method: data === undefined ? "GET" : "POST",
        headers: { "content-type": "application/json", origin: `http://${host}`, host },
      },
      (res) => {
        let text = "";
        res.on("data", (c) => (text += c));
        res.on("end", () => {
          try {
            resolve(JSON.parse(text) as Record<string, unknown>);
          } catch {
            reject(new Error(`${route}: ${res.statusCode} ${text.slice(0, 200)}`));
          }
        });
      },
    );
    req.on("error", reject);
    req.end(data);
  });
}
async function until(check: () => Promise<boolean>, ms = 60_000): Promise<void> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await check()) return;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("timed out");
}
/** The task item `c` is in, as the home's tree has it; none, undefined. */
async function taskOf(c: string): Promise<number | undefined> {
  const node = (((await ask("/api/home")).items || {}) as Record<string, string>)[c];
  return node && node.startsWith("task:") ? Number(node.slice("task:".length)) : undefined;
}
/** Actor `c`'s task shown alone in the tab shown: its row ⌥-clicked. */
/** (DESIGN.md 44.8) The App agents folder opened in the list, where an app's own agent's task is: its rows shown. */
async function appAgentsOpen(page: Page): Promise<void> {
  const caret = sidebar(page)
    .locator("#agents .folder-line", { has: sidebar(page).locator(".fname", { hasText: /^App agents$/ }) })
    .locator(".fbtn");
  if ((await caret.count()) && (await caret.first().getAttribute("aria-expanded")) === "false") await caret.first().click();
}
async function alone(page: Page, c: string): Promise<void> {
  const t = await taskOf(c);
  if (t !== undefined) await appAgentsOpen(page);
  const row = sidebar(page).locator(
    t === undefined ? `#agents .agent[data-key$="${c}"]` : `#agents .agent.task[data-key$="/task:${t}"]`,
  );
  if (t !== undefined) await expect(row.first()).toBeVisible();
  await row.click({ modifiers: ["Alt"] });
}

/** The app's windows: each its page's address, and its native pages -- each one's address, whether it shows, where. */
const windowsOf = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows().map((w) => ({
      url: w.webContents.getURL(),
      content: w.getContentBounds(),
      pages: w.contentView.children
        .map((v) => {
          const wc = (v as Electron.WebContentsView).webContents;
          return wc ? { url: wc.getURL(), visible: v.getVisible(), bounds: v.getBounds(), gone: wc.isDestroyed() } : null;
        })
        .filter((p): p is NonNullable<typeof p> => p !== null && p.url.startsWith("http")),
    })),
  );
type Shown = Awaited<ReturnType<typeof windowsOf>>[number];
const own = (ws: Shown[]) => ws.find((w) => w.url.includes("?window="));
const main = (ws: Shown[]) => ws.find((w) => w.url.startsWith(`http://127.0.0.1:${port}/`) && !w.url.includes("?window="));
/** The page of the app's window of its own, as Playwright has it. */
async function ownPage(app: ElectronApplication): Promise<Page> {
  let got: Page | undefined;
  await until(async () => !!(got = app.windows().find((p) => p.url().includes("?window="))), 30_000);
  return got!;
}

/** Every window of the app's: its page's address (the start), whether it shows, where its content is. */
const allWindows = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows().map((w) => ({
      url: w.webContents.getURL().slice(0, 80),
      visible: w.isVisible(),
      content: w.getContentBounds(),
    })),
  );
type AnyWindow = Awaited<ReturnType<typeof allWindows>>[number];
const snapshotOf = (ws: AnyWindow[]) => ws.find((w) => w.url.startsWith("data:text/html"));
const loadedOf = (ws: AnyWindow[]) => ws.find((w) => w.url.includes("?window="));
/** Where the app reads the system's pointer to be, played from now on (drag-out.ts's `app.agPointer`): `at` (none: the
 * system's own again). */
async function pointerAt(app: ElectronApplication, at: { x: number; y: number } | null): Promise<void> {
  await app.evaluate(({ app: a }, p) => {
    (a as { agPointer?: () => Electron.Point | null }).agPointer = () => p;
  }, at);
}
/** The app's window's content's bounds on the screen (its platform's page's: not a window of its own, nor a snapshot). */
const mainContent = async (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()
      .find((w) => /^http.*\/$/.test(w.webContents.getURL()))!
      .getContentBounds(),
  );
/** The app's window, as `act` has it (in the app's process). */
const onMain = (app: ElectronApplication, act: "blur" | "hide" | "front" | "small") =>
  app.evaluate(({ app: a, BrowserWindow, screen }, what) => {
    const w = BrowserWindow.getAllWindows().find((x) => /^http.*\/$/.test(x.webContents.getURL()))!;
    if (what === "blur") w.emit("blur");
    else if (what === "hide") w.hide();
    else if (what === "small") {
      // (room on its display to its right: a snapshot let go there stays where it is put, whole)
      const area = screen.getDisplayMatching(w.getBounds()).workArea;
      w.setBounds({ x: area.x, y: area.y, width: Math.round(area.width * 0.45), height: Math.round(area.height * 0.7) });
    } else {
      w.show();
      a.focus({ steal: true });
      w.focus();
    }
  }, act);

async function launch(): Promise<{ app: ElectronApplication; page: Page }> {
  const app = await electron.launch({ args: [DESKTOP, ONE_PROCESS, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  const page = await appWindow(app, port);
  await platformShown(page, port);
  await app.evaluate(({ app: a, BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows()[0];
    w.show();
    a.focus({ steal: true });
    w.focus();
  });
  return { app, page };
}

test.beforeAll(async () => {
  scratch = mkdtempSync("/tmp/agw-");
  home = path.join(scratch, "home");
  const root = path.join(scratch, "site");
  mkdirSync(home);
  mkdirSync(root);
  configureHome(PYTHON, REPO, env(), home, true);
  siteServer = http.createServer((_req, res) => {
    res.setHeader("content-type", "text/html");
    res.end("<!doctype html><title>One</title><h1>One</h1>");
  });
  await new Promise<void>((r) => siteServer!.listen(ports.site, "127.0.0.1", r));
  site = `http://127.0.0.1:${(siteServer.address() as AddressInfo).port}/`;
  port = await ports.platform();
  ports.keepApps(home);
  const stubbed = { ...env(), LIGHTHOUSE_STUB_HARNESS: "1" }; // the stub in every harness's place: nothing real run
  platform = spawn(PYTHON, ["-m", "lighthouse.testing.serve", "--home", home, "--as-is", "--port", String(port)], {
    cwd: REPO,
    env: stubbed,
    stdio: process.env.AG_E2E_DEBUG ? ["ignore", "inherit", "inherit"] : "ignore",
  });
  await until(async () => (await ask("/api/home").catch((): Record<string, unknown> => ({}))).home === home);
  // gatherer g's database, made once the home's database service runs -- the platform's supervisor's: since step 38.4
  // the context side's connections go through it, so a fresh home has none to make it before the platform starts
  execFileSync(PYTHON, ["-c", "from lighthouse.agents.context.building import home\nhome().manager('g').init('g')"], {
    cwd: REPO,
    env: { ...env(), LIGHTHOUSE_HOME: home },
  });
  // a Browser with an agent of its own: one task, its panel above the agent's pane
  const made = systemCall(PYTHON, REPO, stubbed, port, "apps.start", { app: "browser", group: "g", cwd: root, harness: "claude" });
  key = String((made.instance as { id: string }).id);
  agent = String((made.session as { session_id: string }).session_id);
});

test.afterAll(async () => {
  if (platform && platform.exitCode === null) {
    const gone = new Promise((r) => platform!.once("exit", r));
    platform.kill();
    await gone;
  }
  siteServer?.close();
  rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
});

/** The preload's bridge, as a page of the app's has it (29.3's calls of it the tests make). */
type Desktop = {
  agApp: {
    goTo: (task: string, group: string, item: string) => Promise<boolean>;
    tabOver: (on: boolean) => void;
    tabIn: (tab: string) => void;
  };
};
/** The app menu's key `k` (newTab, closeTab) pressed in its window of its own, as the menu hands it the page. */
const keyInOwn = (app: ElectronApplication, k: string) =>
  app.evaluate(({ BrowserWindow }, key) => {
    BrowserWindow.getAllWindows()
      .find((w) => w.webContents.getURL().includes("?window="))
      ?.webContents.send("ag:key", key);
  }, k);

test("an agent's pane in a window of its own: a whole Lighthouse holding it, closed once its last tab is", async () => {
  const { app, page } = await launch();
  try {
    await alone(page, agent);
    const from = await mainAt(app, 0.8);
    await expect(chat(page).locator("#pane-here > .pane-top")).toBeVisible({ timeout: 30_000 });
    await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
    await page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: "Open in new window" }).click();
    const other = await ownPage(app);
    await expect(chat(other).locator("#pane-here > .pane-top")).toBeVisible({ timeout: 30_000 }); // its actor's Chat
    besides(await ownBounds(app), from); // (29.7) as a browser's new window: as big as the app's, down and right
    await expect(other.locator(".topbar")).toBeVisible(); // its top bar, list and tabs
    await expect(other.locator(".side")).toBeVisible();
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(1);
    await expect(other.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(0); // its task's Browser not with it
    await expect(page.locator("#pane-here")).toBeHidden(); // closed in the app's window: its Browser alone there
    expect((await windowsOf(app)).length).toBe(2);
    // (29.3) what each window holds told the app: the app's window asking for its actor is sent to this one
    const task = `g\u0000t${await taskOf(agent)}`;
    await expect
      .poll(() => page.evaluate(([k, c]) => (window as unknown as Desktop).agApp.goTo(k, "g", c), [task, agent] as const))
      .toBe(true);
    await expect(page.locator("#pane-here")).toBeHidden(); // (nothing opened in the app's window)
    // a tab of its own, closed again; its pane closed: the window stays; its last tab closed: it closes
    await keyInOwn(app, "newTab");
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(2);
    await keyInOwn(app, "closeTab");
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(1);
    await chat(other).locator("#pane-close").click();
    await new Promise((r) => setTimeout(r, 500));
    expect((await windowsOf(app)).length).toBe(2);
    await keyInOwn(app, "closeTab");
    await until(async () => (await windowsOf(app)).length === 1, 15_000);
    expect(main(await windowsOf(app))).toBeTruthy();
  } finally {
    await app.close();
  }
});

test("a Browser's panel in a window of its own takes its page along, and gives it back still open as it closes", async () => {
  const { app, page } = await launch();
  try {
    await alone(page, agent);
    const panel = page.locator("#top-row .app-pane[data-app=browser]");
    await expect(panel).toHaveCount(1, { timeout: 30_000 });
    await expect(panel.frameLocator("iframe").locator(".bw-stage")).toBeVisible();
    expect((await ask(`/api/w/g/${key}/nav`, { url: `${site}one` }, "browser")).done).toBe(`${site}one`);
    const shownIn = (w: Shown | undefined) => !!w && w.pages.some((p) => p.url === `${site}one` && p.visible && p.bounds.width > 50);
    await until(async () => shownIn(main(await windowsOf(app))), 30_000);

    await (await panelMenu(page, panel)).getByRole("menuitem", { name: "Open in new window" }).click();
    const other = await ownPage(app);
    await expect(other.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(1, { timeout: 30_000 });
    await expect(panel).toHaveCount(0); // closed in the app's window
    // its page in the new window, over its panel there -- and out of the app's window
    await until(async () => shownIn(own(await windowsOf(app))), 30_000).catch(async (e) => {
      console.log("windows:", JSON.stringify(await windowsOf(app)));
      throw e;
    });
    const ws = await windowsOf(app);
    expect(main(ws)!.pages.some((p) => p.url === `${site}one`)).toBe(false);
    const view = own(ws)!.pages.find((p) => p.url === `${site}one`)!.bounds;
    const stage = (await other.locator("#top-row .app-pane[data-app=browser]").boundingBox())!;
    expect(view.x).toBeGreaterThanOrEqual(Math.floor(stage.x)); // within its panel
    expect(view.y).toBeGreaterThanOrEqual(Math.floor(stage.y));

    // the window closed: its page back in the app's window, hidden, still open -- shown again with its panel
    await app.evaluate(({ BrowserWindow }) =>
      BrowserWindow.getAllWindows()
        .find((w) => w.webContents.getURL().includes("?window="))
        ?.close(),
    );
    await until(async () => (await windowsOf(app)).length === 1, 15_000);
    const back = main(await windowsOf(app))!.pages.find((p) => p.url === `${site}one`);
    expect(back).toMatchObject({ visible: false, gone: false });
    // its panel opened again in the app's window -- its row in its task's card clicked, as a panel closed is opened
    const t = await taskOf(agent);
    await app.evaluate(({ app: a, BrowserWindow }) => {
      const w = BrowserWindow.getAllWindows()[0]; // (in front again: its hover cards shown)
      w.show();
      a.focus({ steal: true });
      w.focus();
    });
    await expect(async () => {
      await page.mouse.move(0, 0); // the pointer come from off the list: the card shown afresh
      await appAgentsOpen(page);
      await sidebar(page).locator(`#agents .agent.task[data-key$="/task:${t}"]`).hover({ timeout: 2000 });
      await sidebarPopupPage(page)
        .locator(`.actor-card.live .c-app-row[data-instance="${key}"] .c-row`)
        .click({ timeout: 2000 });
      await expect(panel).toHaveCount(1, { timeout: 2000 });
    }).toPass({ timeout: 30_000 });
    await until(async () => shownIn(main(await windowsOf(app))), 30_000);
  } finally {
    await app.close();
  }
});

/** Actor `agent`'s task shown alone in the app's window, made small (room to its right for a snapshot). */
async function smallAlone(app: ElectronApplication, page: Page): Promise<void> {
  await onMain(app, "small");
  await alone(page, agent);
  await expect(chat(page).locator("#pane-here > .pane-top")).toBeVisible({ timeout: 30_000 });
}
/** Actor `agent`'s pane picked up by its head in `page` and carried a little, the app's pointer inside its window. */
async function pickUpPane(app: ElectronApplication, page: Page): Promise<{ x: number; y: number }> {
  await onMain(app, "front"); // (a drag's window in front, as the user's is: one no longer in front ends it)
  const c = await mainContent(app);
  await pointerAt(app, { x: c.x + 100, y: c.y + 100 });
  const from = await headFree(page); // (on the head, where nothing else is to press)
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 10, from.y + 10, { steps: 3 });
  return from;
}

/** Actor `agent`'s pane picked up and the app's pointer played out past its window's right edge (`by` px), till the
 * snapshot shows and the window is loaded out of sight -> where the pane was picked up, and where the pointer is. A
 * drag cut off meanwhile (its window no longer in front: another app's taken it, on a machine in use) picked up again,
 * three times at most. */
async function carriedOut(app: ElectronApplication, page: Page, by = 150) {
  for (let tries = 1; ; tries++) {
    const from = await pickUpPane(app, page);
    expect(snapshotOf(await allWindows(app))?.visible ?? false).toBe(false); // (over its window: none in sight)
    const c = await mainContent(app);
    const out = { x: c.x + c.width + by, y: c.y + 100 };
    await pointerAt(app, out);
    try {
      await until(async () => {
        const ws = await allWindows(app);
        return !!snapshotOf(ws)?.visible && !!loadedOf(ws);
      }, 8_000);
      return { from, out, c };
    } catch (e) {
      if (tries >= 3) throw e;
      await pointerAt(app, { x: c.x + 100, y: c.y + 100 });
      await page.keyboard.press("Escape");
      await page.mouse.up();
      await until(async () => (await allWindows(app)).length === 1, 10_000);
    }
  }
}

test("dragged out: its snapshot follows the pointer out of the window, its window loaded meanwhile, shown where it was", async () => {
  const { app, page } = await launch();
  try {
    await smallAlone(app, page);
    const { from, out } = await carriedOut(app, page);
    console.log("DEBUG page", JSON.stringify(await page.evaluate(() => ({ w: innerWidth, h: innerHeight, work: document.querySelector(".work")?.getBoundingClientRect() }))));
    const one = snapshotOf(await allWindows(app))!.content;
    expect(one.x).toBeLessThanOrEqual(out.x); // the point held under the pointer: its top left above and left of it
    expect(one.y).toBeLessThanOrEqual(out.y);
    expect(out.x - one.x).toBeLessThan(one.width);
    await pointerAt(app, { x: out.x + 40, y: out.y + 30 });
    await until(async () => snapshotOf(await allWindows(app))!.content.x === one.x + 40, 5_000); // following it
    const two = snapshotOf(await allWindows(app))!.content;
    expect(two.y).toBe(one.y + 30);
    await until(async () => loadedOf(await allWindows(app))?.visible === false, 15_000); // loaded, out of sight
    // let go out there: that window shown, its content where the snapshot was; the snapshot gone
    await page.mouse.move((await page.evaluate(() => window.innerWidth)) + 150, from.y + 40, { steps: 5 });
    await page.mouse.up();
    await until(async () => {
      const ws = await allWindows(app);
      return ws.length === 2 && !!loadedOf(ws)?.visible;
    }, 15_000).catch(async (e) => {
      console.log("DEBUG windows:", JSON.stringify(await allWindows(app)), JSON.stringify(two));
      throw e;
    });
    // (29.3) the window around where the snapshot was: its list and bars around the pane, as wide as a window opens --
    // kept whole on its display
    const shown = loadedOf(await allWindows(app))!.content;
    console.log("DEBUG", JSON.stringify({ shown, two, one, area: await app.evaluate(({ screen }) => screen.getPrimaryDisplay().workArea) }));
    expect(shown.y).toBeLessThan(two.y);
    expect(shown.x).toBeLessThan(two.x);
    expect(shown.width).toBeGreaterThan(two.width);
    expect(shown.height).toBeGreaterThan(two.height);
    const other = await ownPage(app);
    await expect(chat(other).locator("#pane-here > .pane-top")).toBeVisible({ timeout: 30_000 });
    await expect(other.locator(".side")).toBeVisible();
    await expect(page.locator("#pane-here")).toBeHidden(); // closed in the app's window
  } finally {
    await pointerAt(app, null).catch(() => {});
    await app.close();
  }
});

test("dragged out of a window in full screen: its window shown over that one, then able to be in full screen", async () => {
  const { app, page } = await launch();
  try {
    await smallAlone(app, page);
    await mainFull(app, true);
    const seen = await uncoveredAs(app);
    const { from } = await carriedOut(app, page);
    await until(async () => loadedOf(await allWindows(app))?.visible === false, 15_000); // loaded, out of sight
    expect((await ownWindow(app)).able).toBe(false); // (not yet shown: unable, so macOS opens it over that window)
    await page.mouse.move((await page.evaluate(() => window.innerWidth)) + 150, from.y + 40, { steps: 5 });
    await page.mouse.up();
    await until(async () => !!loadedOf(await allWindows(app))?.visible, 15_000);
    // shown unable to be in full screen -- in that window's Space, over it -- (29.8) able once in sight, as Chrome's
    // tab dragged out of a window in full screen is once let go
    await until(async () => (await seen()).some((s) => s.able !== undefined), 10_000);
    expect((await seen())[0].able).toBe(false);
    expect((await ownWindow(app)).able).toBe(true);
  } finally {
    await pointerAt(app, null).catch(() => {});
    await app.close();
  }
});

test("however a drag out ends, nothing is left: back in and let go, Esc, its window no longer in front, or hidden", async () => {
  const { app, page } = await launch();
  try {
    await smallAlone(app, page);
    const ends: [string, (from: { x: number; y: number }) => Promise<void>][] = [
      [
        "back in and let go",
        async (from) => {
          const c = await mainContent(app);
          await pointerAt(app, { x: c.x + 100, y: c.y + 100 });
          await until(async () => snapshotOf(await allWindows(app))?.visible === false, 5_000); // put away, inside
          await page.mouse.move(from.x + 30, from.y + 60, { steps: 4 });
          await page.mouse.up();
        },
      ],
      ["Esc", async () => page.keyboard.press("Escape")],
      ["no longer in front", async () => onMain(app, "blur")],
      ["hidden", async () => onMain(app, "hide")],
    ];
    for (const [how, end] of ends) {
      const { from, c } = await carriedOut(app, page);
      await end(from);
      await until(async () => (await allWindows(app)).length === 1, 10_000).catch(async () => {
        throw new Error(`${how}: left ${JSON.stringify(await allWindows(app))}`);
      });
      // its following over: the pointer out again, nothing made
      await pointerAt(app, { x: c.x + c.width + 300, y: c.y + 250 });
      await new Promise((r) => setTimeout(r, 300));
      expect((await allWindows(app)).length, how).toBe(1);
      // (put back as it was: the button let go, the window shown and in front)
      await page.mouse.up().catch(() => {});
      await onMain(app, "front");
      await expect(page.locator("#pane-here")).toBeVisible();
    }
    expect((await allWindows(app)).length).toBe(1);
  } finally {
    await pointerAt(app, null).catch(() => {});
    await app.close();
  }
});

test("a screen tab in a window of its own: its task there as it was, its Browser's page with it, not before it shows", async () => {
  const { app, page } = await launch();
  try {
    await alone(page, agent);
    const panel = page.locator("#top-row .app-pane[data-app=browser]");
    await expect(panel).toHaveCount(1, { timeout: 30_000 });
    expect((await ask(`/api/w/g/${key}/nav`, { url: `${site}one` }, "browser")).done).toBe(`${site}one`);
    const shownIn = (w: Shown | undefined) => !!w && w.pages.some((p) => p.url === `${site}one` && p.visible && p.bounds.width > 50);
    await until(async () => shownIn(main(await windowsOf(app))), 30_000);
    // the tab dragged off the bar: out of the window, its window loaded out of sight -- the Browser's page still here
    const c = await mainContent(app);
    await pointerAt(app, { x: c.x + 100, y: c.y + 100 });
    const chip = (await page.locator(".lay-tabs:visible .lay-tab").first().boundingBox())!;
    await page.mouse.move(chip.x + chip.width / 2, chip.y + chip.height / 2);
    await page.mouse.down();
    await page.mouse.move(chip.x + chip.width / 2 + 10, chip.y + chip.height / 2 + 10, { steps: 3 });
    await page.mouse.move(chip.x + chip.width / 2 + 40, chip.y + 120, { steps: 4 });
    await pointerAt(app, { x: c.x + c.width + 150, y: c.y + 200 });
    await until(async () => loadedOf(await allWindows(app))?.visible === false, 15_000);
    // (its page loaded, its panes told: the Browser's page not taken -- still the app's window's, under its still
    // picture while the drag goes on)
    await new Promise((r) => setTimeout(r, 1500));
    const held = (w: Shown | undefined) => !!w && w.pages.some((p) => p.url === `${site}one` && !p.gone);
    expect(held(main(await windowsOf(app)))).toBe(true);
    expect(held(own(await windowsOf(app)))).toBe(false);
    await page.mouse.move((await page.evaluate(() => window.innerWidth)) + 150, chip.y + 200, { steps: 6 });
    await page.mouse.up();
    // let go out there: the tab's window shown, its Browser's page in it over its panel
    const other = await ownPage(app);
    await expect(other.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(1, { timeout: 30_000 });
    await expect(chat(other).locator("#pane-here > .pane-top, .fl-grip").first()).toBeVisible({ timeout: 30_000 });
    await until(async () => shownIn(own(await windowsOf(app))), 30_000);
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(1); // (29.3: its one tab, in a whole Lighthouse)
    await expect(panel).toHaveCount(0); // its tab closed in the app's window
    await until(async () => (await allWindows(app)).length === 2, 10_000); // (the snapshot gone)
  } finally {
    await pointerAt(app, null).catch(() => {});
    await app.close();
  }
});

test("a tab over another window's bar: its snapshot out of sight there; put there, closed where it came from", async () => {
  const { app, page } = await launch();
  try {
    await smallAlone(app, page);
    // another window of the app's: the actor's pane in it
    await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
    await page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: "Open in new window" }).click();
    const other = await ownPage(app);
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(1, { timeout: 30_000 });
    // the app's window's tab dragged off its bar, out of the window: its snapshot in sight (a drag cut off meanwhile --
    // its window no longer in front, the other's just opened taking it -- picked up again, three times at most)
    const chip = page.locator(".lay-tabs:visible .lay-tab").first();
    const id = (await chip.getAttribute("data-id"))!;
    let b = (await chip.boundingBox())!;
    for (let tries = 1; ; tries++) {
      await onMain(app, "front");
      const c = await mainContent(app);
      await pointerAt(app, { x: c.x + 100, y: c.y + 100 });
      b = (await chip.boundingBox())!;
      await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
      await page.mouse.down();
      await page.mouse.move(b.x + b.width / 2 + 10, b.y + b.height / 2 + 10, { steps: 3 });
      await page.mouse.move(b.x + b.width / 2 + 40, b.y + 120, { steps: 4 });
      await pointerAt(app, { x: c.x + c.width + 150, y: c.y + 200 });
      try {
        await until(async () => !!snapshotOf(await allWindows(app))?.visible, 8_000);
        break;
      } catch (e) {
        if (tries >= 3) throw e;
        await pointerAt(app, { x: c.x + 100, y: c.y + 100 });
        await page.keyboard.press("Escape");
        await page.mouse.up();
        await until(async () => (await allWindows(app)).length === 2, 10_000);
      }
    }
    // over the other window's bar, which would take it: out of sight; off it, in sight again
    await other.evaluate(() => (window as unknown as Desktop).agApp.tabOver(true));
    await until(async () => snapshotOf(await allWindows(app))?.visible === false, 5_000);
    await other.evaluate(() => (window as unknown as Desktop).agApp.tabOver(false));
    await until(async () => !!snapshotOf(await allWindows(app))?.visible, 5_000);
    // put there: closed in the app's window (its only tab: emptied, a new tab again), no window opened for it
    await other.evaluate((tab) => (window as unknown as Desktop).agApp.tabIn(tab), id);
    await expect(page.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(0, { timeout: 10_000 });
    await page.mouse.move((await page.evaluate(() => window.innerWidth)) + 150, b.y + 200, { steps: 4 });
    await page.mouse.up();
    await until(async () => (await allWindows(app)).length === 2, 10_000); // the app's and the other: nothing else
  } finally {
    await pointerAt(app, null).catch(() => {});
    await app.close();
  }
});

/** A link to `href` in `agent`'s Chat, as Chat draws one, clicked -- its Browser's panel closed first (shown above its
 * actor: a link would open there). */
async function linkClicked(page: Page, href: string): Promise<void> {
  await alone(page, agent);
  const panel = page.locator("#top-row .app-pane[data-app=browser]");
  await expect(panel).toHaveCount(1, { timeout: 30_000 });
  await closePanel(page, panel);
  await expect(panel).toHaveCount(0);
  await chat(page)
    .locator("#pane-here")
    .evaluate((here, h) => {
      const ag = (window as unknown as { agChat: { ui: { markdown: (t: string) => HTMLElement } } }).agChat;
      const box = ag.ui.markdown(`See [the page](${h}).`);
      box.id = "said-linked";
      Object.assign(box.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
      here.append(box);
    }, href);
  await chat(page).locator("#said-linked a").click();
}
/** The app's window of its own, as the app has it: whether it can be in full screen, and its content's bounds. */
const ownWindow = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows().find((x) => x.webContents.getURL().includes("?window="))!;
    return { able: w.isFullScreenable(), content: w.getContentBounds() };
  });
/** The app's window taken as in full screen, or not (macOS's own can't be had out of sight: its Space would take the
 * screen): what the app reads, and 'leave-full-screen' as it leaves. */
const mainFull = (app: ElectronApplication, full: boolean) =>
  app.evaluate(({ BrowserWindow }, f) => {
    const w = BrowserWindow.getAllWindows().find((x) => /^http.*\/$/.test(x.webContents.getURL()))!;
    w.isFullScreen = () => f;
    if (!f) w.emit("leave-full-screen");
  }, full);

/** `able`: whether it could be in full screen as it was shown (29.8: one opened over a window in full screen, not). */
type Opening = { cover?: { color: string; bounds: Electron.Rectangle }; drawn?: string; able?: boolean };

/** (29.7, 29.5) For each new window, read its cover when the desktop app shows it, then read the panels in sight as the
 * cover comes off. A panel not drawn yet has a ":drawing" suffix ("" none laid out yet; "?" not read). */
async function uncoveredAs(app: ElectronApplication): Promise<() => Promise<Opening[]>> {
  await app.evaluate(({ app: a, WebContentsView }) => {
    type Seen = Opening & { w: Electron.BrowserWindow };
    const g = globalThis as unknown as { agSeen: Seen[] };
    g.agSeen = [];
    const plain = (v: Electron.View) => !(v instanceof WebContentsView);
    a.on("browser-window-created", (_e, w) => {
      const seen: Seen = { w };
      g.agSeen.push(seen);
      const show = w.show.bind(w);
      w.show = () => {
        // Unseen Electron tests use showInactive(), which can omit the native show event on macOS.
        const cover = w.contentView.children.find(plain);
        if (cover && !seen.cover) seen.cover = { color: w.getBackgroundColor(), bounds: cover.getBounds() };
        seen.able ??= w.isFullScreenable();
        show();
      };
      const view = w.contentView;
      const remove = view.removeChildView.bind(view);
      view.removeChildView = (v: Electron.View) => {
        if (plain(v) && seen.drawn === undefined) {
          seen.drawn = "?";
          void w.webContents
            .executeJavaScript(
              `[...document.querySelectorAll(".app-pane")].filter((p) => p.checkVisibility({ visibilityProperty: true }))
                .map((p) => p.dataset.app + (p.classList.contains("drawing") ? ":drawing" : "")).join(" ")`,
            )
            .then(
              (got: string) => (seen.drawn = got),
              () => {},
            );
        }
        remove(v);
      };
    });
  });
  return () =>
    app.evaluate(() =>
      (globalThis as unknown as { agSeen: (Opening & { w: Electron.BrowserWindow })[] }).agSeen
        .filter((s) => !s.w.isDestroyed() && s.w.webContents.getURL().includes("?window="))
        .map((s) => ({ cover: s.cover, drawn: s.drawn, able: s.able })),
    );
}
/** The app's window put at the top left of its display's work area, `share` of it wide and high -> its bounds. */
const mainAt = (app: ElectronApplication, share: number) =>
  app.evaluate(
    ({ BrowserWindow, screen }, s) => {
      const w = BrowserWindow.getAllWindows().find((x) => /^http.*\/$/.test(x.webContents.getURL()))!;
      const area = screen.getDisplayMatching(w.getBounds()).workArea;
      w.setBounds({ x: area.x, y: area.y, width: Math.round(area.width * s), height: Math.round(area.height * s) });
      return w.getBounds();
    },
    share,
  );
/** The app's window of its own's bounds (the window's, not its content's). */
const ownBounds = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()
      .find((x) => x.webContents.getURL().includes("?window="))!
      .getBounds(),
  );
/** (29.7) A window opened from a menu or a link where a browser's new window goes: as big as the app's window `from`,
 * 24 points down and right of it. */
const besides = (got: Electron.Rectangle, from: Electron.Rectangle) => {
  for (const [k, by] of [
    ["x", 24],
    ["y", 24],
    ["width", 0],
    ["height", 0],
  ] as const)
    expect(Math.abs(got[k] - (from[k] + by))).toBeLessThanOrEqual(2);
};

test("a Browser link window starts with the Lighthouse theme even when the system is light", async () => {
  expect((await ask("/api/apps/settings", { app: "browser", links: "window" })).links).toBe("window");
  const { app, page } = await launch();
  try {
    await app.evaluate(({ nativeTheme }) => {
      nativeTheme.themeSource = "light";
    });
    await page.evaluate(() => localStorage.setItem("ag-platform-theme", "dark"));
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    const background = await page.locator("html").evaluate((el) => getComputedStyle(el).getPropertyValue("--page").trim());
    const seen = await uncoveredAs(app);
    await linkClicked(page, `${site}linked`);
    const other = await ownPage(app);
    const [{ cover }] = await seen();
    expect(cover?.color.toLowerCase()).toBe(background.toLowerCase());
    expect(cover?.bounds.width).toBeGreaterThan(0);
    expect(cover?.bounds.height).toBeGreaterThan(0);
    await expect(other.locator("html")).toHaveAttribute("data-theme", "dark");
  } finally {
    await app.close();
  }
});

test("a web page's link, the Browser's links set to a new window: its panel in a window of its own, at that page", async () => {
  expect((await ask("/api/apps/settings", { app: "browser", links: "window" })).links).toBe("window");
  const { app, page } = await launch();
  try {
    // (most of its display, room below and right of it: the tests before may leave it small)
    const from = await mainAt(app, 0.9);
    const seen = await uncoveredAs(app);
    await linkClicked(page, `${site}linked`);
    const other = await ownPage(app);
    await expect(other.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(1, { timeout: 30_000 });
    // (29.7) shown at once, its page covered till drawn (29.5): the Browser's panel and the list's laid out and drawn
    // as the cover goes
    await until(async () => (await seen()).some((s) => s.drawn !== undefined && s.drawn !== "?"), 10_000);
    const [first] = await seen();
    expect(first.cover).toBeDefined();
    expect(first.drawn!.split(" ")).toEqual(expect.arrayContaining(["browser", "sidebar"]));
    expect(first.drawn).not.toContain(":drawing");
    // handed the link there: its page at it, drawn over its panel in that window
    await until(
      async () => !!own(await windowsOf(app))?.pages.some((p) => p.url === `${site}linked` && p.visible),
      30_000,
    ).catch(async (e) => {
      console.log("windows:", JSON.stringify(await windowsOf(app)));
      throw e;
    });
    await expect(page.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(0); // not in the app's window
    await expect(page.locator("#pane-here")).toBeVisible(); // where its actor stays
    // in its own window, the panel alone: its actor -- of its task, the page's first -- out of sight there (`shut`)
    await expect(other.locator("#pane-here")).toBeHidden();
    await expect(other.locator("#top-row .app-pane[data-app=browser]")).toBeVisible();
    // (29.7) as a browser's new window: as big as the app's window, a little down and right of it; able to be in
    // full screen, as any window
    expect((await ownWindow(app)).able).toBe(true);
    besides(await ownBounds(app), from);
  } finally {
    await ask("/api/apps/settings", { app: "browser", links: "here" }).catch(() => {});
    await app.close();
  }
});

test("a link clicked in a window in full screen: its window opened over that one, then able to be in full screen", async () => {
  expect((await ask("/api/apps/settings", { app: "browser", links: "window" })).links).toBe("window");
  const { app, page } = await launch();
  try {
    const from = await mainAt(app, 0.7);
    await mainFull(app, true);
    const seen = await uncoveredAs(app);
    await linkClicked(page, `${site}linked`);
    const other = await ownPage(app);
    await expect(other.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(1, { timeout: 30_000 });
    // shown unable to be in full screen (macOS: opened in that window's Space, over it), (29.8) able once in sight
    await until(async () => (await seen()).some((s) => s.able !== undefined), 10_000);
    expect((await seen())[0].able).toBe(false);
    expect((await ownWindow(app)).able).toBe(true);
    besides(await ownBounds(app), from); // (as big as that window out of full screen: its normal bounds)
  } finally {
    await ask("/api/apps/settings", { app: "browser", links: "here" }).catch(() => {});
    await app.close();
  }
});

test("closed in full screen: out of full screen before it is hidden, back in it as its Dock icon shows it", async () => {
  test.skip(process.platform !== "darwin", "closing the main window hides it on a Mac alone");
  const { app } = await launch();
  /** The main window: whether it shows, and what it was asked of full screen (played: macOS's own would take the screen). */
  const state = () =>
    app.evaluate(({ BrowserWindow }) => {
      const w = BrowserWindow.getAllWindows().find((x) => /^http.*\/$/.test(x.webContents.getURL()))!;
      return { visible: w.isVisible(), asked: (w as unknown as { agAsked: string[] }).agAsked };
    });
  try {
    await app.evaluate(({ BrowserWindow }) => {
      const w = BrowserWindow.getAllWindows().find((x) => /^http.*\/$/.test(x.webContents.getURL()))!;
      const asked: string[] = ((w as unknown as { agAsked: string[] }).agAsked = []);
      w.setFullScreen = (f) => void asked.push(f ? "full" : "unfull");
    });
    await mainFull(app, true);
    const close = () =>
      app.evaluate(({ BrowserWindow }) =>
        BrowserWindow.getAllWindows()
          .find((x) => /^http.*\/$/.test(x.webContents.getURL()))!
          .close(),
      );
    await close();
    await close(); // (pressed again on its way out)
    expect(await state()).toEqual({ visible: true, asked: ["unfull"] }); // never hidden in its Space: it would stay, black
    await mainFull(app, false);
    await until(async () => !(await state()).visible, 5_000);
    await app.evaluate(({ app: a }) => void a.emit("activate")); // its Dock icon
    await until(async () => (await state()).visible, 5_000);
    expect((await state()).asked).toEqual(["unfull", "full"]);
  } finally {
    await app.close();
  }
});

test("no model set: Settings opened in the app's window alone, never in front of what a window of its own shows", async () => {
  const config = path.join(home, "config.toml");
  const was = readFileSync(config, "utf8");
  writeFileSync(config, was.replace('model = "claude-code/haiku"', 'model = ""'));
  const { app, page } = await launch();
  try {
    await expect(page.locator("#cfg-flag")).toBeVisible({ timeout: 30_000 }); // "No model set", by the logo
    await expect(page.locator(".lay-tabs:visible .lay-tab", { hasText: "Settings" })).toHaveCount(1, { timeout: 30_000 });
    // a window of its own asked for the actor's pane, as its menu's "Open in new window" asks (whatever the app's
    // window shows of it now: the tests before leave it as they leave it)
    const t = await taskOf(agent);
    const spec = { kind: "item", group: "g", item: agent, task: t === undefined ? `g\u0000${agent}` : `g\u0000t${t}` };
    expect(
      await page.evaluate(
        (s) =>
          (
            window as unknown as { agApp: { openWindow: (s: unknown, at: unknown) => Promise<boolean> } }
          ).agApp.openWindow(s, { x: 40, y: 40, w: 800, h: 600 }),
        spec,
      ),
    ).toBe(true);
    const other = await ownPage(app);
    await expect(chat(other).locator("#pane-here > .pane-top")).toBeVisible({ timeout: 30_000 });
    await expect(other.locator("#cfg-flag")).toBeVisible({ timeout: 30_000 }); // said there too
    await new Promise((r) => setTimeout(r, 3000)); // (past where it would have opened Settings: its apps read)
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(1); // what it was opened for alone
    await expect(chat(other).locator("#pane-here > .pane-top")).toBeVisible();
    // the app's window's Settings tab closed (Close Tab, the tab shown), so the tests after find what they left
    await app.evaluate(({ BrowserWindow }) => {
      BrowserWindow.getAllWindows()
        .find((w) => /^http.*\/$/.test(w.webContents.getURL()))
        ?.webContents.send("ag:key", "closeTab");
    });
    await expect(page.locator(".lay-tabs:visible .lay-tab", { hasText: "Settings" })).toHaveCount(0);
  } finally {
    writeFileSync(config, was);
    await app.close();
  }
});

test("its code built again: the app relaunches once the user lets go, its window kept with its tabs, opened again at its start", async () => {
  const { app, page } = await launch();
  const extra = path.join(DESKTOP, "dist", "zz-e2e-rebuilt.js"); // (a build's change, as `pnpm build` would make one)
  let userData = "";
  try {
    // its relaunch played: told, not done (the test's Playwright holds this process)
    userData = await app.evaluate(({ app: a }) => {
      const g = globalThis as { relaunched?: number; played?: { relaunch: typeof a.relaunch; quit: typeof a.quit } };
      g.relaunched = 0;
      g.played = { relaunch: a.relaunch, quit: a.quit };
      a.relaunch = () => void (g.relaunched = (g.relaunched || 0) + 1);
      a.quit = () => {};
      return a.getPath("userData");
    });
    const relaunched = () => app.evaluate(() => (globalThis as { relaunched?: number }).relaunched || 0);
    await alone(page, agent);
    await chat(page).locator("#pane-here > .pane-top").click({ button: "right" });
    await page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: "Open in new window" }).click();
    const other = await ownPage(app);
    await keyInOwn(app, "newTab"); // (29.3: a second tab in it, kept with it)
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(2);
    // the user holding the mouse's button in the page (a drag): built meanwhile, no relaunch yet
    const bar = (await page.locator("#tab-slot").boundingBox())!;
    await page.mouse.move(bar.x + bar.width - 20, bar.y + bar.height / 2);
    await page.mouse.down();
    writeFileSync(extra, "// rebuilt\n");
    await new Promise((r) => setTimeout(r, 3500)); // (past the build's settling)
    expect(await relaunched()).toBe(0);
    await page.mouse.up(); // let go: relaunched
    await until(async () => (await relaunched()) === 1, 10_000);
    const kept = JSON.parse(readFileSync(path.join(userData, "reopen.json"), "utf8")) as {
      items: { of: string; spec: { kind: string; layout: string } }[];
    };
    expect(kept.items.map((i) => [i.of, i.spec.kind])).toEqual([["", "kept"]]); // its layout as it is
    expect(kept.items[0].spec.layout).toContain(agent);
  } finally {
    rmSync(extra, { force: true });
    // (the app's own quit back, for the test's close)
    await app
      .evaluate(({ app: a }) => {
        const g = globalThis as { played?: { relaunch: typeof a.relaunch; quit: typeof a.quit } };
        if (g.played) Object.assign(a, g.played);
      })
      .catch(() => {});
    await app.close();
  }
  // started again (as the relaunch would): its item's window opened again, the list taken
  const again = await launch();
  try {
    const other = await ownPage(again.app);
    await expect(other.locator(".lay-tabs:visible .lay-tab")).toHaveCount(2, { timeout: 30_000 }); // both its tabs
    expect(existsSync(path.join(userData, "reopen.json"))).toBe(false);
  } finally {
    await again.app.close();
  }
});
