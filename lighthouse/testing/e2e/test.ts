// Lighthouse's Playwright helpers, shipped with it (lighthouse/testing/e2e/; `python -m lighthouse.testing.e2e_path`
// says where), for its own browser tests (frontend/compositor/e2e/, which re-exports these) and an app's in its own repository
// (lighthouse/testing/README.md). Playwright's `test`, with one check more on every test: the page threw no error while it ran (an error in the page's
// script would otherwise pass unseen, its view drawn as far as it got). And after each, every agent it attached to an
// app's instance detached again: an actor opened opens the apps it is attached to with it (its task's, features/layout/panes.js's
// openTaskApps), so one a test left attached would open above a later test's view. The instances stay. Then what a
// helper of the test's asked to have undone (`atEnd`). All of it whether the test passed or not: one that failed half
// way must not leave the home changed under the tests after it.
import { isPageOwn, pageRouted } from "./connection";
import { sidebar, sidebarPopupPage } from "./sidebar";
import { treeCall, type Tree } from "./tree";
import {
  expect,
  test as base,
  type Frame,
  type Locator,
  type Page,
  type WebSocketRoute,
} from "./pw";

const RESIZE_NOTICE =
  /^ResizeObserver loop completed with undelivered notifications\.?$/;

export const test = base.extend({
  page: async ({ page }, use) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => {
      // (WebKit says ResizeObserver's own notice -- observations left for the next frame, as the spec has it -- as an
      // error of the page's; the other engines don't)
      if (!RESIZE_NOTICE.test(err.message)) errors.push(err.message);
    });
    await readOrigins(page);
    // the page's own connection routed from the start (connection.ts): what a helper adds to it later takes the
    // connection the page has open then, not only the next one
    await pageRouted(page);
    await use(page);
    try {
      expect(errors, "errors thrown in the page").toEqual([]);
    } finally {
      // a request a test's route still answers, as it ends: let go (Playwright's Firefox can fail to, its request gone)
      await page.unrouteAll({ behavior: "ignoreErrors" }).catch(() => {});
      await clearApps(page);
      for (const undo of undos.splice(0).reverse()) await undo(page);
    }
  },
});

const undos: ((page: Page) => Promise<unknown>)[] = [];

// Each app's panel's origin, as the platform lists it (/api/apps): a port of the app's own (application_layer/server/
// app_ports.py), chosen as the run's platform found it -- read as each test starts.
const origins: Record<string, string> = {};
async function readOrigins(page: Page) {
  const got = (await (await page.request.get("/api/apps")).json()) as {
    apps: { name: string; origin: string }[];
  };
  for (const a of got.apps || []) origins[a.name] = a.origin;
}
/** App `name`'s panel's origin: http://127.0.0.1:<its port>. */
export function appOrigin(name: string): string {
  const o = origins[name];
  if (!o) throw new Error(`${name}: no such app listed`);
  return o;
}
/** The panel's own connection to the platform (application_layer/server/api/panel_socket.py), played by the test for
 * an instance the test made up (the platform knows none such, so it refuses the panel's): its hellos, its message
 * stream, and each handler's call the page hands it (the system tier's apps.handle, on the page's own connection --
 * connection.ts's pageRouted -- passed through to the platform but for those) passed on to it, as the platform would.
 * Calls are answered null. */
export async function fakePanelSocket(page: Page, instance: string) {
  const conn = `fake-${instance}`;
  let socket: WebSocketRoute | null = null;
  let ids = 0;
  await page.routeWebSocket(
    new RegExp(`/_lighthouse/ws\\?.*instance=${instance}`),
    (ws) => {
      socket = ws;
      ws.onMessage((raw) => {
        const m = JSON.parse(String(raw)) as {
          hello?: unknown;
          id?: number;
          call?: string;
        };
        if (m.hello)
          ws.send(
            JSON.stringify({ hello: { protocol: "1.0", calls: [], conn } }),
          );
        else if (m.call === "ui.on_message")
          ws.send(JSON.stringify({ reply: m.id, stream: true }));
        else if (m.call) ws.send(JSON.stringify({ reply: m.id, value: null }));
      });
    },
  );
  (await pageRouted(page)).calls.push((call, args, go, url) => {
    const a = args as { panel?: string; handler?: string; args?: unknown };
    if (call !== "apps.handle" || a.panel !== conn || !isPageOwn(url))
      return false;
    socket?.send(
      JSON.stringify({ id: (ids += 2), call: a.handler, args: a.args ?? {} }),
    );
    go.answer({});
    return true;
  });
}
/** App `name`'s panel's frame: the first on its origin (its panel's, before any frame of its own in it) -- not the
 * platform's blank page there, which the page loads first for an app it places later (slots.ts). */
export function appFrame(page: Page, name: string): Frame | undefined {
  const o = appOrigin(name);
  return page
    .frames()
    .find(
      (f) =>
        f.url().startsWith(`${o}/`) && !f.url().startsWith(`${o}/_lighthouse/`),
    );
}
/** What a helper changed in the home, undone after the test that called it -- as the test itself would at its end, had
 * it got there (editor-home.ts's startEditor: its actor forgotten), and after the test's own undoing if it did. */
export function atEnd(undo: (page: Page) => Promise<unknown>) {
  undos.push(undo);
}

/** Every app a test opened closed, and every task it made undone: an app open is a row of the list, and an actor in a
 * task one of its row's, in the tests after it. (DESIGN.md step 44: the page takes nothing out of a task; the control
 * route /_test/untask does, on a test's platform with them on -- elsewhere, not found, and nothing undone.) */
async function clearApps(page: Page) {
  type Listed = { instances: { id: string; gatherer: string }[] };
  const home = (await (await page.request.get("/api/home")).json()) as Home;
  for (const g of home.gatherers) {
    const got = (await (
      await page.request.get(`/api/apps?gatherer=${encodeURIComponent(g.name)}`)
    ).json()) as Listed;
    for (const i of got.instances || [])
      await page.request.post("/api/apps/close", {
        data: { gatherer: g.name, instance: i.id },
      });
  }
  const left = tasked(
    (await (await page.request.get("/api/home")).json()) as Home,
  );
  for (const [g, items] of Object.entries(left))
    await page.request.post("/_test/untask", {
      data: { gatherer: g, items },
    });
  // (DESIGN.md 44.8) the App agents folder an app made for its own agents, those apps closed: gone, as the home began
  const after = (await (await page.request.get("/api/home")).json()) as Home;
  for (const n of after.nodes || [])
    if (n.kind === "folder" && n.parent === null && n.name === "App agents")
      await treeCall(page, "tree.remove", { node: n.id }).catch(() => {});
}

type Home = {
  gatherers: { name: string; agents?: { channel: string }[] }[];
} & Tree;
/** The items in a task, by their group's name: each item under a "task:<n>" node, its group the task node's own
 * (`group`: a task's items are one group's -- step 35, no group node above it). */
function tasked(home: Home): Record<string, string[]> {
  const groupOf = new Map(
    (home.nodes || [])
      .filter((n) => n.kind === "task")
      .map((n) => [n.id, (n as { group?: string }).group]),
  );
  const out: Record<string, string[]> = {};
  for (const [item, node] of Object.entries(home.items || {})) {
    const g = node.startsWith("task:") ? groupOf.get(node) : undefined;
    if (g) (out[g] ??= []).push(item);
  }
  return out;
}

export { expect };
export { holdCalls, Refusal, type HeldCall } from "./calls";
export {
  againItems,
  appsListedAs,
  isPageOwn,
  opensAs,
  pageHome,
  pageHomeAs,
  pageRouted,
  routeSocket,
  type Args,
  type CallGo,
  type Item,
  type OpenStream,
  type PageHome,
  type Routed,
  type StreamAs,
} from "./connection";

/** The engines the tests run in (a playwright config's projects, each named after its engine: "chromium", or
 * "chromium-<what>"). */
export type Engine = "chromium" | "firefox" | "webkit";
/** The test (called in it) skipped in `engines`, for a reason outside the platform: `why`, said in the run's report.
 * Every one is listed in playwright.config.ts's head. */
export function skipIn(engines: Engine[], why: string) {
  test.skip(engines.includes(engine()), why);
}
/** A known bug of the page in these engines, to be fixed (not a test that can't run there): marked, not run, and
 * listed in each run's report as such. */
export function fixmeIn(engines: Engine[], why: string) {
  test.fixme(engines.includes(engine()), why);
}
/** This file's tests in a Chrome that keeps the apps' frames in the page's process, as Firefox and WebKit do -- not as
 * shipped (the platform's Origin-Agent-Cluster: each app's origin a process of its own). For a file whose tests' own
 * hovers, drags and pulls cross from one frame to another -- the page's and a panel's, a panel's and its popup's (the
 * Sidebar's rows and their hover card): the pointer Playwright gives Chrome (DevTools' Input domain, sent to the frame
 * under it) crosses into and out of a frame of another process without the events a hand's pointer brings -- the page
 * hears no pointerleave, a drag's capture is not kept, the frame left is not told (a plain cross-site frame the same) --
 * nor does the clock it holds reach such a frame as it does one in the page's process. And for a file whose keys close
 * the frame they are pressed in -- Esc in a popup (the Sidebar's menu, its start box), which its page hands the page,
 * which takes the popup away: the frame gone before it has told Chrome it took the key (a slower machine's way), the
 * press is never done, and the test times out. Called at the file's top. */
export function oneProcess(): void {
  test.use({ launchOptions: ONE_PROCESS });
}
// (one fixture for every file that asks it: Playwright tells a worker's fixtures apart by their functions, and a file's
// own made anew would keep the next such file from the worker the last one ran in -- "inconsistent test.use() options")
const ONE_PROCESS: Parameters<typeof test.use>[0]["launchOptions"] = [
  async ({ browserName }, use) =>
    use(
      browserName === "chromium"
        ? { args: ["--disable-features=OriginIsolationHeader"] }
        : {},
    ),
  { scope: "worker" },
];
/** Why a test's own paste or copy -- a ClipboardEvent it dispatches, with a DataTransfer it filled -- can't be made in
 * Firefox: Firefox gives such an event (an untrusted one) a clipboard of its own, empty, whatever it was made with. */
export const SYNTHETIC_PASTE =
  "Firefox gives a page's own paste and copy events (a test's ClipboardEvent, its DataTransfer filled) an empty " +
  "clipboard of their own: a test can't paste or copy there";
/** The engine the test runs in. */
export const engine = (): Engine =>
  test.info().project.name.split("-")[0] as Engine;

/** The caret put at the start or the end of `at`'s words -- as Home or End puts it in Chromium, where Firefox and WebKit on
 * a Mac keep the Mac's own keys (Home and End there move no caret). */
export function caretAt(at: Locator, end: boolean): Promise<void> {
  return at.evaluate((n, end) => {
    const r = document.createRange();
    r.selectNodeContents(n);
    r.collapse(!end);
    getSelection()!.removeAllRanges();
    getSelection()!.addRange(r);
  }, end);
}

/** The key a shortcut's ⌘ or Ctrl is in the page or panel `at`, as its own code tells a Mac (the platform's
 * core/page/dom.ts, a panel's): "Meta" where it takes itself to be on one, else "Control". Engines differ: Chromium
 * says the platform of its user agent (Desktop Chrome's: Windows), Firefox and WebKit the computer's (a Mac's, here). */
export function modKey(at: Page | Frame): Promise<"Meta" | "Control"> {
  return at.evaluate(() => {
    const nav = navigator as Navigator & {
      userAgentData?: { platform?: string };
    };
    return /mac|iphone|ipad/i.test(
      nav.userAgentData?.platform || navigator.platform || "",
    )
      ? "Meta"
      : "Control";
  });
}

/** An app's panel's menu (the page's: where it can be moved, and "Close panel"), opened as the reader opens it -- an
 * app's panel has no head: its row in the list right-clicked (an app in a task: its row in the task's card, the task's
 * row hovered) -- the list the Sidebar's, in its frame, its card a popup of its own. The list may still be catching up
 * with what the test did last (an agent detached from the app: their task gone, the app a row of its own; a task shown
 * in another's place: the rows moved), so the row is looked for again, and right-clicked again, until the menu opens. */
export async function panelMenu(page: Page, pane: Locator): Promise<Locator> {
  const src = (await pane.locator("iframe").getAttribute("src")) || "";
  const id = new URL(src).searchParams.get("instance") || "";
  const menu = page.locator(".row-menu[role=menu]");
  await expect(async () => {
    const dock = sidebar(page).locator(
      `#agents .dock-entry[data-instance="${id}"] .dock-app`,
    );
    const grip = pane.locator(".app-grip");
    if (await grip.count()) {
      // its handle over its corner: right-clicked (dragged, it moves the panel)
      await grip.click({ button: "right", timeout: 2000 });
    } else if (await dock.count()) {
      throw new Error("the panel has no handle yet");
    } else {
      const row = await appRow(page, id);
      await row.click({ button: "right", timeout: 2000 });
    }
    await expect(menu).toHaveCount(1, { timeout: 2000 });
  }).toPass({ timeout: 15_000 });
  return menu;
}

/** App instance `id`'s row as the list has it now: its own, or, the app in a task, its row in the task's card (each
 * task's row hovered in turn, the pointer coming from off the list, till the card that has it). Throws where neither
 * is (yet): panelMenu looks again. */
async function appRow(page: Page, id: string): Promise<Locator> {
  const tasks = sidebar(page).locator("#agents .agent.task");
  for (let i = 0; i < (await tasks.count()); i++) {
    await page.mouse.move(0, 0); // the pointer come from off the list: the card shown afresh
    await tasks.nth(i).hover({ timeout: 2000 });
    const card = sidebarPopupPage(page).locator(".actor-card.live");
    await expect(card).toBeVisible({ timeout: 2000 });
    const row = card.locator(`.c-app-row[data-instance="${id}"] .c-row`);
    if (await row.count()) return row;
  }
  throw new Error(
    `app instance ${id}: no row of its in the list, nor in a task's card`,
  );
}

/** An app's panel (`pane`) closed, the app left open: "Close panel" picked from its menu (panelMenu). */
export async function closePanel(page: Page, pane: Locator) {
  await (
    await panelMenu(page, pane)
  )
    .getByRole("menuitem", { name: /Close panel/ })
    .click();
  await page.mouse.move(0, 0); // the task's card, if one was shown for it, put away
}

/** An agent attached to an app's instance (or detached), put in the app's task as an app puts its own agent -- the
 * platform's control routes /_test/attach and /_test/detach (DESIGN.md step 44: the page attaches no agent to an app),
 * which a test's platform answers when serve.py is asked for them (LIGHTHOUSE_SERVE_TEST_CONTROL=1). */
export async function attachTo(
  page: Page,
  gatherer: string,
  instance: string,
  channel: string,
  on = true,
) {
  const r = await page.request.post(`/_test/${on ? "attach" : "detach"}`, {
    data: { gatherer, instance, channel },
  });
  expect(r.ok(), await r.text()).toBe(true);
}

/** App `data.app` opened as POST /api/apps/open opens it -- and, given `data.channel`, that agent put with it, in its
 * task, as an app puts its own (attachTo: DESIGN.md step 44, an app opened for an actor is only opened) -> the open's
 * answer. */
export async function openApp(
  page: Page,
  {
    data,
  }: {
    data: { app: string; gatherer: string; channel?: string } & Record<
      string,
      unknown
    >;
  },
) {
  const { channel, ...rest } = data;
  const r = await page.request.post("/api/apps/open", { data: rest });
  if (channel && r.ok())
    await attachTo(
      page,
      data.gatherer,
      String(((await r.json()) as { id: string }).id),
      channel,
    );
  return r;
}

/** Where a panel's native page is asked kept, as the desktop app is told it: in the page's own coordinates, the app and
 * instance it is of, and whether something covers it. */
export type NativeStage = {
  target: string;
  app: string;
  key: string;
  x: number;
  y: number;
  w: number;
  h: number;
  covered: boolean;
};

/** The desktop app, played in the page for an app whose panel places native pages (`native_view`: its panel's
 * lighthouse.ui.nativePlace): what the desktop app's preload gives the page (frontend/desktop/src/preload.cts's
 * `window.agApp`), so the page takes itself to be in the desktop app. Called before the page loads. `stages()`: where
 * the page last asked the native pages kept; `still(target, url)`: a page's still picture sent, as the desktop app
 * sends one while the page is covered (url null: none); `drawn()`: the pages whose still picture a panel has said it
 * drew (lighthouse.ui.nativeDrawn), in order; `released()`: the mouse's button let go over a native page, which the page
 * never hears, as the desktop app tells it (agApp.onReleased). */
export async function desktopApp(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as Record<string, unknown>;
    const placed: unknown[] = [];
    const drawn: string[] = [];
    const released: (() => void)[] = [];
    w.__lighthouseDesktop = { placed, drawn, still: null, released };
    w.agApp = {
      native: true,
      place: (stages: unknown) => placed.push(stages),
      onStill: (cb: unknown) =>
        ((w.__lighthouseDesktop as Record<string, unknown>).still = cb),
      stillDrawn: (target: string) => drawn.push(target),
      focusPlatform: () => {},
      onReleased: (cb: () => void) => released.push(cb),
    };
  });
  type Played = {
    placed: NativeStage[][];
    drawn: string[];
    still: ((s: { target: string; url: string | null }) => void) | null;
    released: (() => void)[];
  };
  type InPage = { __lighthouseDesktop: Played };
  return {
    stages: () =>
      page.evaluate(
        () =>
          (window as unknown as InPage).__lighthouseDesktop.placed.at(-1) || [],
      ),
    still: (target: string, url: string | null) =>
      page.evaluate(
        ([target, url]) => {
          const d = (window as unknown as InPage).__lighthouseDesktop;
          if (!d.still) throw new Error("the page asked for no still pictures");
          d.still({ target: target as string, url });
        },
        [target, url] as const,
      ),
    drawn: () =>
      page.evaluate(() =>
        (window as unknown as InPage).__lighthouseDesktop.drawn.slice(),
      ),
    released: () =>
      page.evaluate(() =>
        (window as unknown as InPage).__lighthouseDesktop.released.forEach((cb) =>
          cb(),
        ),
      ),
  };
}
