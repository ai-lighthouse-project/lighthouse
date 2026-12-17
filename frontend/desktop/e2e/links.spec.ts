// A link clicked in an actor's pane, in the app (features/layout/panes.js's openLink): opened in a Browser of the actor's task -- a
// new Browser put in the task of an actor that has none, then new tabs of it -- each page a native one over the
// Browser's panel, never the user's own browser: (29.6) a click with ⌘/Ctrl held too, a middle click, and a page a frame
// in the pane opens as a popup (a live HTML block's link: main.ts's `away`, handed to the page). Only what is no web
// page (mailto:) and Google's OAuth consent go to the user's own (main.ts's `outside`).
import { _electron as electron, expect, test, type ElectronApplication, type Page } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { appsEnv, BROWSER_APP, NO_BROWSER_APP } from "./apps.ts";
import { actorRow, appWindow, chat, platformShown } from "./page.ts";
import { configureHome } from "./home.ts";
import { portsOf } from "./ports.ts";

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
let platform: ChildProcess | null = null;
let siteServer: http.Server | null = null;

function env(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(process.env)) if (v !== undefined) out[k] = v;
  for (const k of ["LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_STUB_HARNESS", "ANTHROPIC_BASE_URL"]) delete out[k];
  out.LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM = "1"; // its agent daemon stopped with the test's platform
  Object.assign(out, appsEnv(true)); // no index of apps; the Browser app (e2e/apps.ts)
  return out;
}
const ports = portsOf("links");
/** A request to the platform, as its page makes one: its JSON answer. */
function ask(route: string, body?: unknown): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const data = body === undefined ? undefined : JSON.stringify(body);
    const host = `127.0.0.1:${port}`;
    const req = http.request(
      { host: "127.0.0.1", port, path: route, method: data === undefined ? "GET" : "POST",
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
/** The app's native pages: each one's address, whether it shows, and where. */
const pagesOf = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) =>
    BrowserWindow.getAllWindows()[0].contentView.children.map((v) => {
      const wc = (v as Electron.WebContentsView).webContents;
      return { url: wc.getURL(), visible: v.getVisible(), bounds: v.getBounds() };
    }),
  );
const shown = async (app: ElectronApplication) =>
  (await pagesOf(app)).filter((p) => p.visible && p.bounds.width > 50 && p.bounds.height > 50);
/** A link in the actor's pane, where a message's is -- as messages draw them (@lighthouse/ui's md.ts): in Chat's panel, its
 * frame, which hands its links to the page. */
async function addLink(page: Page, id: string, href: string) {
  await chat(page).locator("#pane-here").evaluate(
    (pane, [i, h]) => {
      const a = Object.assign(document.createElement("a"), { id: i, href: h, target: "_blank", rel: "noopener noreferrer" });
      a.textContent = i;
      Object.assign(a.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50", background: "yellow" });
      pane.append(a);
    },
    [id, href],
  );
  return chat(page).locator(`#${id}`);
}

test.beforeAll(async () => {
  scratch = mkdtempSync("/tmp/agl-");
  home = path.join(scratch, "home");
  const root = path.join(scratch, "work");
  mkdirSync(home);
  mkdirSync(root);
  configureHome(PYTHON, REPO, env(), home, true);
  siteServer = http.createServer((req, res) => {
    const name = (req.url || "/").replace(/\W/g, "") || "index";
    res.setHeader("content-type", "text/html");
    res.end(`<!doctype html><title>${name}</title><h1>${name}</h1>`);
  });
  await new Promise<void>((r) => siteServer!.listen(ports.site, "127.0.0.1", r));
  site = `http://127.0.0.1:${(siteServer.address() as AddressInfo).port}/`;
  port = await ports.platform();
  ports.keepApps(home);
  const stubbed = { ...env(), LIGHTHOUSE_STUB_HARNESS: "1" }; // the stub in every harness's place: nothing real run
  platform = spawn(PYTHON, ["-m", "lighthouse.testing.serve", "--home", home, "--as-is", "--port", String(port)], { cwd: REPO, env: stubbed,
    stdio: process.env.AG_E2E_DEBUG ? ["ignore", "inherit", "inherit"] : "ignore" });
  await until(async () => (await ask("/api/home").catch((): Record<string, unknown> => ({}))).home === home);
  // gatherer g's database, made once the home's database service runs -- the platform's supervisor's: since step 38.4
  // the context side's connections go through it, so a fresh home has none to make it before the platform starts
  execFileSync(PYTHON, ["-c", "from lighthouse.agents.context.building import home\nhome().manager('g').init('g')"], {
    cwd: REPO,
    env: { ...env(), LIGHTHOUSE_HOME: home },
  });
  // an actor with no Browser (its agent not started: the home's chat is headless)
  agent = String((await ask("/api/sessions", { gatherer: "g", cwd: root, harness: "claude" })).session_id);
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

test("a link opens a Browser above the agent, then new tabs of it, each a native page over its panel", async () => {
  const app = await electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  try {
    // what goes to the user's own browser, kept here instead
    await app.evaluate(({ shell }) => {
      const sent: string[] = [];
      (globalThis as { sent?: string[] }).sent = sent;
      shell.openExternal = async (url: string) => void sent.push(url);
    });
    const sent = () => app.evaluate(() => (globalThis as { sent?: string[] }).sent || []);
    const page = await appWindow(app, port);
    await platformShown(page, port);
    await actorRow(page, agent).click();
    const panels = page.locator("#top-row .app-pane[data-app=browser]");
    await expect(panels).toHaveCount(0);

    // the first link: a new Browser above the actor, its page native over the panel's screen -- only opened, in no task
    // (DESIGN.md step 44: an app opened for an agent joins none; every agent of the group uses it)
    await (await addLink(page, "l1", `${site}one`)).click();
    await expect(panels).toHaveCount(1);
    await until(async () => (await shown(app)).some((p) => p.url === `${site}one`), 30_000).catch(async (e) => {
      console.log("pages:", JSON.stringify(await pagesOf(app)));
      throw e;
    });
    const stage = await panels.first().frameLocator("iframe").locator(".bw-stage").boundingBox();
    const one = (await shown(app)).find((p) => p.url === `${site}one`)!.bounds;
    expect(Math.abs(one.x - stage!.x)).toBeLessThan(2); // (Playwright's boxes are the window's, frames' too)
    expect(Math.abs(one.y - stage!.y)).toBeLessThan(2);
    expect(Math.abs(one.width - stage!.width)).toBeLessThan(2);
    const listed = (await ask("/api/apps?gatherer=g")) as {
      instances: { id: string; app: string }[];
      attached: Record<string, string[]>;
      tasks: { tasked: Record<string, number> };
    };
    const browsers = listed.instances.filter((i) => i.app === "browser");
    expect(browsers).toHaveLength(1);
    expect(listed.attached[browsers[0].id] || []).toEqual([]);
    expect(listed.tasks.tasked[`app:${browsers[0].id}`]).toBeUndefined(); // in no task, nor the actor
    expect(listed.tasks.tasked[agent]).toBeUndefined();

    // a second link: a new tab of the same Browser, its page the one shown
    await (await addLink(page, "l2", `${site}two`)).click();
    await until(async () => {
      const s = await shown(app);
      return s.some((p) => p.url === `${site}two`) && !s.some((p) => p.url === `${site}one`);
    }, 30_000).catch(async (e) => {
      console.log("pages:", JSON.stringify(await pagesOf(app)));
      throw e;
    });
    expect((await pagesOf(app)).map((p) => p.url).sort()).toEqual([`${site}one`, `${site}two`]); // two tabs, one Browser
    expect((await ask("/api/apps?gatherer=g") as { instances: { app: string }[] }).instances.filter((i) => i.app === "browser")).toHaveLength(1);
    expect(await sent()).toEqual([]);

    // (29.6) ⌘/Ctrl held, a middle click, a popup from a frame in the pane: each a new tab of the same Browser, none to
    // the user's own browser (where it went, not whether it is in sight: what floats over the panel hides it meanwhile)
    const tabbed = (url: string) =>
      until(async () => (await pagesOf(app)).some((p) => p.url === url), 30_000).catch(async (e) => {
        console.log("pages:", JSON.stringify(await pagesOf(app)), "sent:", JSON.stringify(await sent()));
        throw e;
      });
    await (await addLink(page, "l3", `${site}three`)).click({ modifiers: [process.platform === "darwin" ? "Meta" : "Control"] });
    await tabbed(`${site}three`);
    await (await addLink(page, "l4", `${site}four`)).click({ button: "middle" });
    await tabbed(`${site}four`);
    await chat(page).locator("#pane-here").evaluate((_pane, url) => void window.open(url, "_blank"), `${site}five`);
    await tabbed(`${site}five`);
    expect((await ask("/api/apps?gatherer=g") as { instances: { app: string }[] }).instances.filter((i) => i.app === "browser")).toHaveLength(1);
    expect(await sent()).toEqual([]);
    // what is no web page: the user's own, as before
    await chat(page).locator("#pane-here").evaluate(() => void window.open("mailto:someone@example.com", "_blank"));
    await until(async () => (await sent()).includes("mailto:someone@example.com"), 10_000);
    expect(await sent()).toEqual(["mailto:someone@example.com"]);
    // Google's OAuth consent (an app's sign-in to Google: Mail's, Calendar's): the user's own, as before -- clicked in
    // Chat, and opened by an app's panel (window.open: Mail's after lighthouse.ui.link refuses it, Calendar's)
    const consent = "https://accounts.google.com/o/oauth2/auth?client_id=x&redirect_uri=http%3A%2F%2F127.0.0.1%3A1%2F";
    await (await addLink(page, "l6", consent)).click();
    await until(async () => (await sent()).includes(consent), 10_000);
    const fromPanel = "https://accounts.google.com/signin/oauth/consent?authuser=0&part=x";
    await page.locator("#top-row .app-pane[data-app=browser] iframe").first().contentFrame()
      .locator("body").evaluate((_b, url) => void window.open(url, "_blank", "noopener"), fromPanel);
    await until(async () => (await sent()).includes(fromPanel), 10_000);
    expect(await sent()).toEqual(["mailto:someone@example.com", consent, fromPanel]);
    expect((await pagesOf(app)).some((p) => p.url.includes("accounts.google.com"))).toBe(false);
  } finally {
    await app.close();
  }
});
