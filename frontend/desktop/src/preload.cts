// In the app's platform page (frontend/desktop/DESIGN.md, "A tab in its pane"): tells the page it is in the app, and takes from
// the page where each native page goes -- the page works it out from what its apps' panels report (the panel
// kit's ui.nativePlace: frontend/compositor/src/features/apps/native.ts), each frame: where the panel's element is in the window, the page it
// asks shown there, whether something covers it, and whose it is (its app) -- so the app keeps that page over it, or,
// while something is over it (a native page would hide it), a still picture of the page in its place ("ag:still"),
// handed back to the page for the panel to draw. The panel says once it is drawn ("ag:still-drawn"), so the page is
// hidden only with its picture in its place.
//
// It also lets the page ask the spellchecker of the user's system (the one drawing the red underline under a word in a
// text box) about a word: whether it is misspelled, and its fixes (the panel kit's ui.spellingCheck, for apps' panels: a word
// clicked in a Notes line), and add one to the user's dictionary.
//
// It opens something of the page -- an actor's pane, an app's panel, a screen tab (29.2) -- in a window of the app's own
// (step 29: main.ts's openWindow; the page's features/layout/windows.ts says what, and where it goes), a whole Lighthouse
// since 29.3, and closes the window it is in once its last tab is closed there; while one is dragged, has a snapshot of
// it follow the pointer out of the window (29.2: drag-out.ts). And (29.3) it tells what the page holds and hears what the
// app's other windows of its platform hold, sends a click on one of theirs there and hears theirs sent here, hears which
// window is in front, and hands a tab dragged in from another window over to it.
//
// It hands the page the web pages it is asked to open away from it (29.6: onOpenUrl), for its own Browser, never the
// system's browser -- those the page can't open sent back to go there.
//
// And it hands the page the app menu's tab keys (New Tab, Close Tab: keys.ts's appMenu), for its screen tabs; the
// user's presses on a native page, for it to close what floats over it (a menu, Settings), as a press on it would; and
// the releases of the mouse's button over one, for a drag of the page's own let go there to end.
import { contextBridge, ipcRenderer, webFrame } from "electron";

type Stage = { x: number; y: number; w: number; h: number; target: string; covered: boolean; app?: string; key?: string };
type Still = { target: string; url: string | null };

const stills = new Set<(still: Still) => void>();
ipcRenderer.on("ag:still", (_event, still: Still) => {
  for (const cb of stills) {
    try {
      cb(still);
    } catch {
      // (the page's own trouble)
    }
  }
});

// The app menu's tab keys (main.ts: New Tab, Close Tab), for the page to do on its screen tabs (07-new-tab.js's tabKey)
const tabKeys = new Set<(key: string) => void>();
ipcRenderer.on("ag:key", (_event, key: unknown) => {
  for (const cb of tabKeys) {
    try {
      cb(String(key));
    } catch {
      // (the page's own trouble)
    }
  }
});

// The user's press on a native page (browsers.ts's onPress), which the page never hears: for it to close what floats
// over it (07-panes.js's pressedAway)
const presses = new Set<() => void>();
ipcRenderer.on("ag:pressed", () => {
  for (const cb of presses) {
    try {
      cb();
    } catch {
      // (the page's own trouble)
    }
  }
});

// The mouse's button let go over a native page (browsers.ts's onRelease), which the page never hears: a drag of its
// own pressed on it and let go there ends (core/page/press-drag.ts)
const releases = new Set<() => void>();
ipcRenderer.on("ag:released", () => {
  for (const cb of releases) {
    try {
      cb();
    } catch {
      // (the page's own trouble)
    }
  }
});

// (29.3) What the app's windows say to the page: one callback list each, by the channel it comes on. What the state
// channels say (which window is in front, what the others hold) is kept as it comes -- from the page's load on, before
// the page has asked for it -- and said again to a callback added later.
const told = new Map<string, Set<(v: unknown) => void>>();
const STATES = ["ag:front", "ag:elsewhere"];
const last = new Map<string, unknown>();
function heard(channel: string): Set<(v: unknown) => void> {
  let set = told.get(channel);
  if (set) return set;
  const fresh = new Set<(v: unknown) => void>();
  told.set(channel, (set = fresh));
  ipcRenderer.on(channel, (_event, v: unknown) => {
    if (STATES.includes(channel)) last.set(channel, v);
    for (const f of fresh) {
      try {
        f(v);
      } catch {
        // (the page's own trouble)
      }
    }
  });
  return set;
}
for (const channel of STATES) heard(channel);
function hear(channel: string, cb: unknown): void {
  if (typeof cb !== "function") return;
  heard(channel).add(cb as (v: unknown) => void);
  if (last.has(channel)) {
    try {
      (cb as (v: unknown) => void)(last.get(channel));
    } catch {
      // (the page's own trouble)
    }
  }
}
const str = (v: unknown) => (typeof v === "string" ? v : "");

// (29.6) A web page the app was asked to open away from the page -- a popup or a navigation (main.ts's `away`: a live
// HTML block's link, an app panel's link to a tab of its own, a middle click) -- handed to the page, which opens it in
// an app of its own (onOpenUrl); one it can't, sent back for the system's browser ("ag:outside").
let openUrl: ((url: string) => boolean) | null = null;
ipcRenderer.on("ag:open-url", (_event, url: unknown) => {
  const u = str(url);
  let taken = false;
  try {
    taken = !!openUrl && openUrl(u) === true;
  } catch {
    // (the page's own trouble: the system's browser, as before)
  }
  if (!taken) ipcRenderer.send("ag:outside", u);
});

const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const WORD_MAX = 100; // characters: longer is no word
const FIXES = 8; // the spellchecker's guesses given, at most
const aWord = (v: unknown) => (typeof v === "string" ? v.trim() : "");

contextBridge.exposeInMainWorld("agApp", {
  native: true,
  focusPlatform: () => ipcRenderer.send("ag:focus"), // the keys back to the platform from a native page
  raise: () => ipcRenderer.send("ag:raise"), // the window brought to the front (a notification of the page's clicked)
  place: (stages: unknown) => {
    const list: Stage[] = (Array.isArray(stages) ? stages : []).filter((s) => s && typeof s === "object").map((s) => ({
      x: num(s.x), y: num(s.y), w: num(s.w), h: num(s.h), target: String(s.target || ""), covered: !!s.covered,
      ...(typeof s.app === "string" ? { app: s.app } : {}), ...(typeof s.key === "string" ? { key: s.key } : {}),
    }));
    ipcRenderer.send("ag:stages", list);
  },
  onStill: (cb: (still: Still) => void) => {
    if (typeof cb === "function") stills.add(cb);
  },
  stillDrawn: (target: unknown) => ipcRenderer.send("ag:still-drawn", String(target || "")),
  spelling: (word: unknown) => {
    const w = aWord(word);
    if (!w || w.length > WORD_MAX || /\s/.test(w)) return null;
    const misspelled = webFrame.isWordMisspelled(w);
    return { misspelled, suggestions: misspelled ? webFrame.getWordSuggestions(w).slice(0, FIXES) : [] };
  },
  learn: (word: unknown) => ipcRenderer.send("ag:learn", aWord(word)),
  // (step 29) an item in a window of its own -> whether one shows it now; this window closed (an item's own)
  openWindow: (spec: unknown, at: unknown): Promise<boolean> => {
    // Match the visible Lighthouse page even when its theme differs from the system's.
    const background = getComputedStyle(document.documentElement).getPropertyValue("--page").trim();
    return ipcRenderer.invoke("ag:open-window", { spec, at, background }).then((ok) => ok === true, () => false);
  },
  closeWindow: () => ipcRenderer.send("ag:close-window"),
  // (29.5) the page drawn: what it starts with laid out, its panels in sight drawn (a window made out of sight shown now)
  windowDrawn: () => ipcRenderer.send("ag:window-drawn"),
  // (step 34) a Lighthouse page this machine serves -- the one folder `folder` serves (servers.ts's lighthouseAt): nothing
  // else -- opened in a window of the app's own ("desktop") or in the user's browser ("browser") -> {opened, why?}
  openLighthouse: (folder: unknown, where: unknown): Promise<{ opened: boolean; why?: string }> =>
    ipcRenderer.invoke("ag:open-lighthouse", { folder: String(folder ?? ""), where: String(where ?? "") }).then(
      (got) => (got && typeof got === "object" ? (got as { opened: boolean; why?: string }) : { opened: false }),
      () => ({ opened: false, why: "the desktop app could not open it" }),
    ),
  // (29.2) something dragged that may end in a window of its own: its snapshot under the pointer out of the window, the
  // window loaded meanwhile (drag-out.ts) -> whether it is followed; and its drag over, after any window it opened
  dragOut: (spec: unknown, shot: unknown, hold: unknown, size: unknown, around: unknown): Promise<boolean> =>
    ipcRenderer.invoke("ag:drag-out", { spec, shot, hold, size, around }).then((ok) => ok === true, () => false),
  dragOutEnd: () => ipcRenderer.send("ag:drag-out-end"),
  // (29.3) its windows together: what the page holds, what the others hold, a click on another's, which is in front, a
  // tab dragged in from another
  tellHolds: (holds: unknown) => ipcRenderer.send("ag:holds", holds),
  onElsewhere: (cb: unknown) => hear("ag:elsewhere", cb),
  // (29.4: `hand`, what the panel there is handed: a link, as JSON)
  goTo: (task: unknown, group: unknown, item: unknown, hand?: unknown): Promise<boolean> =>
    ipcRenderer
      .invoke("ag:go", { task: str(task), group: str(group), item: str(item), hand: str(hand) })
      .then((ok) => ok === true, () => false),
  onGo: (cb: unknown) => {
    if (typeof cb !== "function") return;
    hear("ag:go", (v: unknown) => {
      const a = (v && typeof v === "object" ? v : {}) as { group?: unknown; item?: unknown; hand?: unknown };
      (cb as (group: string, item: string, hand: string) => void)(str(a.group), str(a.item), str(a.hand));
    });
  },
  onFront: (cb: unknown) => hear("ag:front", cb),
  tabOver: (on: unknown) => ipcRenderer.send("ag:tab-over", on === true),
  tabIn: (tab: unknown) => ipcRenderer.send("ag:tab-in", str(tab)),
  onTabTaken: (cb: unknown) => hear("ag:tab-taken", (v: unknown) => (cb as (tab: string) => void)(str(v))),
  // (29.6) the web pages the app is asked to open away from the page, handed to `cb` -> whether it took one
  onOpenUrl: (cb: unknown) => {
    if (typeof cb !== "function") return;
    openUrl = cb as (url: string) => boolean;
    ipcRenderer.send("ag:takes-urls");
  },
  onKey: (cb: (key: string) => void) => {
    if (typeof cb === "function") tabKeys.add(cb);
  },
  onPressed: (cb: () => void) => {
    if (typeof cb === "function") presses.add(cb);
  },
  onReleased: (cb: () => void) => {
    if (typeof cb === "function") releases.add(cb);
  },
});
