// The native pages of the platform's apps that ask for them (the manifest's capability `native_view`;
// frontend/desktop/DESIGN.md, "The app link" and "A tab in its pane"). Each page an app opens is a WebContentsView in the
// app's window, kept over the panel that shows it and hidden otherwise. The app drives them with the Chrome DevTools
// Protocol, over one WebSocket this app opens to its platform (`Link`), each message tagged with the app it is of
// ("app"): this app plays the browser's part for each -- its targets that app's pages, each session a page's own in-app
// connection (webContents.debugger). Each app's pages are its own: in a profile of its own (`partitionOf`), seen and
// driven by it alone, and shown only over its own panels; a browser's own keys on them are that app's to do. No app is
// named here: any app asking `native_view` is served alike. This app opens no debugging port: Google refuses a sign-in
// in a browser that has one (frontend/desktop/DESIGN.md, "Rules the app keeps").
import { dialog, Menu, session, WebContentsView, type BaseWindow, type DownloadItem, type IpcMainEvent, type WebContents } from "electron";
import { editItems, spellingItems, tidy } from "./menu.ts";
import { browserKey, keepsKeys, zoomStep } from "./keys.ts";
import { randomBytes, randomUUID } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

/** The one profile native pages had before each app had its own: its logins kept by the first app that asks for native
 * pages on this machine (`partitionOf`), as `profiles` records it. */
export const SHARED_BEFORE = "persist:browsers";
/** An app's pages' profile, in this app's folder (logins last): one of its own, `persist:app-<name>` -- or, the first
 * app to ask on this machine, the profile from before (SHARED_BEFORE), whose logins were its pages' (`kept`: which app
 * that is, read and written by the caller: Places.profiles). */
export function partitionOf(app: string, kept: { owner?: string } = {}): string {
  const own = `persist:app-${app.replace(/[^a-z0-9_-]/g, "") || "x"}`;
  if (!kept.owner) kept.owner = app;
  return kept.owner === app ? SHARED_BEFORE : own;
}
const RECONNECT = [1000, 2000, 5000, 10_000]; // ms between tries to reach the platform again
const PICTURE_WAIT = 3000; // ms a hidden page has to give its still picture
// ms the platform has to draw a page's still picture before the page is hidden anyway (no frames: the window hidden)
const STILL_WAIT = 500;
// ms a page shown again keeps its still picture under it: the picture goes once the page is surely drawn over it
const STILL_KEPT = 150;
// ms between pictures of a covered page whose pane keeps changing size (a bar beside it dragged): each picture at the
// pane's size then, so the panel never shows a picture smaller than its pane with nothing past it
const RESTILL_WAIT = 100;
// ms after the window comes in front before a page that took the keys meanwhile is decided on (`keysHome`): the click
// that brought it, if on that page, told by then
const STRAY_WAIT = 50;
// ms between two words to the platform of how far a download has got (Electron says so many times a second)
const DOWNLOAD_SAID = 250;

export type Stage = { x: number; y: number; w: number; h: number; key?: string; target: string; covered?: boolean; app?: string };
export type Size = { width: number; height: number };
type Log = (...parts: unknown[]) => void;
/** What a window the pages are shown in tells them (`Pages.addWindow`): its platform page's zoom (its pixels to the
 * window's), a page's still picture handed to that page, and the user's press, or release, on a page in it -- which
 * that page never hears. */
export type Shows = {
  zoom: () => number;
  still: (target: string, url: string | null) => void;
  pressed: () => void;
  released: () => void;
};
/** A window the pages are shown in (step 29): the platform's own window, and each window of its own an item of that
 * platform's page is in -- what it tells (Shows), where its panes are (`stages`, its page's pixels), its platform page
 * (`page`: where the keys go back to from a page in it), and the shield over a held page in it. */
type Screen = Shows & { win: BaseWindow; page: WebContents | null; stages: Stage[]; shield: WebContentsView | null };
/** A page, and what ag said of it: its user's input `held` off it while the agent acts (App.hold); their Esc ag's
 * (`esc`, App.esc: to stop the agent, or end a Pick); a still picture shown in its place while something of the
 * platform's covers its pane (`still`), or none to be had (`bare`: the page shown as it is); the dialog it waits on
 * (`asking`: page-preload.cts). Its `size`: its pane's when last placed (or, before any was, the one ag asked for),
 * which it is always laid out at (`Pages.emulate`: `sizedAt` the size last sent, `sizing` while Chrome has yet to
 * answer it). `pressed`: when the user last pressed on it (ms since the epoch), for `tookKeys`. `stillAt`: the size its
 * still picture was taken at; `restill`, a picture at its size now on the way (`restill`). */
type Page = {
  view: WebContentsView;
  app: string; // the platform's app it is of
  in: Screen; // the window its view is in: the one whose panes last showed it, else the one it was made in
  opener?: string;
  pressed?: number;
  held?: boolean;
  esc?: boolean;
  still?: boolean;
  bare?: boolean;
  asking?: Asking;
  size: Size;
  sizedAt?: string;
  sizing?: boolean;
  stillAt?: string;
  restill?: boolean;
};
const sizeKey = (z: Size): string => `${z.width}x${z.height}`;
type Asking = { event: IpcMainEvent; type: string; given: string };
export type Dialog = { type: string; message: string; default: string };
/** Where the pages' files go: page-preload.cjs; an app's downloads (`downloads(app)`: in its data folder in the home, so
 * it may serve them); the user's answers to sites' permission asks, kept; which app kept the profile from before
 * (`profiles`: partitionOf). */
export type Places = { pagePreload: string; downloads: (app: string) => string; permissions: string; profiles: string };

/** The user's own computer, as a site's ask names it: "Mac" on a Mac, else "computer". */
const DEVICE = process.platform === "darwin" ? "Mac" : "computer";

// Sites' permission asks (Electron grants every one unless told): asked of the user, once per site, as Chrome does;
// those Chrome grants unasked, granted; the rest refused.
const ASKED: Record<string, string> = {
  media: "use your camera or microphone",
  geolocation: "know your location",
  notifications: "show notifications",
  "clipboard-read": "see text and images you copy",
  "display-capture": "share your screen",
  midiSysex: "control your MIDI devices",
  "idle-detection": "know when you're using this device",
  "window-management": "manage windows on your displays",
  "storage-access": "use cookies and site data from other sites",
  "top-level-storage-access": "use cookies and site data from other sites",
  "speaker-selection": "choose your speakers",
  openExternal: `open an app on your ${DEVICE}`,
  fileSystem: `edit files on your ${DEVICE}`,
};
const GRANTED = new Set(["clipboard-sanitized-write", "pointerLock", "background-sync"]);

/** A file name in `dir` not taken yet: "report (1).pdf" after "report.pdf", as Chrome names a second download. */
function freshPath(dir: string, name: string): string {
  const safe = path.basename(name) || "download";
  const ext = path.extname(safe), stem = safe.slice(0, safe.length - ext.length);
  for (let n = 0; ; n++) {
    const candidate = path.join(dir, n ? `${stem} (${n})${ext}` : safe);
    if (!existsSync(candidate)) return candidate;
  }
}

/** The id Chrome gives a page: ag compares a tab's main frame id with it, so it must be Chrome's own. The page's in-app
 * DevTools connection is left attached: ag's sessions share it, and the size the page is laid out at
 * (`Pages.emulate`) lasts only while it is. */
async function targetIdOf(wc: WebContents): Promise<string> {
  if (!wc.debugger.isAttached()) wc.debugger.attach("1.3");
  return ((await wc.debugger.sendCommand("Target.getTargetInfo")) as { targetInfo: { targetId: string } }).targetInfo
    .targetId;
}

function contextMenu(win: () => BaseWindow, wc: WebContents, find: () => void): void {
  wc.on("context-menu", (_e, p) => {
    const items = [...spellingItems(wc, p), ...editItems(p)];
    const nav = wc.navigationHistory;
    items.push(
      { type: "separator" },
      { label: "Back", enabled: nav.canGoBack(), click: () => nav.goBack() },
      { label: "Forward", enabled: nav.canGoForward(), click: () => nav.goForward() },
      { label: "Reload", click: () => wc.reload() },
      { type: "separator" },
      { label: "Find in Page…", click: find },
    );
    Menu.buildFromTemplate(tidy(items)).popup({ window: win() });
  });
}

/** The pages, in `win` -- and the windows added to it (`addWindow`: an item of the platform's page in a window of its own,
 * step 29) -- each over the pane that shows it, in that pane's window. */
export class Pages {
  private pages = new Map<string, Page>();
  /** the windows its pages are shown in: `win` first (`home`), then each added */
  private screens: Screen[] = [];
  /** The link's, while connected: what ag is told of a page made, changed, gone; the user's Esc on one, ag's. */
  hooks: {
    created?: (id: string, app: string) => void;
    changed?: (id: string, app: string) => void;
    destroyed?: (id: string, app: string) => void;
    escape?: (id: string, app: string) => void;
    key?: (id: string, app: string, key: string) => void;
    findBar?: (id: string, app: string) => void;
    dialog?: (id: string, d: Dialog) => void;
    download?: (app: string, begun: Record<string, string>) => void;
    downloaded?: (app: string, moved: Record<string, string | number | boolean>) => void;
  } = {};
  /** The user's press on a page (or on the shield over a held one), told to the platform: its page never hears it. */
  onPress: (() => void) | null = null;
  /** The mouse's button let go over a page (or the shield), told to the platform: its page never hears it, so a drag of
   * its own let go there (a bar between its panels) would never end (its core/page/press-drag.ts). */
  onRelease: (() => void) | null = null;
  private keys: WebContents | null = null; // where the user's keys are: a platform's page, or a page they pressed on
  private stray: WebContents | null = null; // a page that took the keys unasked while its window was not in front
  private lastSize: Size | null = null; // the last pane's a page was shown in: a new page's, if ag gives none
  /** The sites' permission asks open now, over any window (`ask`): no relaunch of the app while one waits on the user. */
  static prompting = 0;
  private static current: Pages | null = null; // the last made: the profiles' downloads and asks of a page of none
  private static all = new Set<Pages>(); // every window's (a window onto a server has its own: step 27.2)
  private static served = new Set<string>(); // the apps whose profile is set up (`serve`)
  private static downloading = new Map<string, { app: string; item: DownloadItem }>(); // under way, by guid (`cancelDownload`)
  private drawing = new Map<string, () => void>(); // a pane's still picture sent, until the platform has drawn it

  constructor(
    private win: BaseWindow,
    private log: Log,
    still: (target: string, url: string | null) => void, // a page's still picture to the platform, or none
    private places: Places,
    zoom: () => number = () => 1, // the platform page's zoom (⌘+ / ⌘−): its pixels to the window's
  ) {
    this.screens.push({
      win,
      page: null,
      stages: [],
      shield: null,
      zoom,
      still,
      pressed: () => this.onPress?.(),
      released: () => this.onRelease?.(),
    });
    Pages.current = this;
    Pages.all.add(this);
  }

  /** The pages page `wc` is one of -- each window's downloads and asks are its own -- else the last made. */
  private static owning(wc: WebContents | null): Pages | null {
    if (wc) for (const p of Pages.all) if (p.idOf(wc) !== undefined) return p;
    return Pages.current;
  }

  /** Its window gone: no longer one a page's downloads and asks go to. */
  forget(): void {
    Pages.all.delete(this);
    if (Pages.current === this) Pages.current = [...Pages.all].pop() ?? null;
  }

  /** An app's pages' profile's downloads, into the home's downloads folder, told to the app as Chrome tells them (so
   * the platform lists them, as for its own Chrome): begun, how far each has got (at most every DOWNLOAD_SAID ms), and
   * its end -- one cut off ("interrupted") told as canceled with `interrupted`, Chrome having no word for it; and sites'
   * permission asks, put to the user. Once per app. Each told to the window whose page it is. */
  private static serve(app: string): void {
    if (Pages.served.has(app)) return;
    Pages.served.add(app);
    const profile = session.fromPartition(Pages.current ? Pages.current.partition(app) : partitionOf(app));
    profile.on("will-download", (_event, item, wc) => {
      const pages = Pages.owning(wc);
      if (!pages) return item.cancel();
      const folder = pages.places.downloads(app);
      mkdirSync(folder, { recursive: true });
      const guid = randomUUID(), file = freshPath(folder, item.getFilename());
      item.setSavePath(file);
      Pages.downloading.set(guid, { app, item });
      pages.hooks.download?.(app, { guid, url: item.getURL(), suggestedFilename: path.basename(file), frameId: pages.idOf(wc) ?? "" });
      let said = 0;
      item.on("updated", (_e, state) => {
        const now = Date.now();
        if (state !== "progressing" || now - said < DOWNLOAD_SAID) return;
        said = now;
        pages.hooks.downloaded?.(app, { guid, state: "inProgress", receivedBytes: item.getReceivedBytes(), totalBytes: item.getTotalBytes() });
      });
      item.once("done", (_e, state) => {
        Pages.downloading.delete(guid);
        pages.hooks.downloaded?.(app, {
          guid, state: state === "completed" ? "completed" : "canceled", filePath: file, receivedBytes: item.getReceivedBytes(),
          totalBytes: item.getTotalBytes(), ...(state === "interrupted" ? { interrupted: true } : {}),
        });
      });
    });
    profile.setPermissionCheckHandler((wc, permission, origin) => GRANTED.has(permission) || Pages.owning(wc)?.kept(origin, permission) === true);
    profile.setPermissionRequestHandler((wc, permission, callback, details) => {
      const pages = Pages.owning(wc);
      if (!pages || GRANTED.has(permission)) return callback(!!pages);
      if (!ASKED[permission]) return callback(false);
      void pages.ask(wc, permission, details).then(callback);
    });
  }

  /** Download `guid` of `app`'s pages, under way, canceled (Chrome's Browser.cancelDownload): whether there was one. */
  static cancelDownload(app: string, guid: string): boolean {
    const d = Pages.downloading.get(guid);
    if (!d || d.app !== app) return false;
    d.item.cancel();
    return true;
  }

  private remembered(): Record<string, boolean> {
    try {
      return JSON.parse(readFileSync(this.places.permissions, "utf8")) as Record<string, boolean>;
    } catch {
      return {};
    }
  }

  private kept(origin: string, permission: string): boolean | undefined {
    return this.remembered()[`${origin} ${permission}`];
  }

  /** The user's answer to a site's ask, from the app's own dialog over the window -- kept for that site. */
  private async ask(wc: WebContents, permission: string, details: Electron.PermissionRequest): Promise<boolean> {
    let origin = "";
    try {
      origin = new URL(details.requestingUrl || wc.getURL()).origin;
    } catch {
      return false;
    }
    const kept = this.kept(origin, permission);
    if (kept !== undefined) return kept;
    const external = (details as { externalURL?: string }).externalURL;
    let what = ASKED[permission];
    if (permission === "openExternal" && external) {
      try {
        what = `open ${new URL(external).protocol.replace(/:$/, "")} links in an app on your ${DEVICE}`;
      } catch {
        // (as asked)
      }
    }
    Pages.prompting++;
    let response = 1;
    try {
      ({ response } = await dialog.showMessageBox(this.screenOf(wc).win, {
        type: "question", message: `${new URL(origin).host} wants to ${what}`, buttons: ["Allow", "Block"], defaultId: 1, cancelId: 1,
      }));
    } finally {
      Pages.prompting--;
    }
    const all = this.remembered();
    all[`${origin} ${permission}`] = response === 0;
    try {
      writeFileSync(this.places.permissions, JSON.stringify(all, null, 2));
    } catch {
      // not kept: asked again next time
    }
    return response === 0;
  }

  idOf(wc: WebContents): string | undefined {
    for (const [id, p] of this.pages) if (p.view.webContents === wc) return id;
    return undefined;
  }

  /** A page's alert, confirm or prompt (page-preload.cts): told to ag as Chrome's own dialog would be, the page waiting
   * until it is answered (`answer`) -- or, with no ag to tell, answered as a cancel at once. */
  dialog(event: IpcMainEvent, d: Dialog): void {
    const id = this.idOf(event.sender);
    const p = id ? this.pages.get(id) : undefined;
    if (!id || !p || p.asking || !this.hooks.dialog) {
      event.returnValue = d.type === "confirm" ? false : null;
      return;
    }
    p.asking = { event, type: d.type, given: d.default };
    this.hooks.dialog(id, d);
  }

  /** Whether the page waits on a dialog of this app's: it answers nothing else then (page-preload.cts holds it). */
  waiting(id: string): boolean {
    return !!this.pages.get(id)?.asking;
  }

  /** ag's answer (Page.handleJavaScriptDialog): false if the page waits on no dialog of this app's. */
  answer(id: string, accept: boolean, text?: string): boolean {
    const p = this.pages.get(id);
    const a = p?.asking;
    if (!p || !a) return false;
    p.asking = undefined;
    a.event.returnValue = a.type === "confirm" ? accept : a.type === "prompt" ? (accept ? (text ?? a.given) : null) : null;
    return true;
  }

  /** Chrome's own find in a page, as the Browser's find bar asks (the Browser app's lighthouse_browser/core.py's `find`):
   * the first match, else (`again`) the next or the one before (`back`): {count, index}. None asked: the finding ended. */
  find(id: string, q: string, back: boolean, again: boolean): Promise<{ count: number; index: number }> {
    const wc = this.contents(id);
    if (!wc || !q) {
      wc?.stopFindInPage("clearSelection");
      return Promise.resolve({ count: 0, index: -1 });
    }
    return new Promise((resolve) => {
      let asked = -1;
      const done = (r: { count: number; index: number }) => {
        clearTimeout(timer);
        wc.off("found-in-page", on);
        resolve(r);
      };
      const on = (_e: Electron.Event, r: Electron.Result) => {
        if (r.requestId === asked && r.finalUpdate) done({ count: r.matches, index: r.matches ? r.activeMatchOrdinal - 1 : -1 });
      };
      const timer = setTimeout(() => done({ count: 0, index: -1 }), 3000);
      wc.on("found-in-page", on);
      asked = wc.findInPage(q, { forward: !back, findNext: !again });
    });
  }

  /** The pages' ids: every page's, or `app`'s. */
  ids(app?: string): string[] {
    return [...this.pages].filter(([, p]) => app === undefined || p.app === app).map(([id]) => id);
  }

  /** The app page `id` is of (undefined: no such page). */
  appOf(id: string): string | undefined {
    return this.pages.get(id)?.app;
  }

  contents(id: string): WebContents | undefined {
    return this.pages.get(id)?.view.webContents;
  }

  /** The page as Chrome's Target domain describes one. */
  info(id: string): Record<string, unknown> {
    const p = this.pages.get(id)!;
    const wc = p.view.webContents;
    return {
      targetId: id,
      type: "page",
      title: wc.getTitle(),
      url: wc.getURL(),
      attached: wc.debugger.isAttached(),
      canAccessOpener: !!p.opener,
      ...(p.opener ? { openerId: p.opener } : {}),
      browserContextId: "app",
      // (beyond Chrome's: what a browser's tab strip shows of a page -- core.py's `_sounds`)
      audible: wc.isCurrentlyAudible(),
      muted: wc.isAudioMuted(),
      zoom: wc.getZoomFactor(),
    };
  }

  /** Page `id` zoomed a step (`zoomStep`): Chromium keeps a zoom per site, so every page of the site is told of it. */
  zoomBy(id: string, step: number): number {
    const p = this.pages.get(id);
    if (!p) throw new Error("No target with given id found");
    const wc = p.view.webContents;
    wc.setZoomFactor(zoomStep(wc.getZoomFactor(), step));
    for (const [other, q] of this.pages) if (q.app === p.app) this.hooks.changed?.(other, q.app);
    return wc.getZoomFactor();
  }

  mute(id: string, muted: boolean): boolean {
    const p = this.pages.get(id);
    if (!p) throw new Error("No target with given id found");
    p.view.webContents.setAudioMuted(muted);
    this.hooks.changed?.(id, p.app);
    return p.view.webContents.isAudioMuted();
  }

  /** A new page of `app`'s, at `url`, laid out at `size` (its panel's view's, as the app knows it) while no panel shows
   * it: its target id. */
  /** App `app`'s pages' profile (partitionOf), which app kept the one from before read from and kept in
   * Places.profiles. */
  partition(app: string): string {
    let kept: { owner?: string } = {};
    try {
      kept = JSON.parse(readFileSync(this.places.profiles, "utf8")) as { owner?: string };
    } catch {
      kept = {};
    }
    const had = kept.owner;
    const got = partitionOf(app, kept);
    if (kept.owner !== had) {
      try {
        writeFileSync(this.places.profiles, JSON.stringify(kept, null, 2));
      } catch (err) {
        this.log("which app kept the pages' profile from before, not written:", err);
      }
    }
    return got;
  }

  async make(url: string, size: Size | undefined, app: string): Promise<string> {
    Pages.serve(app);
    const view = new WebContentsView({
      webPreferences: { partition: this.partition(app), sandbox: true, contextIsolation: true, backgroundThrottling: false,
        preload: this.places.pagePreload },
    });
    const id = await this.setUp(view, undefined, size, app);
    view.webContents.loadURL(url || "about:blank").catch(() => {});
    return id;
  }

  /** A page in the window, ag told of it: one ag asked for, or a popup a page opened (`opener`: that page's id). A popup
   * opens as a real one -- its opener keeps its hold on it (window.opener), as a sign-in popup ("Continue with Google")
   * needs, to hand its result back -- and ag shows it as a tab of the Browser's. It outlives its opener, as a tab does
   * in Chrome: Electron's default closes it with its opener's page, so a doc Drive opened went with Drive's tab, closed
   * or only unloaded (the Browser's `_unload`). Hidden until a pane shows it, laid out at `size`, else its opener's,
   * else the last pane's, else the window's. */
  private async setUp(view: WebContentsView, opener?: string, size?: Size, app?: string): Promise<string> {
    const at: Size = size ?? (opener ? this.pages.get(opener)?.size : undefined) ?? this.lastSize ?? this.windowSize();
    const of = app ?? (opener ? this.pages.get(opener)?.app : undefined) ?? ""; // a popup: its opener's app's
    const into = (opener ? this.pages.get(opener)?.in : undefined) ?? this.home; // a popup: its opener's window
    view.setVisible(false);
    into.win.contentView.addChildView(view);
    const wc = view.webContents;
    let id = "";
    wc.setWindowOpenHandler(() => ({
      action: "allow",
      outlivesOpener: true,
      createWindow: (options) => {
        // (Electron hands the new window's WebContents in `options`, though its types don't say so)
        const opened = (options as { webContents?: WebContents }).webContents;
        const popup = new WebContentsView({ webContents: opened } as Electron.WebContentsViewConstructorOptions);
        this.setUp(popup, id).catch((err) => this.log("popup not set up:", err));
        return popup.webContents;
      },
    }));
    contextMenu(() => (this.pages.get(id)?.in ?? into).win, wc, () => this.hooks.findBar?.(id, of));
    // Leaving a page that asks to be stayed on ("Leave site?"): left -- the agent's navigations among them, which no
    // one would be there to answer. (Electron would stay, asking no one.)
    wc.on("will-prevent-unload", (event) => event.preventDefault());
    // The user's keys (ag's own, sent over the link, never come here): Esc to ag when it is ag's; none while held.
    // A browser's own keys (`browserKey`: Cmd+T, Cmd+W, Cmd+L, the zoom keys...) are the page's app's, as a browser's
    // are in Chrome, not the page's -- nor the app menu's, which would close or zoom the platform's window.
    wc.on("before-input-event", (event, input) => {
      const p = this.pages.get(id);
      if (!p) return;
      if (p.esc && input.type === "keyDown" && input.key === "Escape") {
        event.preventDefault();
        this.hooks.escape?.(id, of);
      } else if (p.held) event.preventDefault();
      else {
        const key = browserKey(input);
        if (!key) return;
        event.preventDefault();
        if (key.startsWith("zoom:")) this.zoomBy(id, Number(key.slice(5)));
        else this.hooks.key?.(id, of, key);
      }
    });
    // a press on it: the platform closes what floats over its page (a menu, Settings), as a press on the page would;
    // and the keys it takes now are the user's to give it (`tookKeys`). A release on it: told the platform, which may
    // have a drag of its own going on, pressed on its page and let go here.
    wc.on("before-mouse-event", (_e, mouse) => {
      const p = this.pages.get(id),
        at = p?.in ?? into;
      if (mouse.type === "mouseUp") at.released();
      if (mouse.type !== "mouseDown") return;
      if (p) p.pressed = Date.now();
      at.pressed();
    });
    wc.on("focus", () => this.tookKeys(id, wc));
    // Cmd+scroll or a pinch asking for zoom: Chrome's steps, as its keys
    wc.on("zoom-changed", (_e, direction) => this.zoomBy(id, direction === "in" ? 1 : -1));
    id = await targetIdOf(wc);
    const page: Page = { view, app: of, in: into, opener, size: at };
    this.pages.set(id, page);
    this.emulate(page);
    wc.on("destroyed", () => this.gone(id)); // closed by ag, or by its own page (a popup done: window.close)
    for (const ev of ["did-navigate", "did-navigate-in-page", "page-title-updated", "audio-state-changed"] as const)
      wc.on(ev as "did-navigate", () => this.hooks.changed?.(id, of));
    this.hooks.created?.(id, of);
    this.place();
    return id;
  }

  private gone(id: string): void {
    const p = this.pages.get(id);
    if (!p) return;
    this.pages.delete(id);
    try {
      p.in.win.contentView.removeChildView(p.view);
    } catch {
      // the window is gone
    }
    this.hooks.destroyed?.(id, p.app);
    this.place();
  }

  close(id: string): boolean {
    const p = this.pages.get(id);
    if (!p) return false;
    p.view.webContents.close(); // its "destroyed" takes it out
    return true;
  }

  /** Every page closed: the link is gone, so its Browsers are paused (ag opens them again when it is back). */
  closeAll(): void {
    for (const id of this.ids()) {
      this.answer(id, false); // (a page waiting on a dialog: let go first)
      this.close(id);
    }
  }

  /** Each pane's page over it, the others hidden -- or, while something of the platform's covers the pane, a still
   * picture of the page in its place (the page hidden once the picture is there). `stages`: where the panes of window
   * `win` (none: the platform's own, `home`) are now, in its platform page's pixels -- the window's are those times the
   * page's zoom, as it is when they are placed. A page a pane of another window shows than the one its view is in is
   * moved into that window (step 29: its panel taken into a window of its own, or back); a page no pane shows stays
   * where it is, hidden. */
  place(stages?: Stage[], win?: BaseWindow): void {
    if (stages) {
      const at = (win && this.screens.find((sc) => sc.win === win)) || this.home;
      at.stages = stages;
    }
    const shown = new Set<string>();
    for (const sc of this.screens) {
      const z = sc.zoom();
      const zoom = Number.isFinite(z) && z > 0 ? z : 1;
      let shielded: Electron.Rectangle | null = null;
      for (const s of sc.stages) {
        const p = this.pages.get(s.target);
        if (!p || shown.has(s.target) || (s.app !== undefined && s.app !== p.app)) continue; // (only an app's own panel)
        shown.add(s.target);
        if (p.in !== sc) this.moveTo(p, sc);
        const x = Math.round(s.x * zoom),
          y = Math.round(s.y * zoom); // (edges rounded, so a pane's are its page's)
        const bounds = {
          x,
          y,
          width: Math.max(1, Math.round((s.x + s.w) * zoom) - x),
          height: Math.max(1, Math.round((s.y + s.h) * zoom) - y),
        };
        p.size = this.lastSize = { width: bounds.width, height: bounds.height };
        p.view.setBounds(bounds);
        this.emulate(p); // (laid out at its pane's size: its picture too, if covered)
        if (s.covered && !p.bare) {
          if (p.still) {
            if (p.stillAt !== sizeKey(p.size)) this.restill(p, s.target); // (its pane resized since: pictured again)
          } else {
            p.still = true;
            p.stillAt = sizeKey(p.size);
            this.picture(p)
              .then((url) => {
                if (!p.still) return;
                if (!url) {
                  // no picture to be had: the page itself, over what covers its pane, rather than a blank
                  p.still = false;
                  p.bare = true;
                  this.place();
                  return;
                }
                // hidden only once its picture is drawn in its place: hidden before, the pane is blank meanwhile
                const target = s.target;
                return this.stillDrawn(target, url).then(() => {
                  if (p.still && this.pages.get(target) === p) this.hide(p);
                });
              })
              .catch(() => {});
          }
          continue;
        }
        if (!s.covered) p.bare = false;
        const pictured = p.still;
        p.still = false;
        p.view.setVisible(true);
        if (pictured) {
          // the page over its pane first, then its picture gone from under it (unless covered again meanwhile)
          this.drawing.get(s.target)?.();
          const target = s.target;
          setTimeout(() => {
            if (!p.still && this.pages.get(target) === p) p.in.still(target, null);
          }, STILL_KEPT);
        }
        if (p.held) shielded = bounds;
      }
      this.shieldIn(sc, shielded);
    }
    for (const [id, p] of this.pages)
      if (!shown.has(id)) {
        p.still = p.bare = false; // (its picture, if any, no more its pane's: taken again if it is shown covered)
        this.hide(p);
      }
  }

  /** Window `sc`'s shield over its held page's bounds (`at`), or put away (none held there). */
  private shieldIn(sc: Screen, at: Electron.Rectangle | null): void {
    if (!at) return void sc.shield?.setVisible(false);
    if (!sc.shield) {
      const shield = (sc.shield = new WebContentsView());
      shield.setBackgroundColor("#00000000");
      shield.webContents.on("before-mouse-event", (_e, mouse) => {
        if (mouse.type === "mouseDown") sc.pressed();
        else if (mouse.type === "mouseUp") sc.released();
      });
    }
    sc.win.contentView.addChildView(sc.shield); // (again: on top)
    sc.shield.setBounds(at);
    sc.shield.setVisible(true);
  }

  /** Page `p`'s view moved into window `to` (hidden till placed there): its still picture, if any, its old pane's. */
  private moveTo(p: Page, to: Screen): void {
    const from = p.in;
    p.view.setVisible(false);
    try {
      from.win.contentView.removeChildView(p.view);
    } catch {
      // that window is gone
    }
    try {
      to.win.contentView.addChildView(p.view);
    } catch {
      // that window is gone too (the app quitting): the page goes with its webContents' own end
    }
    p.in = to;
    if (p.still) from.still(this.idOfView(p) ?? "", null); // (its old pane's picture taken away)
    p.still = p.bare = false;
  }
  private idOfView(p: Page): string | undefined {
    for (const [id, q] of this.pages) if (q === p) return id;
    return undefined;
  }

  /** The platform's own window, the one the pages were made for: a new page's, and where a window's pages go as it goes. */
  private get home(): Screen {
    return this.screens[0];
  }
  /** The window page `wc`'s view is in -- or, a platform's page, the window it is the page of -- else the home one. */
  private screenOf(wc: WebContents | null): Screen {
    if (wc) {
      const id = this.idOf(wc);
      const p = id ? this.pages.get(id) : undefined;
      if (p) return p.in;
      const own = this.screens.find((sc) => sc.page === wc);
      if (own) return own;
    }
    return this.home;
  }

  /** Window `win` added (step 29: an item of this platform's page in a window of its own, `page` its platform page):
   * the pages its panes show placed in it from now on, as their panes say (`place` with it), its keys followed as the
   * home window's are (`keysHome`). */
  addWindow(win: BaseWindow, page: WebContents, shows: Shows): void {
    if (this.screens.some((sc) => sc.win === win)) return;
    const sc: Screen = { ...shows, win, page: null, stages: [], shield: null };
    this.screens.push(sc);
    this.followKeys(sc, page);
  }
  /** Window `win` going (an item's own window closed): its pages back into the home window, hidden -- the app's pages,
   * and its agent's, kept open as they were -- and placed again as the panes say. Called as it closes, while its
   * views can still be taken out of it. */
  dropWindow(win: BaseWindow): void {
    const sc = this.screens.find((x) => x.win === win);
    if (!sc || sc === this.home) return;
    this.screens.splice(this.screens.indexOf(sc), 1);
    for (const p of this.pages.values()) if (p.in === sc) this.moveTo(p, this.home);
    if (sc.shield) {
      try {
        sc.win.contentView.removeChildView(sc.shield);
      } catch {
        // gone with it
      }
      sc.shield.webContents.close();
    }
    if (this.keys && sc.page === this.keys) this.keys = this.home.page;
    this.place();
  }

  /** Covered page `p` pictured again at its pane's size now, after RESTILL_WAIT (one picture on the way at a time; one
   * more after it while the size moves on): a bar beside its pane dragged makes the pane larger than the picture taken
   * as the drag began, and the panel would show nothing past it (its own background, black in a dark theme). The page
   * is out of sight by then, laid out at its pane's size (`emulate`): its picture is Chrome's own, drawn for it. */
  private restill(p: Page, target: string): void {
    if (p.restill) return;
    p.restill = true;
    setTimeout(() => {
      const at = sizeKey(p.size);
      const again = () => {
        p.restill = false;
        if (p.still && this.pages.get(target) === p && p.stillAt !== sizeKey(p.size)) this.restill(p, target);
      };
      if (!p.still || this.pages.get(target) !== p) return void (p.restill = false);
      p.stillAt = at; // (tried at this size: none to be had, not tried again till it changes)
      this.picture(p)
        .then((url) => {
          if (url && p.still && this.pages.get(target) === p) p.in.still(target, url);
        })
        .catch(() => {})
        .finally(again);
    }, RESTILL_WAIT);
  }

  /** The platform told to draw `target`'s still picture: done once it says it is drawn (ag:still-drawn, drawn), or
   * after STILL_WAIT, or a newer one sent, or the page shown again. */
  private stillDrawn(target: string, url: string): Promise<void> {
    this.drawing.get(target)?.();
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        if (this.drawing.get(target) === done) this.drawing.delete(target);
        resolve();
      };
      const timer = setTimeout(done, STILL_WAIT);
      this.drawing.set(target, done);
      (this.pages.get(target)?.in ?? this.home).still(target, url);
    });
  }

  /** The platform's word that `target`'s still picture is drawn in its pane. */
  drawn(target: string): void {
    this.drawing.get(target)?.();
  }

  /** `p` out of sight, laid out at its size still (`emulate`). */
  private hide(p: Page): void {
    p.view.setVisible(false);
    this.emulate(p);
  }

  /** `p` laid out at its pane's size (`size`), shown or hidden, by the DevTools emulation -- never left to Chrome:
   * - a page hidden in the window has no size of its own: a tab the agent opened while its pane showed something else
   *   would be laid out at 0 x 0, its tools working on a page the user never sees, and Chrome would leave a
   *   screenshot's scale on it (ag's are at 1/dpr), drawing it at half size once shown;
   * - a page shown again after its pane changed size while it was hidden (the chat minimized or shown, another task's
   *   layout, the window resized) can be left at its size from before -- drawn short of its pane, or past it -- and
   *   Electron has no call that sends a page its view's size again; nor would clearing an emulation once shown.
   * One size at a time, each sent once Chrome has answered the last (answers can come out of order, an older size
   * then winning), the latest sent after if the pane has moved on meanwhile. */
  private emulate(p: Page): void {
    const at = `${p.size.width}x${p.size.height}`;
    const wc = p.view.webContents;
    if (p.sizing || p.sizedAt === at || wc.isDestroyed() || !wc.debugger.isAttached()) return;
    p.sizedAt = at;
    p.sizing = true;
    wc.debugger
      .sendCommand("Emulation.setDeviceMetricsOverride", { ...p.size, deviceScaleFactor: 0, mobile: false })
      .then(
        () => {
          p.sizing = false;
          this.emulate(p); // (the pane's size now, if not the one just sent)
        },
        () => {
          p.sizing = false;
          p.sizedAt = undefined; // (sent again when it is next placed)
        },
      );
  }

  /** The pages shown in window `win` within `rect` (its content's points), each pictured where it is: a panel's
   * snapshot as it is dragged out of the window (step 29.2: drag-out.ts). */
  async picturesIn(win: BaseWindow, rect: Electron.Rectangle): Promise<(Electron.Rectangle & { url: string })[]> {
    const out: (Electron.Rectangle & { url: string })[] = [];
    for (const p of this.pages.values()) {
      if (p.in.win !== win || !p.view.getVisible()) continue;
      const b = p.view.getBounds();
      if (b.x >= rect.x + rect.width || b.x + b.width <= rect.x || b.y >= rect.y + rect.height || b.y + b.height <= rect.y) continue;
      const img = await p.view.webContents.capturePage().catch(() => null);
      if (img && !img.isEmpty()) out.push({ ...b, url: `data:image/jpeg;base64,${img.toJPEG(88).toString("base64")}` });
    }
    return out;
  }

  /** Page `id`'s size sent again, after a screenshot of it (Page.captureScreenshot): the app's picture of a hidden
   * page, or the agent's. Chrome puts back the emulation a page had when its screenshot began once the screenshot is
   * made -- and a hidden page's is made only once it is shown, perhaps at another size by then: put back, it would
   * hold the page at its old size. */
  reemulate(id: string): void {
    const p = this.pages.get(id);
    if (!p) return;
    p.sizedAt = undefined;
    this.emulate(p);
  }

  /** A still picture of `p` as it is now, as a data URL, or null if none could be had: a page shown, what the window
   * draws of it; a hidden one, drawn for the picture by Chrome (what the window last drew of it may be old, or nothing:
   * a tab opened out of sight). A page held still by its dialog may never answer: PICTURE_WAIT. */
  private async picture(p: Page): Promise<string | null> {
    const wc = p.view.webContents;
    if (p.view.getVisible()) {
      const img = await wc.capturePage();
      if (!img.isEmpty()) return img.toDataURL();
    }
    if (wc.isDestroyed() || !wc.debugger.isAttached()) return null;
    const shot = wc.debugger.sendCommand("Page.captureScreenshot", { format: "png" });
    const id = this.idOf(wc);
    if (id) shot.then(() => this.reemulate(id), () => {}); // (whenever it is made: after PICTURE_WAIT too)
    const got = (await Promise.race([
      shot,
      new Promise((resolve) => setTimeout(() => resolve({}), PICTURE_WAIT)),
    ])) as { data?: string };
    return got.data ? `data:image/png;base64,${got.data}` : null;
  }

  private windowSize(): Size {
    const b = this.win.getContentBounds();
    return { width: b.width, height: b.height };
  }

  /** ag's word on a page (App.hold, App.esc). */
  mark(id: string, what: "held" | "esc", on: boolean): void {
    const p = this.pages.get(id);
    if (!p) return;
    p[what] = on;
    if (what === "held") this.place();
  }

  /** The platform's page (main.ts): where the keys are given back to from a page that took them unasked, unless the
   * user had them in a page of their own. A page that took them while the window was not in front (`stray`), decided on
   * once it is, after the event that brought it (which may be the user's press on that very page): still holding them,
   * as a page shown does; or, a page out of sight -- which the Mac lets hold no keys once the window is in front -- none
   * holding them, the window's keys going nowhere. */
  keysHome(wc: WebContents): void {
    this.keys = wc;
    this.followKeys(this.home, wc);
  }
  /** Window `sc`'s platform page `wc`: where the keys go back to from a page of that window (`giveBack`), and a page
   * that took them while that window was not in front decided on once it is (`keysHome`). */
  private followKeys(sc: Screen, wc: WebContents): void {
    sc.page = wc;
    wc.on("focus", () => (this.keys = wc));
    sc.win.on("focus", () => {
      const s = this.stray;
      if (!s || (!s.isDestroyed() && this.screenOf(s) !== sc)) return; // (another window's: decided as that one comes)
      this.stray = null;
      setTimeout(() => {
        if (s.isDestroyed() || !sc.win.isFocused()) return;
        if (s.isFocused()) this.decideKeys(this.idOf(s) ?? "", s);
        else if (!sc.page?.isFocused() && ![...this.pages.values()].some((p) => p.view.webContents.isFocused()))
          this.giveBack(s);
      }, STRAY_WAIT);
    });
  }

  /** A page took the keys: kept if they were already the user's there (a navigation in the page they type in, as in
   * Chrome) or the user gave them (keys.ts's `keepsKeys`, a press on it); else handed straight back to where they were
   * (`decideKeys`). A page out of sight, or held, at once: nothing could have pressed on it (a held page's presses go
   * to the shield); a page shown, once the event under way is done, as it may be the very press that gives them (a
   * Mac's click focuses the page before it hands it the press). */
  private tookKeys(id: string, wc: WebContents): void {
    const p = this.pages.get(id);
    if (p && p.view.getVisible() && !p.held) setTimeout(() => this.decideKeys(id, wc), 0);
    else this.decideKeys(id, wc);
  }

  /** `wc` (page `id`) keeps the keys it took, or they go back (`giveBack`). Not while the window is not in front --
   * Electron brings a window in front to focus a page of it, over the app the user is in -- but once it is
   * (`keysHome`). */
  private decideKeys(id: string, wc: WebContents): void {
    if (this.keys === wc || wc.isDestroyed()) return;
    const p = this.pages.get(id);
    const pressedAgo = p?.pressed ? Date.now() - p.pressed : null;
    if (p && keepsKeys({ shown: p.view.getVisible(), held: !!p.held, pressedAgo })) {
      this.keys = wc;
      return;
    }
    if (!this.screenOf(wc).win.isFocused()) {
      this.stray = wc;
      return;
    }
    this.giveBack(wc);
  }

  /** The keys back from `from` to where the user had them: a page they pressed on, still shown, or a platform's page --
   * else the platform page of `from`'s window. */
  private giveBack(from: WebContents): void {
    const there = this.keys;
    const theirs =
      there &&
      there !== from &&
      !there.isDestroyed() &&
      (this.screens.some((sc) => sc.page === there) || !!this.pages.get(this.idOf(there) ?? "")?.view.getVisible());
    const to = theirs ? there : this.screenOf(from).page;
    if (to && !to.isDestroyed()) to.focus();
  }
}

/** The home's token for the app's link (application_layer/server/desktop.py's `app_token`, in Lighthouse's home): read, or
 * made if neither side has yet. */
export function appToken(home: string): string {
  const file = path.join(home, "run", "desktop-token");
  try {
    const token = readFileSync(file, "utf8").trim();
    if (token) return token;
  } catch {
    // not made yet
  }
  mkdirSync(path.dirname(file), { recursive: true });
  try {
    writeFileSync(file, randomBytes(32).toString("base64url"), { flag: "wx", mode: 0o600 });
  } catch {
    // the platform made it meanwhile
  }
  return readFileSync(file, "utf8").trim();
}

type Message = { id?: number; method?: string; params?: Record<string, unknown>; sessionId?: string; app?: string };

/** This app's link to its platform (application_layer/server/api/apps.py's /api/desktop): the token first, then the protocol both
 * ways, each message an app's (its "app"). While it is down the pages are closed (their apps paused) and it tries
 * again, as the platform may be restarting. */
export class Link {
  private ws: WebSocket | null = null;
  private tries = 0;
  private stopped = false;

  constructor(
    private pages: Pages,
    private url: string,
    private token: () => string,
    private log: Log,
  ) {}

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    this.ws?.close();
  }

  private connect(): void {
    if (this.stopped) return;
    const ws = (this.ws = new WebSocket(this.url));
    let open = false;
    // session id -> the page it is of, and the app it is the session of
    const sessions = new Map<string, { wc: WebContents; app: string }>();
    const wired = new WeakSet<WebContents>();
    // A page's frames of other sites -- Chrome's child sessions of its debugger, attached as the Browser asks
    // (Target.setAutoAttach) -- by their session ids; and the pages whose frames' sessions are passed through as
    // sessions of their own, both ways (`App.frames`: the Browser's design mode, which works inside them). Any other
    // page's frames' messages go to the app as its page's, as before.
    const children = new Map<string, WebContents>();
    const framesOpen = new WeakSet<WebContents>();
    // the apps told of their pages as they come and go, as Chrome does once asked (the Browser asks only some Chromes)
    const quiet = new Set<string>();
    const discover = (app: string) => !quiet.has(app);
    // a message to `app` (its name on it: the platform hands it to that app)
    const send = (m: object, app: string) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify({ ...m, app }));

    ws.addEventListener("open", () => {
      open = true;
      this.tries = 0;
      ws.send(this.token());
      this.pages.hooks = {
        created: (id, app) => discover(app) && send({ method: "Target.targetCreated", params: { targetInfo: this.pages.info(id) } }, app),
        changed: (id, app) => discover(app) && send({ method: "Target.targetInfoChanged", params: { targetInfo: this.pages.info(id) } }, app),
        destroyed: (id, app) => discover(app) && send({ method: "Target.targetDestroyed", params: { targetId: id } }, app),
        escape: (id, app) => send({ method: "App.escape", params: { targetId: id } }, app),
        key: (id, app, key) => send({ method: "App.key", params: { targetId: id, key } }, app),
        findBar: (id, app) => send({ method: "App.findBar", params: { targetId: id } }, app),
        // a page's dialog, to each session of its as Chrome's own would be told; downloads, as Chrome tells them
        dialog: (id, d) => {
          const wc = this.pages.contents(id);
          for (const [sid, x] of sessions)
            if (x.wc === wc)
              send({ method: "Page.javascriptDialogOpening", sessionId: sid,
                params: { url: wc?.getURL() ?? "", message: d.message, type: d.type, hasBrowserHandler: true, defaultPrompt: d.default } }, x.app);
        },
        download: (app, begun) => send({ method: "Browser.downloadWillBegin", params: begun }, app),
        downloaded: (app, done) => send({ method: "Browser.downloadProgress", params: done }, app),
      };
      this.log("linked to the platform");
    });

    const wire = (wc: WebContents) => {
      if (wired.has(wc)) return;
      wired.add(wc);
      wc.debugger.on("message", (_e, method, params, child?: string) => {
        const frame = params && typeof params.sessionId === "string" ? params.sessionId : "";
        if (method === "Target.attachedToTarget" && frame) children.set(frame, wc);
        if (method === "Target.detachedFromTarget" && frame) children.delete(frame);
        const own = !!child && framesOpen.has(wc) && children.get(child) === wc; // a frame's, as its own session
        for (const [sid, x] of sessions) if (x.wc === wc) send({ method, params, sessionId: own ? child : sid }, x.app);
      });
      wc.debugger.on("detach", () => {
        for (const [sid, x] of sessions) if (x.wc === wc) sessions.delete(sid);
        for (const [sid, w] of children) if (w === wc) children.delete(sid);
      });
    };

    ws.addEventListener("message", async (ev) => {
      const m = JSON.parse(String(ev.data)) as Message;
      const p = m.params || {};
      if (typeof m.app !== "string" || !m.app) return this.log("a message naming no app, dropped:", m.method ?? m.id);
      const app = m.app; // the app it is from
      const mine = (id: string) => this.pages.appOf(id) === app; // a page of that app's: the only ones it may touch
      if (m.id === undefined) {
        // the app's own word, not the protocol's (the Browser's AppCdp.notify)
        if ((m.method === "App.hold" || m.method === "App.esc") && mine(String(p.targetId)))
          this.pages.mark(String(p.targetId), m.method === "App.hold" ? "held" : "esc", !!p.on);
        if (m.method === "App.frames" && mine(String(p.targetId))) {
          const wc = this.pages.contents(String(p.targetId));
          if (wc) (p.on ? framesOpen.add(wc) : framesOpen.delete(wc));
        }
        return;
      }
      const answer = (r: object) => send({ id: m.id, ...(m.sessionId ? { sessionId: m.sessionId } : {}), ...r }, app);
      const fail = (e: unknown) => answer({ error: { code: -32000, message: e instanceof Error ? e.message : String(e) } });
      try {
        if (m.sessionId) {
          // a page's own session, or one of its frames' of other sites once the page's are passed through (`children`)
          const framed = children.get(m.sessionId);
          const child = !sessions.has(m.sessionId) && framed && framesOpen.has(framed) ? m.sessionId : undefined;
          const x = child ? [...sessions.values()].find((s) => s.wc === framed && s.app === app) : sessions.get(m.sessionId);
          const wc = x && x.app === app ? x.wc : undefined;
          if (!wc || wc.isDestroyed()) return fail("No session with given id");
          if (child) return answer({ result: await wc.debugger.sendCommand(m.method || "", p, child) });
          const id = this.pages.idOf(wc);
          // A page waiting on its dialog is held still by it, its own scripts and Chrome's look into it alike (a
          // browser's own dialog would let the look in): anything but the answer refused at once, not left waiting.
          if (id && this.pages.waiting(id) && m.method !== "Page.handleJavaScriptDialog")
            return fail("the page waits on its dialog: answer it first");
          if (m.method === "Page.handleJavaScriptDialog" && id && this.pages.answer(id, !!p.accept, p.promptText as string | undefined)) {
            answer({ result: {} });
            for (const [sid, x] of sessions)
              if (x.wc === wc) send({ method: "Page.javascriptDialogClosed", sessionId: sid, params: { result: !!p.accept, userInput: String(p.promptText ?? "") } }, x.app);
            return;
          }
          const result = await wc.debugger.sendCommand(m.method || "", p);
          if (id && m.method === "Page.captureScreenshot") this.pages.reemulate(id); // (its emulation as the app has it)
          return answer({ result });
        }
        switch (m.method) {
          case "Target.setDiscoverTargets":
            if (p.discover) quiet.delete(app);
            else quiet.add(app);
            answer({ result: {} });
            if (p.discover) for (const id of this.pages.ids(app)) this.pages.hooks.created?.(id, app);
            return;
          case "Target.createTarget": {
            // laid out at the size ag gives (its Browser's view's: Chrome's own width/height, for a new window)
            const w = Number(p.width), h = Number(p.height);
            const size = w > 0 && h > 0 ? { width: Math.round(w), height: Math.round(h) } : undefined;
            return answer({ result: { targetId: await this.pages.make(String(p.url || "about:blank"), size, app) } });
          }
          case "Target.attachToTarget": {
            const wc = mine(String(p.targetId)) ? this.pages.contents(String(p.targetId)) : undefined;
            if (!wc) return fail("No target with given id found");
            if (!wc.debugger.isAttached()) wc.debugger.attach("1.3");
            wire(wc);
            const sid = randomUUID().replace(/-/g, "").toUpperCase();
            sessions.set(sid, { wc, app });
            return answer({ result: { sessionId: sid } });
          }
          case "Target.detachFromTarget":
            if (sessions.get(String(p.sessionId))?.app === app) sessions.delete(String(p.sessionId));
            return answer({ result: {} });
          case "Target.closeTarget":
            return answer({ result: { success: mine(String(p.targetId)) && this.pages.close(String(p.targetId)) } });
          case "Target.getTargetInfo":
            return mine(String(p.targetId))
              ? answer({ result: { targetInfo: this.pages.info(String(p.targetId)) } })
              : fail("No target with given id found");
          case "Target.getTargets":
            return answer({ result: { targetInfos: this.pages.ids(app).map((id) => this.pages.info(id)) } });
          case "App.zoom":
            if (!mine(String(p.targetId))) return fail("No target with given id found");
            return answer({ result: { zoom: this.pages.zoomBy(String(p.targetId), Math.sign(Number(p.step) || 0)) } });
          case "App.mute":
            if (!mine(String(p.targetId))) return fail("No target with given id found");
            return answer({ result: { muted: this.pages.mute(String(p.targetId), !!p.muted) } });
          case "App.find":
            if (!mine(String(p.targetId))) return fail("No target with given id found");
            return answer({ result: await this.pages.find(String(p.targetId), String(p.q || ""), !!p.back, !!p.again) });
          case "Browser.cancelDownload":
            return Pages.cancelDownload(app, String(p.guid ?? "")) ? answer({ result: {} }) : fail("No download with given guid");
          case "Browser.getVersion":
            return answer({
              result: { protocolVersion: "1.3", product: `Chrome/${process.versions.chrome}`, revision: "", userAgent: "", jsVersion: process.versions.v8 },
            });
          default:
            if (m.method?.startsWith("Target.") || m.method?.startsWith("Browser.")) return answer({ result: {} });
            return fail(`'${m.method}' wasn't found`);
        }
      } catch (e) {
        fail(e);
      }
    });

    ws.addEventListener("close", () => {
      if (this.ws === ws) this.ws = null;
      this.pages.hooks = {};
      for (const wc of new Set([...sessions.values()].map((x) => x.wc))) {
        try {
          wc.debugger.detach();
        } catch {
          // closed already
        }
      }
      sessions.clear();
      this.pages.closeAll(); // paused: ag opens them again once the link is back
      if (open) this.log("link to the platform closed");
      if (this.stopped) return;
      const wait = RECONNECT[Math.min(this.tries++, RECONNECT.length - 1)];
      setTimeout(() => this.connect(), wait);
    });
    ws.addEventListener("error", () => {
      // (a close follows)
    });
  }
}
