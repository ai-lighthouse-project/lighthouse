// Several Browsers of one task in the app (features/layout/panes.js's TASKS): an actor attached to two Browsers, opened, shows both
// panels above it -- each Browser's tab a native page kept over its own panel's screen, both shown at once.
import { _electron as electron, expect, test, type ElectronApplication, type Page } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { appsEnv, BROWSER_APP, NO_BROWSER_APP } from "./apps.ts";
import { appWindow, chat, ONE_PROCESS, platformShown, sidebar, sidebarCard, sidebarPopup } from "./page.ts";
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
let agent = "";
let otherAgent = "";
const keys: string[] = [];
let platform: ChildProcess | null = null;
let siteServer: http.Server | null = null;
// a page of noise over the whole window: a PNG of it as big as one can be
const HEAVY = `<!doctype html><title>Heavy</title><style>html,body{margin:0}canvas{display:block}</style><canvas></canvas><script>
const c = document.querySelector("canvas"), r = devicePixelRatio;
c.width = 2400 * r; c.height = 1600 * r; c.style.width = "2400px"; c.style.height = "1600px";
const x = c.getContext("2d"), im = x.createImageData(c.width, c.height);
const d = new Uint32Array(im.data.buffer);
for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 0xffffff) | 0xff000000;
x.putImageData(im, 0, 0);
</script>`;

function env(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (v !== undefined) out[k] = v;
  for (const k of ["LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_STUB_HARNESS", "ANTHROPIC_BASE_URL"]) delete out[k];
  out.LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM = "1"; // its agent daemon stopped with the test's platform
  Object.assign(out, appsEnv(true)); // no index of apps; the Browser app (e2e/apps.ts)
  return out;
}
const ports = portsOf("tasks");
/** Each app's panel's origin, as the platform lists it: a port of the app's own (application_layer/server/
 * app_ports.py), kept in the home. */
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
      { host: "127.0.0.1", port: at, path: route, method: data === undefined ? "GET" : "POST",
        headers: { "content-type": "application/json", origin: `http://${host}`, host } },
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
/** The task item `c` is in, as the home's tree has it (its `items`: {item: "task:<n>" | "folder:<n>"}); none, undefined. */
async function taskOf(c: string): Promise<number | undefined> {
  const node = (((await ask("/api/home")).items || {}) as Record<string, string>)[c];
  return node && node.startsWith("task:") ? Number(node.slice("task:".length)) : undefined;
}
/** The list's row of actor `c` (the Sidebar's, in its frame): its task's, as the server keeps it (an actor and the
 * Browsers it works with, one task: the platform's task_links.py), else its own. */
/** (DESIGN.md 44.8) The App agents folder opened in the list, where an app's own agent's task is: its rows shown. */
async function appAgentsOpen(page: Page): Promise<void> {
  const caret = sidebar(page)
    .locator("#agents .folder-line", { has: sidebar(page).locator(".fname", { hasText: /^App agents$/ }) })
    .locator(".fbtn");
  if ((await caret.count()) && (await caret.first().getAttribute("aria-expanded")) === "false") await caret.first().click();
}
async function rowOf(page: Page, c: string) {
  const t = await taskOf(c);
  if (t !== undefined) await appAgentsOpen(page);
  const row = sidebar(page).locator(t === undefined ? `#agents .agent[data-key$="${c}"]` : `#agents .agent.task[data-key$="/task:${t}"]`);
  if (t !== undefined) await expect(row.first()).toBeVisible();
  return row;
}
/** Actor `c`'s task shown alone in the tab shown: its row ⌥-clicked (a plain click on a task shown already only puts it
 * in focus; on one shown nowhere, it opens in a tab of its own: the platform's screen tabs, features/layout/tabs.ts). */
const alone = async (page: Page, c: string) => (await rowOf(page, c)).click({ modifiers: ["Alt"] });
/** The app's native pages: each one's address, whether it shows, and where. */
const pagesOf = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].contentView.children.map((v) => {
      const wc = (v as Electron.WebContentsView).webContents;
      return { url: wc.getURL(), visible: v.getVisible(), bounds: v.getBounds() };
    }),
  );

/** The shown native page at `url`: its own size (innerWidth x innerHeight) and its view's. */
const sizeOf = (app: ElectronApplication, url: string) =>
  app.evaluate(async ({ BrowserWindow }, url) => {
    for (const v of BrowserWindow.getAllWindows()[0].contentView.children) {
      const wc = (v as Electron.WebContentsView).webContents;
      if (!v.getVisible() || !wc || wc.getURL() !== url) continue;
      const [w, h] = (await wc.executeJavaScript("[innerWidth, innerHeight]")) as number[];
      return { page: { width: w, height: h }, view: v.getBounds() };
    }
    return null;
  }, url);
type Box = { width: number; height: number };
/** That page shown, its view as `wanted` (by default, any), laid out at its view's size: drawn over its whole pane, no
 * more, no less. */
async function fits(app: ElectronApplication, url: string, what: string, wanted = (_: Box) => true): Promise<Box> {
  let last: Awaited<ReturnType<typeof sizeOf>> = null;
  await until(async () => {
    last = await sizeOf(app, url);
    return !!last && wanted(last.view) && last.page.width === last.view.width && last.page.height === last.view.height;
  }, 10_000).catch(async () => {
    const pages = JSON.stringify(await pagesOf(app));
    throw new Error(`${what}: the page is ${JSON.stringify(last?.page)}, its view ${JSON.stringify(last?.view)}; the pages: ${pages}`);
  });
  return last!.view;
}
/** The app's window made `by` px narrower (its size is kept for the next run: made wider again after). */
const narrower = (app: ElectronApplication, by: number) =>
  app.evaluate(({ BrowserWindow }, by) => {
    const w = BrowserWindow.getAllWindows()[0];
    const [cw, ch] = w.getContentSize();
    w.setContentSize(cw - by, ch);
  }, by);
/** The app, its window in front (one behind others gets no new sizes until it is in front: Chromium's occlusion); its
 * frames in one process (page.ts's ONE_PROCESS: the Sidebar's rows hovered, and left) unless `apart` -- a test of when
 * a native page is hidden, which a page of noise sharing the platform's process would slow. */
async function launchInFront(apart = false): Promise<{ app: ElectronApplication; page: Page }> {
  const args = [DESKTOP, ...(apart ? [] : [ONE_PROCESS]), "--home", home, "--port", String(port)];
  const app = await electron.launch({ args, env: env() });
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
  scratch = mkdtempSync("/tmp/agm-");
  home = path.join(scratch, "home");
  const root = path.join(scratch, "site");
  mkdirSync(home);
  mkdirSync(root);
  configureHome(PYTHON, REPO, env(), home, true);
  writeFileSync(path.join(root, "one.html"), "<!doctype html><title>One</title><h1>One</h1>");
  writeFileSync(path.join(root, "two.html"), "<!doctype html><title>Two</title><h1>Two</h1>");
  siteServer = http.createServer((req, res) => {
    res.setHeader("content-type", "text/html");
    const u = req.url || "";
    res.end(u.includes("heavy") ? HEAVY : u.includes("two") ? "<!doctype html><title>Two</title><h1>Two</h1>" : "<!doctype html><title>One</title><h1>One</h1>");
  });
  await new Promise<void>((r) => siteServer!.listen(ports.site, "127.0.0.1", r));
  site = `http://127.0.0.1:${(siteServer.address() as AddressInfo).port}/`;
  port = await ports.platform();
  ports.keepApps(home);
  // the stub in every harness's place: nothing real run; the platform's control routes on (serve.py's
  // LIGHTHOUSE_SERVE_TEST_CONTROL): an agent put with an app or taken from it as an app does (DESIGN.md step 44)
  const stubbed = { ...env(), LIGHTHOUSE_STUB_HARNESS: "1", LIGHTHOUSE_SERVE_TEST_CONTROL: "1" };
  platform = spawn(PYTHON, ["-m", "lighthouse.testing.serve", "--home", home, "--as-is", "--port", String(port)], { cwd: REPO, env: stubbed,
    stdio: process.env.AG_E2E_DEBUG ? ["ignore", "inherit", "inherit"] : "ignore" });
  await until(async () => (await ask("/api/home").catch((): Record<string, unknown> => ({}))).home === home);
  // gatherer g's database, made once the home's database service runs -- the platform's supervisor's: since step 38.4
  // the context side's connections go through it, so a fresh home has none to make it before the platform starts
  execFileSync(PYTHON, ["-c", "from lighthouse.agents.context.building import home\nhome().manager('g').init('g')"], {
    cwd: REPO,
    env: { ...env(), LIGHTHOUSE_HOME: home },
  });
  // a Browser with an agent of its own, and a second Browser attached to that agent too
  const made = systemCall(PYTHON, REPO, stubbed, port, "apps.start", { app: "browser", group: "g", cwd: root, harness: "claude" });
  keys.push(String((made.instance as { id: string }).id));
  agent = String((made.session as { session_id: string }).session_id);
  const second = await ask("/api/apps/open", { app: "browser", gatherer: "g", folder: root });
  keys.push(String(second.id));
  expect((await ask("/_test/attach", { gatherer: "g", instance: second.id, channel: agent })).attached).toBe(true);
  expect(keys[0]).not.toBe(keys[1]);
  // another actor with a Browser of its own, on a blank tab
  const other = systemCall(PYTHON, REPO, stubbed, port, "apps.start", { app: "browser", group: "g", cwd: root, harness: "claude" });
  keys.push(String((other.instance as { id: string }).id));
  otherAgent = String((other.session as { session_id: string }).session_id);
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

test("an agent with two Browsers opened: both panels above it, each one's page shown over its own", async () => {
  const app = await electron.launch({ args: [DESKTOP, ONE_PROCESS, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  let page: Page | null = null;
  try {
    page = await appWindow(app, port);
    await platformShown(page, port);
    await alone(page, agent); // its task: both its Browsers above it
    const panels = page.locator("#top-row .app-pane[data-app=browser]");
    await expect(panels).toHaveCount(2);
    await expect(panels.nth(0).frameLocator("iframe").locator(".bw-stage")).toBeVisible();
    await expect(panels.nth(1).frameLocator("iframe").locator(".bw-stage")).toBeVisible();
    // each its own page
    expect((await ask(`/api/w/g/${keys[0]}/nav`, { url: `${site}one` }, "browser")).done).toBe(`${site}one`);
    expect((await ask(`/api/w/g/${keys[1]}/nav`, { url: `${site}two` }, "browser")).done).toBe(`${site}two`);
    await until(async () => {
      const shown = (await pagesOf(app)).filter((p) => p.visible && p.bounds.width > 50 && p.bounds.height > 50);
      return shown.some((p) => p.url.endsWith("one")) && shown.some((p) => p.url.endsWith("two"));
    }, 30_000).catch(async (e) => {
      console.log("pages:", JSON.stringify(await pagesOf(app)));
      for (let i = 0; i < 2; i++) {
        const b = await panels.nth(i).boundingBox();
        console.log(`panel ${i}:`, JSON.stringify(b));
      }
      throw e;
    });
    const pages = (await pagesOf(app)).filter((p) => p.visible);
    const one = pages.find((p) => p.url.endsWith("one"))!.bounds, two = pages.find((p) => p.url.endsWith("two"))!.bounds;
    expect(one.x + one.width <= two.x || two.x + two.width <= one.x).toBe(true); // side by side, not over one another
  } finally {
    await app.close();
  }
});

test("an agent with two Browsers opened beside another's Browser (⌘), then on its own: its pages shown each time", async () => {
  const app = await electron.launch({ args: [DESKTOP, ONE_PROCESS, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  const shown = async () => (await pagesOf(app)).filter((p) => p.visible && p.bounds.width > 50 && p.bounds.height > 50).map((p) => p.url);
  const both = async () => { const s = await shown(); return s.some((u) => u.endsWith("one")) && s.some((u) => u.endsWith("two")); };
  try {
    const page = await appWindow(app, port);
    await platformShown(page, port);
    const panels = page.locator("#top-row .app-pane[data-app=browser]");
    await alone(page, otherAgent); // the other actor: its Browser alone
    await expect(panels).toHaveCount(1);
    await (await rowOf(page, agent)).click({ modifiers: [process.platform === "darwin" ? "Meta" : "Control"] }); // beside it: its two
    await expect(panels).toHaveCount(3);
    await until(both, 30_000).catch(async (e) => { console.log("after ⌘:", JSON.stringify(await pagesOf(app))); throw e; });
    await alone(page, otherAgent); // back to the other: its Browser alone
    await expect(panels).toHaveCount(1);
    await alone(page, agent); // the two-Browser actor alone: its pages shown again
    await expect(panels).toHaveCount(2);
    await until(both, 30_000).catch(async (e) => { console.log("again:", JSON.stringify(await pagesOf(app))); throw e; });
  } finally {
    await app.close();
  }
});

test("its pages shown again after the page is reloaded, and after the platform restarts under the open app", async () => {
  const app = await electron.launch({ args: [DESKTOP, ONE_PROCESS, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  const shown = async () => (await pagesOf(app)).filter((p) => p.visible && p.bounds.width > 50 && p.bounds.height > 50).map((p) => p.url);
  const both = async () => { const s = await shown(); return s.some((u) => u.endsWith("one")) && s.some((u) => u.endsWith("two")); };
  try {
    const page = await appWindow(app, port);
    await platformShown(page, port);
    const panels = page.locator("#top-row .app-pane[data-app=browser]");
    await alone(page, agent);
    await expect(panels).toHaveCount(2);
    await until(both, 30_000);
    await page.reload(); // ⌘R
    await platformShown(page, port);
    await expect(panels).toHaveCount(2);
    await until(both, 30_000).catch(async (e) => { console.log("after reload:", JSON.stringify(await pagesOf(app))); throw e; });
    await alone(page, otherAgent);
    await alone(page, agent);
    await until(both, 30_000).catch(async (e) => { console.log("after reload, switched:", JSON.stringify(await pagesOf(app))); throw e; });
    // the platform restarted, the app left open (it links to the new one)
    const gone = new Promise((r) => platform!.once("exit", r));
    platform!.kill();
    await gone;
    const stubbed = { ...env(), LIGHTHOUSE_STUB_HARNESS: "1", LIGHTHOUSE_SERVE_TEST_CONTROL: "1" }; // (as before: beforeAll)
    platform = spawn(PYTHON, ["-m", "lighthouse.testing.serve", "--home", home, "--as-is", "--port", String(port)], { cwd: REPO, env: stubbed,
      stdio: process.env.AG_E2E_DEBUG ? ["ignore", "inherit", "inherit"] : "ignore" });
    await until(async () => (await ask("/api/home").catch((): Record<string, unknown> => ({}))).home === home);
    await page.reload();
    await platformShown(page, port);
    await alone(page, otherAgent);
    await alone(page, agent);
    await expect(panels).toHaveCount(2);
    await until(both, 30_000).catch(async (e) => { console.log("after restart:", JSON.stringify(await pagesOf(app))); throw e; });
  } finally {
    await app.close();
  }
});

// An actor's Browser shown again at another size than its pane had when it was hidden (here the window made narrower
// while another actor showed; as often the chat minimized or shown under it in another task), its actor's row clicked
// in the list -- its hover card over the pane as it comes back, so the app pictures the page meanwhile: the page then
// follows its pane's resizes, the chat minimized and shown again under it. (Chrome put back the hidden page's emulation
// once the picture was made, after the page showed: browsers.ts's `reemulate`.)
test("a Browser shown again at another size keeps up with its pane: the chat minimized and shown under it", async () => {
  const { app, page } = await launchInFront();
  const url = `${site}one`;
  let narrowed = false;
  try {
    const panels = page.locator("#top-row .app-pane[data-app=browser]");
    await alone(page, otherAgent);
    await expect(panels).toHaveCount(1);
    expect((await ask(`/api/w/g/${keys[2]}/nav`, { url }, "browser")).done).toBe(url);
    const first = await fits(app, url, "shown");
    await alone(page, agent);
    await expect(panels).toHaveCount(2);
    await narrower(app, 200);
    narrowed = true;
    await alone(page, otherAgent);
    await expect(panels).toHaveCount(1);
    const again = await fits(app, url, "shown again, narrower", (v) => v.width < first.width);
    await chat(page).locator("button[aria-label='Minimize the chat']:visible").first().click();
    await fits(app, url, "the chat minimized", (v) => v.height > again.height + 100);
    await chat(page).locator("#main > .chat.mini button.mini-me").click();
    await fits(app, url, "the chat shown again", (v) => v.height === again.height);
  } finally {
    if (narrowed) await narrower(app, -200).catch(() => {});
    await app.close();
  }
});

// The same, with nothing but a card of the platform's over the pane as the Browser comes back at its new size, gone
// while the app is still picturing the page: the page then follows its pane's resizes.
test("a Browser shown while its still picture is being taken keeps up with its pane: the chat minimized under it", async () => {
  const { app, page } = await launchInFront();
  const url = `${site}two`;
  let narrowed = false;
  try {
    const panels = page.locator("#top-row .app-pane[data-app=browser]");
    await alone(page, otherAgent);
    await expect(panels).toHaveCount(1);
    expect((await ask(`/api/w/g/${keys[2]}/nav`, { url }, "browser")).done).toBe(url);
    await fits(app, url, "shown");
    const pane = (await panels.first().boundingBox())!;
    await alone(page, agent);
    await expect(panels).toHaveCount(2);
    await narrower(app, 200);
    narrowed = true;
    // a card over where its pane comes back (its actor's own hover card kept away): the page's picture asked for
    await page.evaluate((b) => {
      const d = document.createElement("div");
      d.id = "e2e-cover";
      Object.assign(d.style, { position: "fixed", left: `${b.x}px`, top: `${b.y}px`, width: `${b.width}px`,
        height: `${b.height}px`, zIndex: "99999", background: "rgba(128,128,128,0.2)" });
      document.body.append(d);
    }, pane);
    await alone(page, otherAgent);
    await page.mouse.move(pane.x + pane.width / 2, pane.y + pane.height + 150); // (off the list: no hover card)
    await expect(panels).toHaveCount(1);
    await until(async () => (await pagesOf(app)).some((p) => p.url === url && !p.visible), 5_000); // under its picture
    await new Promise((r) => setTimeout(r, 300));
    await page.evaluate(() => document.getElementById("e2e-cover")?.remove()); // the card gone: the page shown
    const shown = await fits(app, url, "shown after the card went", (v) => v.width < pane.width);
    await new Promise((r) => setTimeout(r, 3500)); // (its picture made by now: PICTURE_WAIT)
    await chat(page).locator("button[aria-label='Minimize the chat']:visible").first().click();
    await fits(app, url, "the chat minimized", (v) => v.height > shown.height + 100);
  } finally {
    if (narrowed) await narrower(app, -200).catch(() => {});
    await app.close();
  }
});

// The list hidden, the pointer on the page's left edge: the list slides out over the panes -- over a Browser's page, in
// the app, only once that page is out of sight under its picture (features/apps/native.ts's onceUncovered), not under it
// while the picture is made. A page of noise: its picture slow to make (a PNG of it is big), as a page of photos is.
test("the hidden list slides out over a Browser's page, never under it: the page out of sight first", async () => {
  const { app, page } = await launchInFront(true);
  const url = `${site}heavy`;
  try {
    await alone(page, agent);
    await expect(page.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(2);
    expect((await ask(`/api/w/g/${keys[0]}/nav`, { url }, "browser")).done).toBe(url);
    await until(async () => (await pagesOf(app)).some((p) => p.visible && p.url === url), 30_000);
    await page.locator(".lb-hide:visible").click(); // the list hidden: the panes the window's whole width
    await expect(page.locator("html.list-hidden")).toHaveCount(1);
    await until(async () => (await pagesOf(app)).some((p) => p.visible && p.url === url && p.bounds.x < 40), 10_000);
    await new Promise((r) => setTimeout(r, 500)); // (its noise drawn)
    // when each page is hidden (the app), and when the list starts out (the platform): one clock, the machine's
    await app.evaluate(({ BrowserWindow }) => {
      const g = globalThis as unknown as { hid: { url: string; at: number }[] };
      g.hid = [];
      for (const v of BrowserWindow.getAllWindows()[0].contentView.children) {
        const set = v.setVisible.bind(v);
        v.setVisible = (on: boolean) => {
          if (!on && v.getVisible()) g.hid.push({ url: (v as Electron.WebContentsView).webContents.getURL(), at: Date.now() });
          set(on);
        };
      }
    });
    await page.evaluate(() => {
      const w = window as unknown as { peekAt?: number };
      new MutationObserver(() => {
        if (!w.peekAt && document.documentElement.classList.contains("list-peek")) w.peekAt = Date.now();
      }).observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    });
    const bar = (await page.locator("#top-totals").boundingBox())!;
    const asked = await page.evaluate(() => Date.now());
    await page.mouse.move(3, bar.y + bar.height + 200); // on the edge
    await expect(page.locator("html.list-peek")).toHaveCount(1);
    const out = await page.evaluate(() => (window as unknown as { peekAt: number }).peekAt);
    const hid = await app.evaluate(() => (globalThis as unknown as { hid: { url: string; at: number }[] }).hid);
    const at = hid.find((h) => h.url === url)?.at;
    console.log(`the list out ${out - asked} ms after the pointer came; the page hidden ${at === undefined ? "never" : `${out - at} ms before`}`);
    expect(at, `the page under the list hidden: ${JSON.stringify(hid)}`).toBeDefined();
    expect(at!, "the page hidden before the list starts out").toBeLessThanOrEqual(out);
  } finally {
    await page.evaluate(() => localStorage.removeItem("ag-platform-list-hidden")).catch(() => {});
    await app.close();
  }
});

// The rail's hover cards over the Browsers shown above the panes: the pages covered while one shows -- each a still
// picture in its place -- as for anything of the platform's over them: a task's card, which the pointer can go onto,
// and an actor's, which the pointer passes through (pointer-events: none), so that no look at what is at a point finds
// it. (Last here: it takes the other actor out of its task.)
test("a hover card in the rail over the Browsers: the pages under it covered while it shows, an agent's as a task's", async () => {
  const { app, page } = await launchInFront();
  const shown = async () => (await pagesOf(app)).filter((p) => p.visible && /\/(one|two)$/.test(p.url));
  try {
    await alone(page, agent);
    await expect(page.locator("#top-row .app-pane[data-app=browser]")).toHaveCount(2);
    expect((await ask(`/api/w/g/${keys[0]}/nav`, { url: `${site}one` }, "browser")).done).toBe(`${site}one`);
    expect((await ask(`/api/w/g/${keys[1]}/nav`, { url: `${site}two` }, "browser")).done).toBe(`${site}two`);
    await until(async () => (await shown()).length === 2, 30_000);
    await sidebar(page).locator("#agents .lb-fold").click(); // the list folded into the rail
    const card = sidebarPopup(page); // (the Sidebar's hover card: a popup of its own, over the page)
    const panels = (await page.locator("#top-row .app-pane[data-app=browser]").first().boundingBox())!;
    const hovered = async (tile: ReturnType<Page["locator"]>, what: string) => {
      await tile.hover();
      await expect(sidebarCard(page)).toBeVisible();
      const c = (await card.boundingBox())!; // (the window's pixels: the platform at zoom 1)
      const under = (b: Electron.Rectangle) => c.x < b.x + b.width && c.x + c.width > b.x && c.y < b.y + b.height && c.y + c.height > b.y;
      const pages = (await pagesOf(app)).filter((p) => /\/(one|two)$/.test(p.url) && under(p.bounds));
      expect(pages.length, `${what}: its card over a page`).toBeGreaterThan(0);
      await until(async () => !(await shown()).some((p) => under(p.bounds)), 5_000).catch(async () => {
        throw new Error(`${what}: a page shown over its card (${JSON.stringify(c)}): ${JSON.stringify(await pagesOf(app))}`);
      });
      await page.mouse.move(panels.x + panels.width / 2, panels.y + panels.height + 200); // (off the rail: the card gone)
      await expect(card).toHaveCount(0);
      await until(async () => (await shown()).length === 2, 5_000);
    };
    await hovered(sidebar(page).locator(`#rail .r-task[data-card$="task:${await taskOf(otherAgent)}"]`), "the other task's tile");
    // the other actor on its own: an actor's tile, its card the pointer's to pass through
    await ask("/_test/detach", { gatherer: "g", instance: keys[2], channel: otherAgent }); // (out of its app's task)
    const tile = sidebar(page).locator(`#rail .r-actor:not(.r-task)[data-card$="${otherAgent}"]`);
    await expect(tile).toHaveCount(1);
    await hovered(tile, "the other agent's tile");
  } finally {
    await app.close();
  }
});
