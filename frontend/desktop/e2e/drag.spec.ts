// A bar between a Chat pane and a Browser's pane dragged in the app, let go over the Browser's native page: the drag
// ends, and the page is over its pane at the pane's new size. While a bar is dragged the native page stays over its
// pane, resized with it (frontend/desktop/DESIGN.md, "A bar between panes dragged"); it was hidden under a still
// picture of it then, which lagged the pane's size. A drag that never ended kept the resize cursor over the work area,
// nothing in the panels' frames clickable, until the platform's page was loaded again. The release over a
// native page is the native page's, which the platform's page never hears: the app tells it (browsers.ts's `onRelease`,
// agApp.onReleased), and the page ends the drag (frontend/compositor/src/core/page/press-drag.ts; the other ways a drag
// ends, frontend/compositor/e2e/layout-drag-ends.spec.ts). So does a drag of a panel's own, in its frame -- Chat's pane
// picked up by its head -- which the page tells of that release (every panel's kit ends the presses it follows:
// lighthouse.ui.followPress). The Browser app's clone: LIGHTHOUSE_BROWSER_APP (e2e/apps.ts).
import { _electron as electron, expect, test, type ElectronApplication, type Page } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { appsEnv, BROWSER_APP, NO_BROWSER_APP } from "./apps.ts";
import { actorRow, appWindow, headFree, platformShown } from "./page.ts";
import { configureHome } from "./home.ts";
import { portsOf } from "./ports.ts";
import { systemCall } from "./system.ts";

const DESKTOP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(DESKTOP, "..", ".."); // the repository: this folder is its frontend/desktop/
const PYTHON = process.env.LIGHTHOUSE_PYTHON || "";
test.skip(!PYTHON, "LIGHTHOUSE_PYTHON (a Python with ag's platform packages) is needed to run real platforms");
test.skip(!BROWSER_APP, NO_BROWSER_APP);

const ports = portsOf("drag");
const PAGE = `<!doctype html><title>Wide</title><body style="margin:0;background:rgb(0,128,255)"><h1>Wide</h1>`;
// A page whose every edge shows where it was laid out to end: a bar 40 px tall at its top (red) and bottom (green), a
// strip 40 px wide at its right (yellow), blue between -- so a picture of it cut short, stretched, or with nothing past
// it shows in its pane's pixels (`drawnWrong`). At SIZED_PATH.
const SIZED_PATH = "/sized";
const EDGE = 40;
const SIZED = `<!doctype html><title>Sized</title><style>html,body{margin:0;height:100%;background:rgb(0,0,255);overflow:hidden}
div{position:fixed}#t{top:0;left:0;right:0;height:${EDGE}px;background:rgb(255,0,0)}
#b{bottom:0;left:0;right:0;height:${EDGE}px;background:rgb(0,255,0)}
#r{top:${EDGE}px;bottom:${EDGE}px;right:0;width:${EDGE}px;background:rgb(255,255,0)}</style><div id=t></div><div id=b></div><div id=r></div>`;

let scratch = "";
let home = "";
let port = 0;
let site = "";
let key = "";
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
/** Each app's panel's origin, as the platform lists it. */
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
/** The app's native pages: each one's address, whether it shows, and where. */
const pagesOf = (app: ElectronApplication) =>
  app.evaluate(({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows()[0];
    return w.contentView.children
      .filter((v) => (v as Electron.WebContentsView).webContents !== w.webContents)
      .map((v) => ({ url: (v as Electron.WebContentsView).webContents.getURL(), visible: v.getVisible(), bounds: v.getBounds() }));
  });
const panel = (page: Page) => page.locator(".app-pane[data-app=browser]");
/** Where the Browser's screen is in the window: its panel's frame, and the screen in it. */
async function screenOf(page: Page) {
  const f = await panel(page).locator("iframe").evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.left + el.clientLeft, y: r.top + el.clientTop };
  });
  const s = await panel(page).frameLocator("iframe").locator(".bw-stage").evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  });
  return { x: f.x + s.x, y: f.y + s.y, width: s.w, height: s.h };
}
/** The page at `url` shown over the Browser's screen, as large as it is now, within `wait` ms: its view's place. */
async function over(app: ElectronApplication, page: Page, what: string, url = site, wait = 10_000) {
  let last: unknown = null;
  const there = async () => {
    const want = await screenOf(page);
    const b = (await pagesOf(app)).find((p) => p.url === url && p.visible)?.bounds;
    last = { want, b };
    return !!b && Math.abs(b.x - want.x) < 2 && Math.abs(b.y - want.y) < 2 && Math.abs(b.width - want.width) < 2 &&
      Math.abs(b.height - want.height) < 2;
  };
  if (!(await there())) await until(there, wait).catch(() => {
    throw new Error(`${what}: not shown over its screen: ${JSON.stringify(last)}`);
  });
  return (await pagesOf(app)).find((p) => p.url === url && p.visible)!.bounds;
}
type Rgb = [number, number, number];
type Area = { x: number; y: number; width: number; height: number };
/** What the window draws in `area` (in its own pixels: the platform page's, at zoom 1) at each of `points`, as the user
 * sees it: a native page shown there, over the platform's page, else the platform's page -- the Browser's still
 * picture of a page in it, if it shows one. Both looked at once. */
const drawnAt = (app: ElectronApplication, area: Area, points: [number, number][]): Promise<Rgb[]> =>
  app.evaluate(async ({ BrowserWindow }, [area, points]) => {
    const w = BrowserWindow.getAllWindows()[0];
    const shot = async (wc: Electron.WebContents, b: Electron.Rectangle, part?: Electron.Rectangle) => {
      const img = await (part ? wc.capturePage(part) : wc.capturePage());
      const { width, height } = img.getSize();
      return { b, width, height, px: img.toBitmap(), scale: width / Math.max(1, b.width) }; // (BGRA)
    };
    const own = { x: Math.floor(area.x), y: Math.floor(area.y), width: Math.ceil(area.width) + 1, height: Math.ceil(area.height) + 1 };
    const views = w.contentView.children.filter((v) => {
      const wc = (v as Electron.WebContentsView).webContents;
      return wc && wc !== w.webContents && v.getVisible();
    });
    const layers = await Promise.all([shot(w.webContents, own, own),
      ...views.map((v) => shot((v as Electron.WebContentsView).webContents, v.getBounds()))]);
    return points.map(([x, y]) => {
      for (let i = layers.length - 1; i >= 0; i--) {
        const l = layers[i];
        const px = Math.floor((x - l.b.x + 0.5) * l.scale), py = Math.floor((y - l.b.y + 0.5) * l.scale);
        if (px < 0 || py < 0 || px >= l.width || py >= l.height) continue;
        const at = (py * l.width + px) * 4;
        return [l.px[at + 2], l.px[at + 1], l.px[at]] as [number, number, number];
      }
      return [0, 0, 0] as [number, number, number];
    });
  }, [area, points] as const);
const COLOURS: [string, Rgb][] = [["red", [255, 0, 0]], ["green", [0, 255, 0]], ["blue", [0, 0, 255]], ["yellow", [255, 255, 0]],
  ["black", [0, 0, 0]], ["white", [255, 255, 255]], ["grey", [128, 128, 128]]];
/** A colour's name, the nearest of COLOURS's (the window's colour space moves them some). */
const named = (c: Rgb): string =>
  COLOURS.map(([n, k]) => [n, (c[0] - k[0]) ** 2 + (c[1] - k[1]) ** 2 + (c[2] - k[2]) ** 2] as const).sort((a, b) => a[1] - b[1])[0][0];
/** What is wrong with what the Browser's screen `s` shows of the SIZED page, as laid out at the screen's size: nothing
 * (""), or the runs of pixels down its middle and across it that are not as that page has them -- a band of nothing past
 * a picture smaller than the screen, a picture cut short, or stretched (its edges' bars thicker or thinner than EDGE).
 * The pixels within 2 of an edge or of a bar's edge are let be (where a pane's edge falls inside a pixel). */
async function drawnWrong(app: ElectronApplication, s: Area): Promise<string> {
  const w = Math.round(s.width), h = Math.round(s.height), x0 = Math.round(s.x), y0 = Math.round(s.y);
  const down = Math.round(x0 + (w - EDGE) / 2), across = Math.round(y0 + h / 2);
  const col = Array.from({ length: h }, (_, o) => o);
  const row = Array.from({ length: w }, (_, o) => o);
  const got = await drawnAt(app, s, [...col.map((o) => [down, y0 + o] as [number, number]), ...row.map((o) => [x0 + o, across] as [number, number])]);
  const near = (o: number, edges: number[]) => edges.some((e) => Math.abs(o - e) <= 2);
  const wrong: string[] = [];
  const runs = (what: string, offsets: number[], from: number, want: (o: number) => string, edges: number[]) => {
    let run: { a: number; b: number; got: string; want: string } | null = null;
    const end = () => run && wrong.push(`${what} ${run.a}-${run.b}: ${run.got}, not ${run.want}`);
    for (const o of offsets) {
      const g = named(got[from + o]), wnt = want(o);
      if (near(o, edges) || g === wnt) {
        end();
        run = null;
      } else if (run && run.got === g && run.want === wnt && run.b === o - 1) run.b = o;
      else {
        end();
        run = { a: o, b: o, got: g, want: wnt };
      }
    }
    end();
  };
  runs("down", col, 0, (o) => (o < EDGE ? "red" : o >= h - EDGE ? "green" : "blue"), [0, EDGE, h - EDGE, h]);
  runs("across", row, h, (o) => (o >= w - EDGE ? "yellow" : "blue"), [0, w - EDGE, w]);
  return wrong.length ? `${w}x${h} at ${x0},${y0}: ${wrong.join("; ")}` : "";
}

/** The drag over: no resize cursor over the work area, the panels' frames taking the pointer again, the bar not
 * marked. */
async function dragOver(page: Page) {
  await expect(page.locator(".work[data-resizing]")).toHaveCount(0);
  await expect(page.locator(".lay-bar.on")).toHaveCount(0);
  const chat = (await page.locator("#pane-here").boundingBox())!;
  const at = await page.evaluate(([x, y]) => {
    const el = document.elementFromPoint(x, y)!;
    return { cursor: getComputedStyle(el).cursor, frame: el.localName === "iframe" };
  }, [chat.x + chat.width / 2, chat.y + chat.height / 2]);
  expect(at.frame).toBe(true); // (Chat's frame takes the pointer again)
  expect(at.cursor).not.toMatch(/resize/);
  expect(await page.locator(".work").evaluate((w) => getComputedStyle(w).cursor)).not.toMatch(/resize/);
}

test.beforeAll(async () => {
  scratch = mkdtempSync("/tmp/agdr-"); // short: ag's notification socket in the home must fit macOS's limit
  home = path.join(scratch, "home");
  const root = path.join(scratch, "site");
  mkdirSync(home);
  mkdirSync(root);
  ports.keepApps(home);
  configureHome(PYTHON, REPO, env(), home, true);
  siteServer = http.createServer((req, res) => {
    res.setHeader("content-type", "text/html");
    res.end(req.url === SIZED_PATH ? SIZED : PAGE);
  });
  await new Promise<void>((r) => siteServer!.listen(ports.site, "127.0.0.1", r));
  site = `http://127.0.0.1:${(siteServer.address() as AddressInfo).port}/`;
  port = await ports.platform();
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
  const made = systemCall(PYTHON, REPO, stubbed, port, "apps.start", { app: "browser", group: "g", cwd: root, harness: "claude" });
  key = String((made.instance as { id: string }).id);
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

test("a bar beside a Browser dragged and let go over its native page: the drag over, the page shown at its pane's new size", async () => {
  const app = await electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  try {
    const page = await appWindow(app, port);
    await platformShown(page, port);
    await actorRow(page).click();
    await expect(panel(page)).toHaveCount(1); // the Browser above its actor's pane
    expect((await ask(`/api/w/g/${key}/nav`, { url: site }, "browser")).done).toBe(site);
    // the chat to the left of the Browser (its head's menu): the two side by side, a bar between them
    await page.locator("#pane-here iframe.app-frame").contentFrame().locator("#pane-here > .pane-top")
      .click({ button: "right", position: { x: 30, y: 10 } });
    await page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: /To the left/ }).click();
    await page.mouse.move(5, 5);
    const bar = page.locator('.lay-bar[data-dir="row"]:not(.still)');
    await expect(bar).toHaveCount(1);
    let was = await over(app, page, "beside the chat");

    // dragged 150 px left, the Browser's pane wider; let go there, over its native page (the page told)
    const press = async () => {
      const b = (await bar.boundingBox())!;
      const x = b.x + b.width / 2 - 1, y = b.y + b.height / 2; // (the bar's middle: its right edge is under the page)
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x - 150, y, { steps: 10 });
      await expect(page.locator('.work[data-resizing="row"]')).toHaveCount(1);
      return { x: x - 150, y };
    };
    let at = await press();
    await page.mouse.move(at.x + 40, at.y); // (onto the Browser's screen: the bar follows)
    await page.mouse.up();
    await dragOver(page);
    let now = await over(app, page, "let go");
    expect(now.width).toBeGreaterThan(was.width + 80);
    was = now;

    // again, let go over the native page as the window has it: the release the native page's alone (its webContents
    // given the button's release where the pointer is over it), which the platform's page never hears
    at = await press();
    const released = await app.evaluate(({ BrowserWindow }, [x, y]) => {
      const w = BrowserWindow.getAllWindows()[0];
      const v = w.contentView.children.find((c) => (c as Electron.WebContentsView).webContents !== w.webContents)!;
      const b = v.getBounds();
      (v as Electron.WebContentsView).webContents.sendInputEvent({ type: "mouseUp", x: x - b.x + 20, y: y - b.y, button: "left", clickCount: 1 });
      return true;
    }, [at.x, at.y]);
    expect(released).toBe(true);
    await dragOver(page);
    now = await over(app, page, "let go over the native page");
    expect(now.width).toBeGreaterThan(was.width + 80);
    // the pointer moved on (Playwright's button still held for the platform's page), then let go: the drag stays over
    await page.mouse.move(at.x - 100, at.y, { steps: 4 });
    await page.mouse.up();
    await dragOver(page);
    expect((await over(app, page, "after")).width).toBe(now.width);
  } finally {
    await app.close();
  }
});

test("Chat's pane dragged by its head and let go over the Browser's native page: the drag over, nothing moved", async () => {
  const app = await electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env: env() });
  if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
  try {
    const page = await appWindow(app, port);
    await platformShown(page, port);
    await actorRow(page).click();
    await expect(panel(page)).toHaveCount(1);
    expect((await ask(`/api/w/g/${key}/nav`, { url: site }, "browser")).done).toBe(site);
    await over(app, page, "shown");
    const here = page.locator("#pane-here"),
      was = (await here.boundingBox())!;
    const screen = await screenOf(page);
    // picked up by its head (Chat's frame's drag: the pointer its own), over the Browser's screen: the page's cover
    // over the work area while it goes
    const { x, y } = await headFree(page); // (on the head, where nothing else is to press)
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 10, y + 10, { steps: 3 });
    const at = { x: screen.x + screen.width / 2, y: screen.y + screen.height / 2 };
    await page.mouse.move(at.x, at.y, { steps: 8 });
    await expect(page.locator(".lay-cover")).toHaveCount(1);
    // let go over the native page as the window has it: the release the native page's alone, which neither the page
    // nor Chat's frame hears -- the app tells the page, the page Chat's frame
    const released = await app.evaluate(({ BrowserWindow }, [x, y]) => {
      const w = BrowserWindow.getAllWindows()[0];
      const v = w.contentView.children.find((c) => (c as Electron.WebContentsView).webContents !== w.webContents)!;
      const b = v.getBounds();
      (v as Electron.WebContentsView).webContents.sendInputEvent({ type: "mouseUp", x: x - b.x, y: y - b.y, button: "left", clickCount: 1 });
      return true;
    }, [at.x, at.y]);
    expect(released).toBe(true);
    await expect(page.locator(".lay-cover")).toHaveCount(0);
    // the pointer moved on (Playwright's button still held for the platform's page), then let go: nothing more
    await page.mouse.move(at.x - 40, at.y, { steps: 4 });
    await page.mouse.up();
    await expect(page.locator(".lay-cover")).toHaveCount(0);
    expect(await here.boundingBox()).toEqual(was);
    await over(app, page, "after");
  } finally {
    await app.close();
  }
});

// A bar beside a Browser dragged: all the while, the Browser's screen shows its page as laid out at the screen's size
// then -- the native page itself, kept over its pane and resized with it as a window's page is resized. Not a still
// picture of it from earlier in the drag, cut short as the pane shrinks, stretched or with nothing past it as it grows:
// a picture at the pane's new size came some 400 ms after it stopped changing (browsers.ts's `restill`), so never
// while the drag went on. The Browser above its actor's Chat (as it opens), and the two side by side; the Browser's
// pane made larger, then smaller, a step at a time, each step moved as a hand moves the pointer, a move a frame, and
// looked at as soon as it is made: drawn right within STEP_DRAWN, the page itself over its pane. What the window
// draws is looked at (drawnWrong), not only where the page is.
const STEP_DRAWN = 300; // ms from a step's last move: its frame or two, and the look at it (~100 ms)
for (const layout of ["stacked", "beside"] as const)
  test(`a bar beside a Browser dragged (${layout}): the page drawn at its pane's size all the while`, async () => {
    const app = await electron.launch({ args: [DESKTOP, "--home", home, "--port", String(port)], env: env() });
    if (process.env.AG_E2E_DEBUG) app.process().stdout?.on("data", (d) => process.stdout.write(`[app] ${d}`));
    try {
      const page = await appWindow(app, port);
      await platformShown(page, port);
      await actorRow(page).click();
      await expect(panel(page)).toHaveCount(1); // the Browser above its actor's pane
      const sized = new URL(SIZED_PATH, site).href;
      expect((await ask(`/api/w/g/${key}/nav`, { url: sized }, "browser")).done).toBe(sized);
      // the chat to the left of the Browser, or under it (its head's menu), wherever a test before left it: the two
      // side by side or stacked, a bar between them
      const row = layout === "beside";
      const bar = page.locator(`.lay-bar[data-dir="${row ? "row" : "col"}"]:not(.still)`);
      await expect(page.locator(".lay-bar:not(.still)")).not.toHaveCount(0);
      if (!(await bar.count())) {
        const at = await headFree(page); // (on the head, where nothing else is to press)
        await page.mouse.click(at.x, at.y, { button: "right" });
        await page.locator(".row-menu[role=menu]").getByRole("menuitem", { name: row ? /To the left/ : /To the bottom/ }).click();
      }
      await page.mouse.move(5, 5);
      await expect(bar).toHaveCount(1);
      await over(app, page, "shown", sized);
      /** The screen drawn as the page laid out at its size by `by` (ms since the epoch; at least one look): else what
       * was wrong, at the first look and the last. */
      const drawnRight = async (what: string, by: number) => {
        let first = "",
          last = "";
        for (;;) {
          last = await drawnWrong(app, await screenOf(page));
          first ||= last;
          if (!last) return;
          if (Date.now() > by)
            throw new Error(`${what}: not drawn as laid out in time: ${first}${last !== first ? ` ... then ${last}` : ""}`);
        }
      };
      await drawnRight("before the drag", Date.now() + 5000);

      // pressed on the bar's middle; the Browser made larger (beside: the bar to the left; stacked: down), then
      // smaller, STEP px a step
      const b = (await bar.boundingBox())!;
      let x = b.x + b.width / 2,
        y = b.y + b.height / 2;
      await page.mouse.move(x, y);
      await page.mouse.down();
      const larger = row ? -1 : 1;
      const STEP = 30;
      const hidden: string[] = [];
      for (const [dir, steps] of [[larger, 5], [-larger, 9]] as const)
        for (let i = 0; i < steps; i++) {
          const what = `${dir === larger ? "larger" : "smaller"}, step ${i + 1}`;
          for (let k = 0; k < 6; k++) {
            if (row) x += (dir * STEP) / 6;
            else y += (dir * STEP) / 6;
            await page.mouse.move(x, y);
            await page.waitForTimeout(8);
          }
          const moved = Date.now();
          await expect(page.locator(`.work[data-resizing="${row ? "row" : "col"}"]`)).toHaveCount(1);
          await drawnRight(what, moved + STEP_DRAWN);
          await over(app, page, what, sized, 0).catch((e: Error) => hidden.push(e.message)); // (the page itself)
        }
      await page.mouse.up();
      expect(hidden, "the page itself over its pane all the while, not hidden under a picture of it").toEqual([]);
      await dragOver(page);
      await drawnRight("let go", Date.now() + 5000);
    } finally {
      await app.close();
    }
  });
