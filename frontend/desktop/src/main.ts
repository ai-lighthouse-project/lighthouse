// The ag desktop app (frontend/desktop/DESIGN.md): the platform in a window of its own. It works exactly as the platform in a
// browser does -- the same page, from the same server -- but for the Browser, whose tabs are native pages placed over
// its pane (browsers.ts). It finds or starts that server, holds its window, and keeps the Browsers' pages.
//
// A WINDOW ONTO A SERVER (DESIGN.md, "Step 27", 2): a page asking to open the address of one of this home's windows onto
// another machine's Lighthouse (Settings' Connect: servers.ts) gets a window of the app's own onto it -- its title the
// machine's, its own Browser pages driven over its own link (that window's /api/desktop, its token), so a Browser of
// that Lighthouse draws its pages here.
//
// A WINDOW OF A PAGE'S OWN (DESIGN.md, "Step 29"): a platform's page asking (its preload's agApp.openWindow: an actor's
// pane, an app's panel or a screen tab (29.2) dragged out of its window, or "Open in new window") gets a window of the
// app's own -- since 29.3 a whole Lighthouse, as this home's main window is (its list, top bar and tabs), starting with what
// was taken out: its platform's page at the address its spec makes (windows.ts), sharing the Browsers' pages and link of
// the window it came from, each Browser page drawn in whichever window shows its panel. Closing it closes its tabs (its
// pages handed back to the platform's main window, kept open; its actors go on).
//
// ITS WINDOWS TOGETHER (29.3): each page of a platform tells what it holds (agApp.tellHolds: the tasks in its tabs, the
// items it shows), and is told what the others of that platform hold ("ag:elsewhere") -- a click on something another
// holds goes there (agApp.goTo: that window in front, told to show it, "ag:go" -- 29.4: with what its app's panel is
// handed, a link clicked); told which of them is in front
// ("ag:front": what wants the reader pops up in that one alone); and a tab dragged from one onto another's tabs' bar
// is put there and closed where it came from (agApp.tabIn -> "ag:tab-taken"), the snapshot of it out of sight while it
// is over that bar (agApp.tabOver).
//
// DRAGGED OUT AS CHROME'S TABS ARE (29.2; drag-out.ts): while a pane, an item's row or a tab is dragged (the page's
// agApp.dragOut), a snapshot of it follows the pointer once it is out of the window, the window it would open loaded
// out of sight meanwhile (kept from the Browsers' pages till it is shown: `join`); let go out there, that window is shown
// at once where the snapshot is. Every way the drag ends puts the snapshot away and closes a window loaded for nothing.
//
// A WEB PAGE ASKED FOR AWAY FROM A PAGE (29.6) -- a popup or a navigation to another site: a live HTML block's link, an
// app panel's link to a tab of its own, a middle click -- is handed to that page (its preload's onOpenUrl), which opens
// it in its own Browser; only one it can't (no app of its takes web pages), and any other link (mailto:), goes to the
// user's browser. The page's own navigations (its origin, a reload) are left as they are.
//
// Every window of the app is opened in one place, `openWindow`, by what it shows: this home's Lighthouse, another
// machine's, or an item or a tab of either's page.
//
// ITS CODE CHANGED (relaunch.ts): once its build (dist/, where this runs from: `lighthouse update` builds it again where
// its commits change it) has settled with code other than what it runs, the app relaunches itself -- not while the
// user holds the mouse's button in one of its pages (a drag) or a site's permission ask waits on them -- its windows
// onto servers and its pages' own kept -- each with its tabs as they are (29.3) -- and opened again once this home's
// page is up. Quit (Cmd+Q) and started again, only the main window comes back, as a browser's does.
import { app, BrowserWindow, ipcMain, Menu, nativeTheme, screen, shell, View, type WebContents } from "electron";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { putAway, putBack } from "./away.ts";
import { appToken, Link, Pages, type Dialog, type Stage } from "./browsers.ts";
import { connect, DEFAULT_PORT, homeOf, loginEnv } from "./platform.ts";
import { appMenu } from "./keys.ts";
import { editItems, spellingItems, tidy } from "./menu.ts";
import { profileOf } from "./profile.ts";
import {
  clientFolders,
  clientsRoot,
  clientWindows,
  lighthouseAt,
  serverWindowAt as serverWindowIn,
  type ServerWindow,
} from "./servers.ts";
import { notePage, show as showPlatform } from "./shown.ts";
import {
  LEAST,
  MAX_LAYOUT,
  nextTo,
  placeOf,
  sameSpec,
  windowAddress,
  windowSpecOf,
  type Bounds,
  type WindowSpec,
} from "./windows.ts";
import { codeOf, keepReopen, Presses, takeReopen, watchCode, type Reopen } from "./relaunch.ts";
import { DragOut } from "./drag-out.ts";
import { dragAskOf } from "./drags.ts";
import { whenDrawn } from "./drawn.ts";
import { unseen, UNSEEN } from "./unseen.ts";

const HERE = path.dirname(fileURLToPath(import.meta.url));
/** the code this app runs: its build's, as it started (relaunch.ts) */
const RUNNING = codeOf(HERE);
const log = (...parts: unknown[]) => console.log(new Date().toISOString(), ...parts);

/** --home DIR and --port N, wherever they are among the arguments (Electron's own come first). */
function option(name: string): string | undefined {
  const argv = process.argv;
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === name) return argv[i + 1];
    if (argv[i].startsWith(name + "=")) return argv[i].slice(name.length + 1);
  }
  return undefined;
}

const home = homeOf(process.env, option("--home"));
/** (step 32.1) Where this machine's clients of Lighthouse servers live: each a window onto its server, as a home's is. */
const clients = clientsRoot(process.env);
/** The window onto a server -- this home's, or a client's -- whose origin `url` is, if one is open. */
const serverWindowAt = (at: string, url: string): ServerWindow | null => serverWindowIn(at, url, clients);

/** (step 32.1) Whether this machine is a client's alone: no home folder, and a client (running or not). Then the app
 * starts no home and makes no home folder -- its own files are kept in the clients' folder (`userData` below). Said
 * once, as it starts. */
const clientsOnly = !existsSync(home) && clientFolders(clients).length > 0;

/** (step 32.1) What the app opens as it starts, or is asked to show: this machine's home -- unless it is a client's
 * alone -- then each client's window onto its server that is open. */
function boot(): void {
  if (!clientsOnly) {
    if (!win) openWindow({ kind: "home" });
    else putBack(win);
  }
  for (const server of clientWindows(clients)) openWindow({ kind: "server", server });
}
const port = Number(option("--port")) || DEFAULT_PORT;
const RETRY = "ag-retry:";
/** The key a platform's page keeps its layout under (the compositor's core/model/layout.ts's KEY): a page's own window's
 * in that window's own storage. */
const LAYOUT_KEY = "ag-platform-layout";
// The app's icon, the Lighthouse mark as a macOS app's (drawn by frontend/packages/ui/art/logo.py): the Dock's, and the window's elsewhere.
const ICON = path.join(HERE, "..", "icon.png");

app.setName("Lighthouse"); // the name it shows: its menu's About, Hide and Quit (the Dock's is its bundle's)
// The app's own files go in Lighthouse's home, as the platform's do (profile.ts) -- a client's alone, in its clients'
// folder: no home folder made (step 32.1).
app.setPath("userData", clientsOnly ? path.join(clients, "desktop") : profileOf(home));

/** A window of the app's: the platform's page in it, its Browsers' native pages, and their link to the platform. Each
 * window made here has its own (`made`); one platform has one desktop link, so a window of a platform another window
 * already shows (one of a page's own: step 29) shares that one's Pages and Link -- and does not stop or forget them as
 * it closes. */
interface Shown {
  w: BrowserWindow;
  /** what it shows: this home's Lighthouse, a server's, or (a page's own window) either's again (`of`'s) */
  kind: Showing["kind"];
  pages: Pages | null;
  link: Link | null;
  /** the server whose Lighthouse it shows (null: this home's own) */
  server: ServerWindow | null;
  /** a page's own: the platform's main window -- its Pages and Link -- and what it opened with */
  of: Shown | null;
  spec: WindowSpec | null;
  /** (29.3) what its page holds, as it last told: the tasks in its tabs, the items it shows */
  holds?: { tasks: string[]; items: string[] };
  /** one loaded out of sight (a drag out: 29.2): its joining its Pages, once shown -- the stages its page told
   * meanwhile, placed then -- and whether it has been drawn */
  join?: (() => void) | null;
  staged?: Stage[] | null;
  ready?: boolean;
  /** (29.5) its page has said it is drawn (ag:window-drawn); and, made out of sight, what shows it then (shownDrawn) */
  drawn?: boolean;
  whenDrawn?: (() => void) | null;
  /** (29.8) opened over a window in full screen, unable to be in full screen itself: what makes it able, as it is shown
   * (`inSight`) */
  able?: (() => void) | null;
}
/** What a window is opened for (`openWindow`): this home's Lighthouse, the app's main window; another machine's (27.2); or
 * a window of a page's own (29, a whole Lighthouse since 29.3), the page `of` shows' platform's, starting with `spec`, at
 * `place` on the screen. */
type Showing =
  | { kind: "home" }
  | { kind: "server"; server: ServerWindow; place?: Bounds }
  | {
      kind: "window";
      of: Shown;
      spec: WindowSpec;
      place: Bounds;
      hidden?: boolean;
      over?: BrowserWindow;
      background?: string;
    };

let win: BrowserWindow | null = null; // this home's window
let platform: URL | null = null;
const shown = new Set<Shown>(); // every window that holds a platform's page: this home's, and each onto a server
let quitting = false;

/** The window whose platform page `sender` is. */
const shownBy = (sender: WebContents): Shown | null => [...shown].find((s) => s.w.webContents === sender) ?? null;

unseen(); // (LIGHTHOUSE_DESKTOP_UNSEEN=1, its end-to-end tests': out of the user's way, unseen.ts)

if (!app.requestSingleInstanceLock()) app.quit(); // one app per home: a second start shows the first one's window
app.on("second-instance", () => {
  if (!win) return void boot();
  if (win.isMinimized()) win.restore();
  win.focus();
});

// ---- the window's place, kept between runs ------------------------------------------------------------------------

const placeFile = () => path.join(app.getPath("userData"), "window.json");

function savedPlace(): Partial<Bounds> {
  try {
    return JSON.parse(readFileSync(placeFile(), "utf8")) as Bounds;
  } catch {
    return { width: 1440, height: 900 };
  }
}

function keepPlace(w: BrowserWindow): void {
  const save = () => {
    try {
      writeFileSync(placeFile(), JSON.stringify(w.getNormalBounds()));
    } catch {
      // nowhere to keep it: the next window opens at the default place
    }
  };
  w.on("resized", save);
  w.on("moved", save);
  w.on("close", save);
}

// ---- links: the platform's own in the app, a web page in its own Browser (29.6), the rest in the user's browser ---

/** Whether `url` is of origin `own` (null: none yet). */
function sameOrigin(url: string, own: string | null): boolean {
  try {
    return own !== null && new URL(url).origin === own;
  } catch {
    return false;
  }
}

function outside(url: string): void {
  if (/^(https?|mailto):/i.test(url)) void shell.openExternal(url);
}

/** (29.6) The platform's pages that take the web pages asked to be opened away from them (their preload's onOpenUrl),
 * to open them in a Browser of their own. */
const takesUrls = new WeakSet<WebContents>();
const takes = (w: BrowserWindow | null): w is BrowserWindow => !!w && !w.isDestroyed() && takesUrls.has(w.webContents);
ipcMain.on("ag:takes-urls", (event) => {
  if (shownBy(event.sender)) takesUrls.add(event.sender);
});
// one the page could not open (no app of its takes web pages): the user's browser's, as before
ipcMain.on("ag:outside", (event, url: unknown) => {
  if (shownBy(event.sender) && typeof url === "string" && /^https?:/i.test(url)) void shell.openExternal(url);
});
/** `url`, asked to be opened away from window `w`'s page -- a popup, a navigation: a web page handed to the page that
 * takes it (`w`'s, else -- a platform page's window of its own, which has no preload -- the one it was opened from,
 * `via`'s), opened in its Browser; else, and any other (mailto:), the user's browser's. */
function away(w: BrowserWindow, url: string, via: () => BrowserWindow | null): void {
  const to = takes(w) ? w : via();
  if (!takes(to) || !/^https?:/i.test(url)) return outside(url);
  if (to !== w) raise(to);
  to.webContents.send("ag:open-url", url);
}

/** A window's links: its own platform's pages in the app (`own`: its origin), a window onto a server in a window of
 * its own, a web page in its page's Browser (29.6: `away`; `via`, the window it was opened from), the rest in the user's
 * browser. */
function wire(w: BrowserWindow, own: () => string | null, via: () => BrowserWindow | null = () => null): void {
  w.webContents.setWindowOpenHandler(({ url }) => {
    const server = serverWindowAt(home, url);
    if (server) {
      openWindow({ kind: "server", server });
      return { action: "deny" };
    }
    // A platform page a link opens in a new tab: a window of its own, as in a browser -- with no preload, so a Browser
    // shown there streams as in a browser (only a platform's own window holds native pages).
    if (sameOrigin(url, own()))
      return { action: "allow", overrideBrowserWindowOptions: { show: !UNSEEN, webPreferences: { preload: "" } } };
    away(w, url, via);
    return { action: "deny" };
  });
  w.webContents.on("did-create-window", (child) => {
    if (UNSEEN) child.show(); // (made hidden: unseen.ts shows it its way)
    wire(child, own, () => (takes(w) ? w : via()));
  });
  // Right-click: a browser's menu (Electron shows none of its own), with the spellchecker's fixes for a misspelled word
  // -- in any text box of the page, its apps' panels' too. Where the page has a menu of its own, it shows that instead.
  w.webContents.on("context-menu", (_e, p) => {
    const items = tidy([...spellingItems(w.webContents, p), ...editItems(p)]);
    if (items.length) Menu.buildFromTemplate(items).popup({ window: w });
  });
  w.webContents.on("will-navigate", (event, url) => {
    if (url.startsWith(RETRY)) {
      event.preventDefault();
      void show(w);
    } else if (!sameOrigin(url, own()) && !url.startsWith("data:")) {
      event.preventDefault();
      away(w, url, via);
    }
  });
}

// ---- the windows ---------------------------------------------------------------------------------------------------

/** A short page of the app's own in the window: while the platform starts, or why it couldn't -> once its load is over,
 * however it ended (cut off by another load: that one's). */
function note(w: BrowserWindow, text: string, retry = false): Promise<void> {
  return w.loadURL(notePage(text, nativeTheme.shouldUseDarkColors, retry ? RETRY : undefined)).catch(() => {});
}

/** The platform in the window: its page once it is found -- or started -- and the note shown meanwhile has loaded
 * (shown.ts: one load at a time). */
function show(w: BrowserWindow): Promise<void> {
  return showPlatform({
    note: (text, retry) => note(w, text, retry),
    find: async () => {
      // Opened from the Finder or the Dock, the app has none of the user's shell's environment: a platform it starts
      // gets the login shell's (PATH, API keys), as one started in a terminal would.
      const url = await connect(home, port, () => (process.env.SHLVL ? process.env : loginEnv(process.env)));
      platform = new URL(url);
      const s = shownBy(w.webContents);
      if (s && !s.link && s.pages) {
        s.link = new Link(s.pages, `ws://${platform.host}/api/desktop`, () => appToken(home), log);
        s.link.start();
      }
      return url;
    },
    load: (url) =>
      w.loadURL(url).then(() => {
        if (w === win) reopen(); // (this home's page up: the windows a relaunch kept opened again)
      }),
  }, home);
}

/** A window brought in front of the user's. */
function raise(w: BrowserWindow): void {
  if (w.isMinimized()) w.restore();
  w.show();
  w.focus();
}

/** The origin of the platform whose page window `s` shows (a page's own window: its main window's), if known yet. */
const originOf = (s: Shown): string | null => (s.of ? originOf(s.of) : s.server ? s.server.origin : (platform?.origin ?? null));

/** THE ONE PLACE a window of the app is opened, by what it shows (module doc) -> its window, or none. */
function openWindow(what: Showing): Shown | null {
  if (what.kind === "home") return openHome();
  if (what.kind === "server") return openServer(what.server, what.place);
  return openOwn(what.of, what.spec, what.place, what.hidden, what.over, what.background);
}

/** A platform's window: `title`'s, its Browsers' pages in it, their downloads in `folder`'s apps' data folders.
 * `hidden`: made out of sight, for shownDrawn to show (29.5). */
function made(
  title: string,
  folder: string,
  server: ServerWindow | null,
  place: Partial<Bounds>,
  hidden = false,
): Shown {
  const w = new BrowserWindow({
    ...place,
    show: !hidden && !UNSEEN, // (unseen.ts: made hidden, then shown its way)
    title,
    icon: ICON,
    backgroundColor: nativeTheme.shouldUseDarkColors ? "#1b1b1d" : "#fafafa",
    webPreferences: { contextIsolation: true, sandbox: true, preload: path.join(HERE, "preload.cjs") },
  });
  if (UNSEEN && !hidden) w.show();
  const pages = new Pages(w, log, (target, url) => !w.isDestroyed() && w.webContents.send("ag:still", { target, url }), {
    pagePreload: path.join(HERE, "page-preload.cjs"),
    downloads: (name: string) => path.join(folder, "apps", name, "data", "downloads"), // its data folder's: it may serve them
    permissions: path.join(app.getPath("userData"), "permissions.json"),
    profiles: path.join(app.getPath("userData"), "profiles.json"),
  }, () => (w.isDestroyed() ? 1 : w.webContents.getZoomFactor()));
  pages.onPress = () => !w.isDestroyed() && w.webContents.send("ag:pressed");
  pages.onRelease = () => {
    presses.letGo(); // (let go over a native page: its page never hears it)
    if (!w.isDestroyed()) w.webContents.send("ag:released");
  };
  pages.keysHome(w.webContents); // the keys given back to it from a page that took them unasked (an agent's at work)
  const s: Shown = { w, kind: server ? "server" : "home", pages, link: null, server, of: null, spec: null };
  shown.add(s);
  followPresses(w);
  followFront(w);
  // its pages' own windows closed before it -- their pages handed back to it as each closes (Pages.dropWindow) -- on a
  // Mac only as the app quits (closing it hides it, they stay: openHome)
  w.on("close", () => {
    if (process.platform === "darwin" && s.kind === "home" && !quitting) return;
    for (const x of [...shown]) if (x.of === s && !x.w.isDestroyed()) x.w.close();
  });
  w.on("closed", () => {
    s.link?.stop();
    s.pages?.forget();
    s.link = null;
    s.pages = null;
    shown.delete(s);
    tellElsewhere(s);
  });
  return s;
}

/** This home's window: the app's main one, its place kept between runs. */
function openHome(): Shown {
  const s = made("Lighthouse", home, null, savedPlace());
  const w = (win = s.w);
  keepPlace(w);
  wire(w, () => platform?.origin ?? null);
  // Closing the window is not quitting (frontend/desktop/DESIGN.md): on a Mac it is hidden, its Browsers' pages kept open (the
  // agent may be using them), until Cmd+Q; its Dock icon shows it again. In full screen, it leaves it first and goes
  // back to it as it is shown (away.ts): hidden there, its Space stayed, black and empty.
  w.on("close", (event) => {
    if (process.platform === "darwin" && !quitting) {
      event.preventDefault();
      putAway(w);
    }
  });
  w.on("closed", () => (win = null));
  void show(w);
  return s;
}

/** A window onto a server's Lighthouse (module doc): the one open shown, else one made -- its page loaded, its link to that
 * window's platform started with its token; made out of sight, shown once its page is drawn (29.5: shownDrawn). Closing
 * it closes it (its Browsers' pages pause until it is opened again). */
function openServer(server: ServerWindow, place: Bounds | Partial<Bounds> = { width: 1440, height: 900 }): Shown {
  const had = [...shown].find((s) => s.kind === "server" && s.server?.machine === server.machine);
  if (had && had.server?.origin === server.origin) {
    raise(had.w);
    return had;
  }
  had?.w.close(); // (one onto that machine's window from before: its address has changed)
  const s = made(`Lighthouse · ${server.machine}`, server.folder, server, place, true);
  s.w.on("page-title-updated", (event) => event.preventDefault()); // (its title names the server)
  wire(s.w, () => server.origin);
  s.link = new Link(s.pages as Pages, `ws://${new URL(server.origin).host}/api/desktop`, () => appToken(server.folder), log);
  s.link.start();
  void s.w.loadURL(`${server.origin}/`).catch((err: Error) => note(s.w, `${server.machine}'s Lighthouse: ${err.message}`));
  void shownDrawn(s);
  return s;
}

/** A window of a page's own (module doc), the platform's of main window `of`, at `place`, starting with `spec`: its page
 * at the address the spec makes, the Browsers' pages `of`'s, each drawn in this window while its panel is here. Closed,
 * its pages go back to `of`'s window, kept open; its tabs closed with it. `hidden`: made out of sight, joining the
 * Browsers' pages -- and the windows that hold something -- once shown (`reveal`). `over`: the window it is opened
 * from -- in full screen, it opens over that one, in its Space, not in full screen of its own (`aside`); able to be
 * once it is in sight there (29.8: `inSight`). */
function openOwn(
  of: Shown, spec: WindowSpec, place: Bounds, hidden = false, over?: BrowserWindow, background?: string,
): Shown | null {
  const origin = originOf(of);
  if (!origin || of.w.isDestroyed()) return null;
  const aside = !!over && !over.isDestroyed() && over.isFullScreen();
  const w = new BrowserWindow({
    ...place,
    show: !hidden && !UNSEEN, // (unseen.ts: made hidden, then shown its way)
    // (macOS opens a window that can be in full screen in full screen, in a Space of its own, while the window it is
    // opened from is: the user taken away from that one. One that can't is opened over it, in its Space)
    fullscreenable: !aside,
    useContentSize: true,
    minWidth: LEAST.width, // (no smaller: Chat's narrow form whole in it, at the least)
    minHeight: LEAST.height,
    title: spec.name || "Lighthouse",
    icon: ICON,
    backgroundColor: background ?? (nativeTheme.shouldUseDarkColors ? "#1b1b1d" : "#fafafa"),
    webPreferences: { contextIsolation: true, sandbox: true, preload: path.join(HERE, "preload.cjs") },
  });
  if (UNSEEN && !hidden) w.show();
  const s: Shown = { w, kind: "window", pages: of.pages, link: of.link, server: of.server, of, spec };
  if (aside && over) {
    // (29.8) able to be in full screen, as any window, once in sight over that window (`inSight`) -- or once that
    // window leaves full screen first, its Space gone, this one on the desktop with it
    const able = () => !w.isDestroyed() && w.setFullScreenable(true);
    s.able = able;
    over.once("leave-full-screen", able);
    w.once("closed", () => !over.isDestroyed() && over.off("leave-full-screen", able));
    if (!hidden) inSight(s);
  }
  shown.add(s);
  followPresses(w);
  followFront(w);
  w.once("ready-to-show", () => (s.ready = true));
  const tell = (channel: string, ...args: unknown[]) => !w.isDestroyed() && w.webContents.send(channel, ...args);
  const join = () =>
    of.pages?.addWindow(w, w.webContents, {
      zoom: () => (w.isDestroyed() ? 1 : w.webContents.getZoomFactor()),
      still: (target, url) => tell("ag:still", { target, url }),
      pressed: () => tell("ag:pressed"),
      released: () => {
        presses.letGo(); // (let go over a native page: its page never hears it)
        tell("ag:released");
      },
    });
  if (hidden) s.join = join;
  else join();
  wire(w, () => originOf(of));
  w.on("close", () => of.pages?.dropWindow(w)); // (its views still to be had: before it is gone)
  w.on("closed", () => {
    shown.delete(s);
    tellElsewhere(s);
  });
  void w.loadURL(windowAddress(origin, spec)).catch((err: Error) => note(w, `${spec.name || "Lighthouse"}: ${err.message}`));
  return s;
}

/** (29.5) Window `s`, made out of sight, shown in front once its page says it is drawn (drawn.ts) -- `first` done just
 * before -> once it is (or it is gone). */
function shownDrawn(s: Shown, first?: () => void): Promise<void> {
  return whenDrawn(s.w, s, () => {
    first?.();
    raise(s.w);
    inSight(s);
  });
}
/** (29.8) Window `s` just shown: one opened over a window in full screen (openOwn's `aside`), unable to be in full
 * screen so macOS opened it there, in that window's Space, made able now -- as Chrome's tab dragged out of a window in
 * full screen is once let go -- its green button then taking it to a Space of its own. (macOS decides where a window
 * goes as it is shown: made able at once after, it stays, as the live check of 2026-12-15 found.) */
function inSight(s: Shown): void {
  const able = s.able;
  s.able = null;
  able?.();
}
/** Window `s`, a page's own made out of sight (a drag out: 29.2, 29.5), shown with its content at `place` once it is
 * drawn (shownDrawn) -- its Browsers' pages its own from then on, what it holds counted -> once it is. */
function reveal(s: Shown, place: Bounds): Promise<void> {
  s.w.setContentBounds(place);
  return shownDrawn(s, () => joined(s));
}
/** Window `s`, a page's own made out of sight, now seen: its Browsers' pages its own (the stages its page told meanwhile,
 * placed), what it holds counted. */
function joined(s: Shown): void {
  const join = s.join;
  s.join = null;
  if (!join) return;
  join();
  if (s.staged) s.pages?.place(s.staged, s.w);
  s.staged = null;
  tellElsewhere(s);
}
/** (29.7) Window `s`, a page's own made out of sight for a window asked for (a menu's, a link's), shown in front at
 * once at `place` -- the window's own bounds (`content`: its content's) -- as a browser's new window is, covered by a
 * plain view of its background till its page says it is drawn (whenDrawn: 29.5's wait), so its page's start is never
 * seen; then uncovered, its Browsers' pages its own (`joined`) -> once it is uncovered. */
function shownCovered(s: Shown, place: Bounds, content: boolean): Promise<void> {
  if (content) s.w.setContentBounds(place);
  else s.w.setBounds(place);
  const off = covered(s.w);
  raise(s.w);
  inSight(s);
  return whenDrawn(s.w, s, () => {
    off();
    joined(s);
  });
}
/** Window `w`'s page covered by a plain view of the window's background, as big as its content as it changes -> what
 * takes the cover away. */
function covered(w: BrowserWindow): () => void {
  const cover = new View();
  cover.setBackgroundColor(w.getBackgroundColor());
  const fit = () => {
    if (w.isDestroyed()) return;
    const { width, height } = w.getContentBounds();
    cover.setBounds({ x: 0, y: 0, width, height });
  };
  fit();
  w.contentView.addChildView(cover);
  w.on("resize", fit);
  return () => {
    if (w.isDestroyed()) return;
    w.off("resize", fit);
    w.contentView.removeChildView(cover);
  };
}

/** (29.7) Where a window opened from window `w` -- by a menu, a link -- goes: as big as `w` (in full screen, as big as
 * it is out of it: its normal bounds), a little down and right of it, kept whole on its display (windows.ts's nextTo). */
function nextPlace(w: BrowserWindow): Bounds {
  const from = w.isFullScreen() ? w.getNormalBounds() : w.getBounds();
  return nextTo(from, screen.getDisplayMatching(w.getBounds()).workArea);
}

/** Where a window of a page's own goes, asked by window `from`'s page (`at`: its content's place in that page's pixels):
 * on the display under that point, as such a window opens there (windows.ts's placeOf). */
function ownPlace(from: Shown, at: unknown): Bounds {
  const content = from.w.getContentBounds(),
    zoom = from.w.webContents.getZoomFactor();
  const anywhere = { x: -1e6, y: -1e6, width: 2e6, height: 2e6 };
  const point = placeOf(at, content, zoom, anywhere);
  return placeOf(at, content, zoom, screen.getDisplayNearestPoint({ x: point.x, y: point.y }).workArea);
}

// ---- relaunched as its code changes (module doc) -----------------------------------------------------------------

/** The windows whose platform page the user holds the mouse's button in now (a drag of the page's own, in any of its
 * frames): no relaunch till they let go (relaunch.ts's Presses). */
const presses = new Presses();
function followPresses(w: BrowserWindow): void {
  const id = w.webContents.id;
  w.webContents.on("before-mouse-event", (_e, m) => presses.seen(id, m));
  w.on("closed", () => presses.forget(id));
}
/** Whether the user is in the middle of something a relaunch would cut: a drag, a site's permission ask. */
const busy = (): boolean => presses.any || Pages.prompting > 0 || dragging !== null;
const reopenFile = () => path.join(app.getPath("userData"), "reopen.json");
/** ms between looks at whether the user is still busy, before a relaunch */
const BUSY_AGAIN = 1000;

/** ms a page has to say what its window's layout is, as the app relaunches */
const LAYOUT_WAIT = 1000;
/** The layout window `s`'s page keeps (its tabs, as its store keeps them in that window's own storage) -- none if it
 * can't say in time, or it is too big to carry. */
async function layoutOf(s: Shown): Promise<string | null> {
  const read = s.w.webContents
    .executeJavaScript(`sessionStorage.getItem(${JSON.stringify(LAYOUT_KEY)})`, true)
    .then((v: unknown) => (typeof v === "string" && v.length <= MAX_LAYOUT ? v : null))
    .catch(() => null);
  return Promise.race([read, new Promise<null>((r) => setTimeout(() => r(null), LAYOUT_WAIT))]);
}
/** The windows a relaunch opens again: each onto a server; each of a page's own, with its tabs as they are (else as it
 * opened); where each was. */
async function keptWindows(): Promise<Reopen> {
  const at = (w: BrowserWindow): Bounds => {
    const [x, y] = w.getPosition(),
      [width, height] = w.getContentSize();
    return { x, y, width, height };
  };
  const live = [...shown].filter((s) => !s.w.isDestroyed());
  const own = live.filter((s) => s.kind === "window" && s.spec && s.of && !s.join);
  const layouts = await Promise.all(own.map(layoutOf));
  return {
    at: Date.now(),
    servers: live.filter((s) => s.kind === "server" && s.server).map((s) => ({ origin: s.server!.origin, bounds: s.w.getBounds() })),
    items: own.map((s, i) => ({
      of: s.of!.server?.machine ?? "",
      spec: layouts[i] ? ({ kind: "kept", layout: layouts[i] } as WindowSpec) : s.spec!,
      bounds: at(s.w),
    })),
  };
}
let relaunching = false;
/** The app relaunched on its new code: once the user isn't busy, its windows kept, then quit and started again. */
function relaunch(): void {
  if (relaunching) return;
  if (busy()) return void setTimeout(relaunch, BUSY_AGAIN);
  relaunching = true;
  log("its code changed: relaunching");
  void keptWindows().then((kept) => {
    keepReopen(reopenFile(), kept);
    quitting = true;
    app.relaunch();
    app.quit();
  });
}
let reopened = false;
/** The windows the last relaunch kept, opened again (once): each server's (its window still serving), then each of a
 * page's own, of this home's page or of a server's opened again -- as 29.2 kept them too (an item's, a tab's). */
function reopen(): void {
  if (reopened) return;
  reopened = true;
  const r = takeReopen(reopenFile());
  if (!r) return;
  for (const s of r.servers) {
    const server = serverWindowAt(home, `${s.origin}/`);
    if (server) openWindow({ kind: "server", server, place: s.bounds });
  }
  const mine = [...shown].find((s) => s.kind === "home");
  for (const i of r.items) {
    const of = i.of ? [...shown].find((s) => s.kind === "server" && s.server?.machine === i.of) : mine;
    const spec = windowSpecOf(i.spec);
    if (of && spec) openWindow({ kind: "window", of, spec, place: i.bounds });
  }
}

// ---- dragged out (module doc; drag-out.ts) -------------------------------------------------------------------------

/** The drag out of a window going on, if one is: the window it came from, its following, the window it would open --
 * loaded out of sight once the pointer was out -- whether that was shown (`taken`), and once it is up. */
let dragging: { from: Shown; out: DragOut; prepared: Shown | null; taken: boolean; up?: Promise<void> } | null = null;
/** The drag out over, however it ended: its snapshot put away (once the window shown in its place is up), a window
 * loaded for it and never shown closed. */
function endDrag(): void {
  const d = dragging;
  dragging = null;
  if (!d) return;
  d.out.end(d.up);
  if (d.prepared && !d.taken && !d.prepared.w.isDestroyed()) d.prepared.w.destroy();
}
// A platform's page dragging something that may end in a window of its own (its preload's agApp.dragOut: drags.ts's
// ask) -> whether it is followed, once what it drags is pictured. From any window of the platform's: the window it
// would open is its main window's (`of`).
ipcMain.handle("ag:drag-out", async (event, asked: unknown) => {
  const from = shownBy(event.sender),
    ask = dragAskOf(asked);
  if (!from || !ask || from.join) return false;
  const main = from.of ?? from;
  endDrag();
  const out: DragOut = new DragOut(ask, from.w, {
    pictures: (rect) => from.pages?.picturesIn(from.w, rect) ?? Promise.resolve([]),
    prepare: (place) => {
      const d = dragging;
      if (d?.out !== out || d.prepared) return;
      d.prepared = openWindow({ kind: "window", of: main, spec: ask.spec, place, hidden: true, over: from.w });
    },
    gone: () => dragging?.out === out && endDrag(),
  });
  dragging = { from, out, prepared: null, taken: false };
  await out.pictured; // (the page's marks of the drag kept off it till then: windows.ts's dragOutStart)
  return true;
});
// Its drag over (let go, given up), from the page that asked: after any window it opened.
ipcMain.on("ag:drag-out-end", (event) => {
  if (dragging && dragging.from.w.webContents === event.sender) endDrag();
});

// Where a window's Browser panes are, from its preload: each pane's page placed over it (scaled by the page's zoom: the
// page tells them in its own pixels) -- a window loaded out of sight's, kept till it is shown.
ipcMain.on("ag:stages", (event, stages: Stage[]) => {
  const s = shownBy(event.sender);
  if (s?.join) s.staged = stages;
  else s?.pages?.place(stages, s.w);
});
// A platform's page asking for something of its own in a window of its own (its preload's agApp.openWindow: windows.ts's
// spec, where the window goes) -> whether one was made. A window of a page's own is its platform's main window's (`of`).
// One it was dragging out, loaded out of sight: shown where the drag's snapshot is.
ipcMain.handle("ag:open-window", async (event, asked: unknown) => {
  const from = shownBy(event.sender);
  const a = (asked && typeof asked === "object" ? asked : {}) as { spec?: unknown; at?: unknown; background?: unknown };
  const spec = windowSpecOf(a.spec);
  if (!from || !spec) return false;
  const d = dragging;
  if (d && d.from === from && d.prepared?.spec && !d.prepared.w.isDestroyed() && sameSpec(d.prepared.spec, spec)) {
    d.taken = true;
    d.up = reveal(d.prepared, d.out.place() ?? ownPlace(from, a.at));
    return true;
  }
  // (29.7) shown at once, as a browser's new window is -- its page covered till it is drawn (29.5) -- and answered then,
  // so what it shows is closed where it was as the window comes (windows.ts's `opened`): where the page said (let go
  // out of the window), else as big as the window it is opened from, a little down and right of it (`nextTo`)
  const said = a.at !== undefined && a.at !== null;
  const place = said ? ownPlace(from, a.at) : nextPlace(from.w);
  const background = typeof a.background === "string" && /^#[0-9a-f]{6}$/i.test(a.background) ? a.background : undefined;
  const s = openWindow({ kind: "window", of: from.of ?? from, spec, place, over: from.w, hidden: true, background });
  if (!s) return false;
  void shownCovered(s, place, said);
  return true;
});
// (29.5) A page saying it is drawn (its preload's agApp.windowDrawn: what it starts with laid out, its panels in sight
// drawn): its window, made out of sight, shown now (shownDrawn).
ipcMain.on("ag:window-drawn", (event) => {
  const s = shownBy(event.sender);
  if (!s) return;
  s.drawn = true;
  s.whenDrawn?.();
});
// (step 34) A page asking for a Lighthouse page this machine serves -- the one folder `folder` serves, its address read
// there (servers.ts's lighthouseAt): no address is taken from the page -- in a window of the app's own ("desktop") or in
// the user's browser ("browser"). Any other: refused, saying why.
ipcMain.handle("ag:open-lighthouse", (_event, asked: unknown) => {
  const a = (asked && typeof asked === "object" ? asked : {}) as { folder?: unknown; where?: unknown };
  const at = typeof a.folder === "string" && a.folder ? lighthouseAt(a.folder) : null;
  if (!at) return { opened: false, why: "not a Lighthouse page this machine serves (no home or client running there)" };
  if (a.where === "browser") void shell.openExternal(`${at.origin}/`);
  else openWindow({ kind: "server", server: at });
  return { opened: true };
});
// A page's own window asking to be closed: its last tab closed in it (its ×, Close Tab).
ipcMain.on("ag:close-window", (event) => {
  const s = shownBy(event.sender);
  if (s?.kind === "window") s.w.close();
});

// ---- its windows together (29.3: module doc) -----------------------------------------------------------------------

/** The windows of the platform main window `main` shows, in sight (none loaded out of sight for a drag): it, and its
 * pages' own. */
const family = (main: Shown): Shown[] =>
  [...shown].filter((s) => (s.of ?? s) === main && !s.join && !s.w.isDestroyed());
/** What window `s`'s family holds but `s`, told `s` ("ag:elsewhere"). */
function tellHeld(s: Shown): void {
  const tasks = new Set<string>(),
    items = new Set<string>();
  for (const x of family(s.of ?? s))
    if (x !== s) {
      for (const k of x.holds?.tasks ?? []) tasks.add(k);
      for (const k of x.holds?.items ?? []) items.add(k);
    }
  if (!s.w.isDestroyed()) s.w.webContents.send("ag:elsewhere", { tasks: [...tasks], items: [...items] });
}
/** Each other window of `s`'s family told what the others hold now (`s` changed what it holds, came, or went). */
function tellElsewhere(s: Shown): void {
  for (const x of family(s.of ?? s)) if (x !== s) tellHeld(x);
}
const strings = (v: unknown, most = 2000): string[] =>
  (Array.isArray(v) ? v : []).filter((x): x is string => typeof x === "string" && x.length <= 4000).slice(0, most);
// A page telling what it holds: the tasks in its tabs, the items it shows (as the page keys them).
ipcMain.on("ag:holds", (event, h: unknown) => {
  const s = shownBy(event.sender);
  if (!s) return;
  const r = (h && typeof h === "object" ? h : {}) as { tasks?: unknown; items?: unknown };
  s.holds = { tasks: strings(r.tasks), items: strings(r.items) };
  if (!s.join) tellElsewhere(s);
  tellHeld(s);
});
// A page's click on something another window of its platform holds (`task`; `group`'s `item`): that window -- one that
// shows the item, else one that holds the task -- in front, told to show it as the click would ("ag:go") -> whether
// one was. (29.4) `hand`: what that window's panel of it is handed (a link, as JSON), passed on as it came.
ipcMain.handle("ag:go", (event, asked: unknown) => {
  const from = shownBy(event.sender);
  const a = (asked && typeof asked === "object" ? asked : {}) as {
    task?: unknown;
    group?: unknown;
    item?: unknown;
    hand?: unknown;
  };
  if (!from || typeof a.task !== "string" || typeof a.group !== "string" || typeof a.item !== "string") return false;
  const key = `${a.group}\0${a.item}`,
    task = a.task;
  const others = family(from.of ?? from).filter((x) => x !== from);
  const to = others.find((x) => x.holds?.items.includes(key)) ?? others.find((x) => x.holds?.tasks.includes(task));
  if (!to) return false;
  raise(to.w);
  const hand = typeof a.hand === "string" && a.hand && a.hand.length <= 4000 ? a.hand : undefined;
  to.w.webContents.send("ag:go", { group: a.group, item: a.item, ...(hand ? { hand } : {}) });
  return true;
});
/** Each window told which window of its platform's is in front: it, another, or none. */
function tellFront(): void {
  const focused = BrowserWindow.getFocusedWindow();
  for (const s of shown) {
    if (s.w.isDestroyed() || s.join) continue;
    const here = focused === s.w,
      other = !here && family(s.of ?? s).some((x) => x.w === focused);
    s.w.webContents.send("ag:front", { here, other });
  }
}
let frontDue = false;
/** Window `w`'s coming in front, or leaving it, told the windows (once a go: blur then focus, as the focus moves). */
function followFront(w: BrowserWindow): void {
  const due = () => {
    if (frontDue) return;
    frontDue = true;
    setTimeout(() => {
      frontDue = false;
      tellFront();
    }, 0);
  };
  w.on("focus", due);
  w.on("blur", due);
  w.webContents.on("did-finish-load", due);
}
// A tab dragged from another window over this page's tabs' bar, which would take it (`on`), or off it: the drag's
// snapshot out of sight meanwhile -- a window of the platform the drag came from's.
ipcMain.on("ag:tab-over", (event, on: unknown) => {
  const s = shownBy(event.sender),
    d = dragging;
  if (s && d && (s.of ?? s) === (d.from.of ?? d.from)) d.out.covered(on === true);
});
// A tab (its id) dragged from another window put on this page's tabs' bar: closed in the window it came from (each
// other window of the platform told: the one holding it closes it).
ipcMain.on("ag:tab-in", (event, tab: unknown) => {
  const s = shownBy(event.sender);
  if (!s || typeof tab !== "string" || !tab || tab.length > 200) return;
  for (const x of family(s.of ?? s)) if (x !== s) x.w.webContents.send("ag:tab-taken", tab);
});
// A pane's still picture drawn by the platform (preload.cts): its page may now be hidden under it.
ipcMain.on("ag:still-drawn", (event, target: unknown) => {
  shownBy(event.sender)?.pages?.drawn(String(target));
});
// A Browser page's alert, confirm or prompt (page-preload.cts): the page waits until ag answers it (Pages.dialog) -- the
// window's whose page it is.
ipcMain.on("ag:dialog", (event, d: Dialog) => {
  const pages = [...shown].map((s) => s.pages).find((p) => p && p.idOf(event.sender) !== undefined) ?? null;
  if (pages) pages.dialog(event, d);
  else event.returnValue = d.type === "confirm" ? false : null;
});
// A word added to the user's dictionary, from a platform's page (an app's panel offering a misspelled word's fixes:
// the page asks it only as the user clicks): the system's own, as Add to Dictionary in the right-click menu adds it.
ipcMain.on("ag:learn", (event, word: unknown) => {
  const s = shownBy(event.sender);
  if (!s || typeof word !== "string") return;
  const w = word.trim();
  if (w && w.length <= 100 && !/\s/.test(w)) s.w.webContents.session.addWordToSpellCheckerDictionary(w);
});
// A platform's page asking for the keys back from a native page (a pick made: the message box next) -- not one loaded
// out of sight for a drag (29.3: a whole Lighthouse's page, its boxes asking for the keys as it loads, would take them from
// the window the drag goes on in, and end it).
ipcMain.on("ag:focus", (event) => {
  const s = shownBy(event.sender);
  if (s && !s.join) s.w.webContents.focus();
});
// A platform's page asking for its window in front: one of its notifications clicked (the page's own, the system's) --
// not one loaded out of sight.
ipcMain.on("ag:raise", (event) => {
  const s = shownBy(event.sender);
  const w = s && !s.join ? s.w : null;
  if (!w) return;
  if (w.isMinimized()) w.restore();
  w.show();
  w.focus();
  app.focus({ steal: true });
});

// The menu: Cmd+T and Cmd+W the platform's screen tabs' (keys.ts's appMenu) -- the page's, in a platform's window; in a
// window of a platform page a link opened (no preload, so no tabs of its own), Close Tab closes it, as a browser's last
// tab.
function menu(): void {
  Menu.setApplicationMenu(Menu.buildFromTemplate(appMenu(process.platform === "darwin", (key, w) => {
    const bw = w instanceof BrowserWindow ? w : BrowserWindow.getFocusedWindow();
    if (!bw || bw.isDestroyed()) return;
    const s = shownBy(bw.webContents);
    if (s) s.w.webContents.send("ag:key", key);
    else if (key === "closeTab") bw.close();
  })));
}

app.whenReady().then(() => {
  app.dock?.setIcon(ICON); // (Electron's own, unpackaged, else)
  menu();
  boot();
  watchCode(HERE, RUNNING, relaunch);
});
app.on("before-quit", () => (quitting = true)); // Cmd+Q: the window closes, its pages with it (the Browsers pause)
app.on("activate", () => {
  if (!win) boot();
  else putBack(win);
});
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
