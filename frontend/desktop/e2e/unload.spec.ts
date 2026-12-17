// The Browser's tabs unloaded while no one shows them (the Browser app's lighthouse_browser/core.py, `Browser._unload`), as
// Chrome discards tabs, in the app: every Browser's page shares one profile, so one connection pool -- six connections
// to a site at most -- and a page holding a request open (a live reload's, as mkdocs serve's script does) holds one of
// them while hidden. Six such pages unshown stall a seventh of the site until one of their requests ends; with the
// Browser's setting `unload` short, the six are unloaded -- their pages closed, their tabs kept -- and the next page of
// the site loads at once. A tab unloaded loads again as it is shown. A real platform from this checkout, the Browser
// app from LIGHTHOUSE_BROWSER_APP, a local test site of its own.
import { _electron as electron, expect, test, type ElectronApplication, type Page } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { appsEnv, BROWSER_APP, NO_BROWSER_APP } from "./apps.ts";
import { actorRow, appWindow, platformShown } from "./page.ts";
import { configureHome } from "./home.ts";
import { portsOf } from "./ports.ts";
import { systemCall } from "./system.ts";

const DESKTOP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(DESKTOP, "..", ".."); // the repository: this folder is its frontend/desktop/
const PYTHON = process.env.LIGHTHOUSE_PYTHON || "";
test.skip(!PYTHON, "LIGHTHOUSE_PYTHON (a Python with ag's platform packages) is needed to run real platforms");
test.skip(!BROWSER_APP, NO_BROWSER_APP);

/** How long the site keeps each page's request open before answering it (then the page asks again). */
const HOLD = 15_000;
/** Each page of the site: a request of its own always open, as a live reload's is. */
const LIVE = (n: string) => `<!doctype html><title>Live ${n}</title><h1>Live ${n}</h1>
<script>(function poll() { fetch('/poll?${n}').then(poll, () => setTimeout(poll, 500)); })();</script>`;

let scratch = "";
let home = "";
let port = 0;
let live = ""; // the site whose pages hold a request open
let key = "";
let platform: ChildProcess | null = null;
let liveServer: http.Server | null = null;
let other: http.Server | null = null;
let elsewhere = ""; // a page of another site
const ports = portsOf("unload");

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
/** A request to the platform, as its page makes one: its JSON answer. `app`: to that app's own origin, as its panel does. */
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
/** The Browser's setting `unload` set as the Apps page sets it: its backend told. */
async function unloadAfter(minutes: string): Promise<void> {
  const got = (await ask("/api/apps/settings", { app: "browser", settings: { unload: minutes } })) as {
    settings?: Record<string, unknown>;
  };
  expect(got.settings?.unload).toBe(minutes);
}
/** A request of the Browser's panel to its backend (its routes, on the app's own origin). */
const browserAsk = (what: string, body: unknown = {}) => ask(`/api/w/g/${key}/${what}`, body, "browser");

async function until(check: () => Promise<boolean>, ms = 60_000): Promise<void> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await check()) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("timed out");
}

/** The app's native pages: each one's address, whether it shows, and whether it is still loading. */
const pagesOf = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()
      .flatMap((w) =>
        w.contentView.children.map((v) => {
          const wc = (v as Electron.WebContentsView).webContents;
          return wc && !wc.isDestroyed()
            ? { url: wc.getURL(), visible: v.getVisible(), loading: wc.isLoading() }
            : null;
        }),
      )
      .filter((p): p is NonNullable<typeof p> => p !== null),
  );
/** Milliseconds from now until a native page of the app is at `url`, loaded. */
async function loadTime(app: ElectronApplication, url: string, go: () => Promise<unknown>): Promise<number> {
  const begun = Date.now();
  void go().catch(() => {}); // (a navigation its site answers late is answered late: the page is what is waited on)
  await until(async () => (await pagesOf(app)).some((p) => p.url === url && !p.loading), 60_000);
  return Date.now() - begun;
}

async function launch(): Promise<{ app: ElectronApplication; page: Page }> {
  const app = await electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  const page = await appWindow(app, port);
  await platformShown(page, port);
  await actorRow(page).click(); // the Browser's actor: its Browser opens above it
  await expect(page.frameLocator("#top-row .app-pane[data-app=browser] iframe").locator(".bw-stage")).toBeVisible();
  return { app, page };
}

test.beforeAll(async () => {
  scratch = mkdtempSync("/tmp/agu-"); // short: ag's notification socket in the home must fit macOS's limit
  home = path.join(scratch, "home");
  const root = path.join(scratch, "site");
  mkdirSync(home);
  mkdirSync(root);
  configureHome(PYTHON, REPO, env(), home, true);
  liveServer = http.createServer((req, res) => {
    const [where, n] = (req.url || "/").split("?");
    if (where === "/poll") {
      const t = setTimeout(() => res.end("ok"), HOLD);
      res.on("close", () => clearTimeout(t));
      return;
    }
    res.setHeader("content-type", "text/html");
    res.end(LIVE(where.slice(1) || n || "0"));
  });
  await new Promise<void>((r) => liveServer!.listen(ports.site, "127.0.0.1", r));
  live = `http://127.0.0.1:${(liveServer.address() as AddressInfo).port}/`;
  other = http.createServer((_req, res) => {
    res.setHeader("content-type", "text/html");
    res.end("<!doctype html><title>Elsewhere</title><h1>Elsewhere</h1>");
  });
  await new Promise<void>((r) => other!.listen(0, "127.0.0.1", r));
  elsewhere = `http://127.0.0.1:${(other.address() as AddressInfo).port}/`;
  port = await ports.platform();
  ports.keepApps(home);
  const stubbed = { ...env(), LIGHTHOUSE_STUB_HARNESS: "1" }; // the stub in every harness's place: nothing real run
  platform = spawn(PYTHON, ["-m", "lighthouse.testing.serve", "--home", home, "--as-is", "--port", String(port)], {
    cwd: REPO,
    env: stubbed,
    stdio: process.env.AG_E2E_DEBUG ? ["ignore", "inherit", "inherit"] : "ignore",
  });
  await until(async () => (await ask("/api/home").catch((): Record<string, unknown> => ({}))).home === home);
  execFileSync(PYTHON, ["-c", "from lighthouse.agents.context.building import home\nhome().manager('g').init('g')"], {
    cwd: REPO,
    env: { ...env(), LIGHTHOUSE_HOME: home },
  });
  const made = systemCall(PYTHON, REPO, stubbed, port, "apps.start", {
    app: "browser",
    group: "g",
    cwd: root,
    harness: "claude",
  });
  key = String((made.instance as { id: string }).id);
  await originOf("browser");
});

test.afterAll(async () => {
  if (platform && platform.exitCode === null) {
    const gone = new Promise((r) => platform!.once("exit", r));
    platform.kill();
    await gone;
  }
  liveServer?.closeAllConnections();
  liveServer?.close();
  other?.close();
  rmSync(scratch, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
});

test("six unshown pages holding a request open stall a seventh of their site, until they are unloaded", async () => {
  test.setTimeout(240_000);
  await unloadAfter("0"); // never, to begin with
  const { app } = await launch();
  try {
    // six tabs of the site, each page holding a request open; then a page of another site in front: none of the six shown
    for (let n = 1; n <= 6; n++) await browserAsk("tab", { action: "new", url: `${live}${n}` });
    await until(async () => (await pagesOf(app)).filter((p) => p.url.startsWith(live) && !p.loading).length === 6);
    await browserAsk("tab", { action: "new", url: elsewhere });
    await until(async () => (await pagesOf(app)).some((p) => p.url === elsewhere && p.visible && !p.loading));

    const stalled = await loadTime(app, `${live}7`, () => browserAsk("nav", { url: `${live}7` }));
    expect(stalled).toBeGreaterThan(3_000); // (it waits for one of the six's requests to end: up to HOLD)

    // unloaded after 3 s unshown: the six pages closed, their tabs kept (in the Browser's state, dimmed in its strip)
    await unloadAfter("0.05");
    await until(async () => !(await pagesOf(app)).some((p) => /\/[1-6]$/.test(p.url)), 30_000);
    const shownAt = `${live}7`;
    expect((await pagesOf(app)).some((p) => p.url === shownAt && p.visible)).toBe(true); // the one shown stays
    const quick = await loadTime(app, `${live}8`, () => browserAsk("nav", { url: `${live}8` }));
    console.log(
      `the site's seventh page: ${stalled} ms with six others holding a request open; ${quick} ms once they were unloaded`,
    );
    expect(quick).toBeLessThan(2_000);

    // a tab unloaded, shown again: it loads again, at its address
    await unloadAfter("0");
    await browserAsk("tab", { action: "switch", index: 1 }); // (the first: the Browser's own blank tab is 0)
    await until(async () => (await pagesOf(app)).some((p) => p.url === `${live}1` && p.visible && !p.loading), 30_000);
  } finally {
    await unloadAfter("10").catch(() => {});
    await app.close();
  }
});

// A tab a page opened (a doc Drive opens, window.open) outlives its opener's page, as in Chrome: the opener unloaded,
// unshown, its page closed -- and the tab it opened, shown, stays. (Electron's default closed it with its opener.)
test("a tab a page opened stays when its opener is unloaded", async () => {
  test.setTimeout(120_000);
  await unloadAfter("0");
  const { app } = await launch();
  const opener = `${elsewhere}opener`;
  const opened = `${elsewhere}opened`;
  try {
    await browserAsk("tab", { action: "new", url: opener });
    await until(async () => (await pagesOf(app)).some((p) => p.url === opener && p.visible && !p.loading));
    await app.evaluate(
      ({ webContents }, [from, to]) =>
        webContents
          .getAllWebContents()
          .find((wc) => wc.getURL() === from)!
          .executeJavaScript(`window.open(${JSON.stringify(to)}); 1`, true), // (as a click: a user's gesture)
      [opener, opened],
    );
    // the page opened: a tab of the Browser's, shown in front -- its opener now unshown
    await until(async () => (await pagesOf(app)).some((p) => p.url === opened && p.visible && !p.loading));

    await unloadAfter("0.05"); // (3 s unshown)
    await until(async () => !(await pagesOf(app)).some((p) => p.url === opener), 45_000);
    await new Promise((r) => setTimeout(r, 1_000)); // (whatever closes with it, closed by now)
    expect((await pagesOf(app)).filter((p) => p.url === opened)).toEqual([
      { url: opened, visible: true, loading: false },
    ]);
  } finally {
    await unloadAfter("10").catch(() => {});
    await app.close();
  }
});
