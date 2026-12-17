// THE SIDEBAR IN A SNAPSHOT (a page that stands alone, its data inside it: `lighthouse --out`; index.html's
// AG_SNAPSHOT): with no server there is no app's origin to load the Sidebar's panel from, nor a connection for it --
// so the snapshot carries the Sidebar's snapshot build (apps/sidebar/panel's `vite build --mode snapshot`: one script,
// the kit's fake lighthouse in it, fed the snapshot's home: @lighthouse/kit/snapshot), its SNAPSHOT.side (the server's
// page(snapshot)), and its list's frame is made of that, on this page's own origin (srcdoc), in the list's column as a
// live page's Sidebar is (the layout's slots.ts). What a panel's kit would ask of the page by postMessage, its frame
// asks here (LIGHTHOUSE_SNAPSHOT_HOST, on this window: SnapshotHost), answered as the page answers a panel's -- what the page
// shows (layout.watch), layout.show and close, notify.say (shell-calls.ts's), the theme, its shape (ui.mode, ui.set_mode:
// the list folded to the rail, the layout's), the keys (ui.request_focus) -- and its popups (the hover card, a menu), each
// a frame of the same build placed as a panel's popup is (popups.ts's placePopup), a port between the two, one at a time,
// closed by Esc, a press away, or its panel.
import type { SnapshotHost, SnapshotPopupEvents } from "@lighthouse/kit/snapshot";
import { createElement } from "react";
import { SNAPSHOT } from "../../core/page/state";
import { hold, madeNode, PAGE, type Held } from "../../core/ui/FrameHost";
import type { AppInfo, AppPane } from "./host";
import { pageKey, placePopup, popupAsk, type PopupAsk, type Rect } from "./popups";
import { SHELL, SHELL_STREAMS } from "./shell-calls";
import { theme } from "./theme-vars";

type Args = Record<string, unknown>;
/** The Sidebar's snapshot build, as the snapshot carries it: its page, and its script to go inside it. */
interface Side {
  html: string;
  script: string;
}
/** What the layout's slot hands the Sidebar's frame: its shape asked (ui.set_mode) -> whether it is folded now; what the
 * page's buttons cover of its top right (its corner: the list's column's hide button, the layout's side.ts). */
export interface SnapshotHooks {
  setMin(on: boolean): boolean;
  corner: number;
}

const sideOf = (): Side | null => {
  const s = (SNAPSHOT as { side?: Side } | null)?.side;
  return s && typeof s.html === "string" && typeof s.script === "string" ? s : null;
};
/** Whether this page is a snapshot that carries the Sidebar's panel (its list the Sidebar's frame). */
export const snapshotSide = (): boolean => !!sideOf();

/** The build's page, its script inside it (the server escaped what would close it). */
const pageOf = (s: Side): string =>
  s.html.replace("</head>", () => `<script type="module">${s.script}</script>\n</head>`);

const APP = {
  name: "sidebar",
  label: "Sidebar",
  popups: ["card", "menu", "start"],
  slot: "side",
} as unknown as AppInfo;
/** What shell-calls.ts's answers read of the panel asking: its app (the side slot's). */
const PANE = { app: APP } as unknown as AppPane;
/** The snapshot's data, as the frame reads it: all but the Sidebar's own build. */
const data = () => {
  const rest = { ...((SNAPSHOT || {}) as Record<string, unknown>) };
  delete rest.side;
  return rest as SnapshotHost["snapshot"];
};

// ---------------------------------------------------------------- its popups

let current: Popup | null = null;
let ids = 0;

/** A frame of the build's popup page, kept loaded and waiting -- so one opens at once, as a live page keeps one -- then
 * a popup, once opened: its page told its name and its end of the port to its opener (SnapshotHost's popupOf). */
class PopupFrame {
  readonly node: HTMLDivElement;
  readonly frame: HTMLIFrameElement;
  private readonly held: Held; // (its element the frame host's, at the page's own level)
  open: Popup | null = null;
  readonly opened: Promise<{ name: string; port: MessagePort }>;
  told: (v: { name: string; port: MessagePort }) => void = () => {};
  constructor(html: string) {
    const got: { node?: HTMLDivElement; frame?: HTMLIFrameElement } = {};
    this.held = hold(
      PAGE,
      createElement(
        "div",
        {
          ref: (n: HTMLDivElement | null) => void (n && (got.node = n)),
          className: "app-popup waiting",
          "data-app": APP.name,
        },
        createElement("iframe", {
          ref: (f: HTMLIFrameElement | null) => void (f && (got.frame = f)),
          className: "app-popup-frame",
          title: `${APP.label} popup`,
        }),
      ),
    );
    this.node = madeNode(got.node, "the Sidebar's popup");
    this.frame = madeNode(got.frame, "the Sidebar's popup frame");
    this.opened = new Promise((resolve) => (this.told = resolve));
    frames.set(this.frame, this);
    this.frame.srcdoc = html;
  }
  destroy(): void {
    frames.delete(this.frame);
    this.held.release();
  }
}
const frames = new Map<Element, PopupFrame>();
let ready: PopupFrame | null = null;
/** The frame kept waiting (made now if none is). */
const readyFrame = (html: string): PopupFrame => (ready ??= new PopupFrame(html));

/** One popup of the Sidebar's, placed by its anchor in its opener's frame. */
class Popup {
  readonly node: HTMLDivElement;
  readonly channel = new MessageChannel();
  private content: number | null = null;
  private shown = false;
  private closed = false;
  private readonly onKey = (ev: KeyboardEvent): void => {
    if (ev.key !== "Escape") return;
    ev.preventDefault();
    ev.stopPropagation();
    this.close("esc");
  };
  private readonly onDown = (ev: PointerEvent): void => {
    if (!this.node.contains(ev.target as Node)) this.close("away");
  };
  private readonly onResize = () => this.place();

  constructor(
    readonly id: string,
    readonly ask: PopupAsk,
    readonly opener: HTMLIFrameElement,
    readonly events: SnapshotPopupEvents,
    readonly f: PopupFrame,
  ) {
    this.node = f.node;
    f.open = this;
    this.node.classList.remove("waiting");
    this.node.classList.add("placing", "floats");
    this.node.setAttribute("role", "dialog");
    this.node.setAttribute("aria-label", `${APP.label}: ${ask.name}`);
    f.told({ name: ask.name, port: this.channel.port2 });
    document.addEventListener("keydown", this.onKey, true);
    document.addEventListener("pointerdown", this.onDown, true);
    window.addEventListener("resize", this.onResize);
    this.place();
  }
  /** Its anchor, in its opener's frame's own coordinates (none asked: the whole frame). */
  anchorIn(): Rect {
    return this.ask.anchor || { x: 0, y: 0, w: this.opener.clientWidth, h: this.opener.clientHeight };
  }
  place(): void {
    if (this.closed) return;
    const f = this.opener;
    if (!f.isConnected) return this.close("gone");
    const r = f.getBoundingClientRect(),
      a = this.anchorIn();
    const anchor = { x: r.left + f.clientLeft + a.x, y: r.top + f.clientTop + a.y, w: a.w, h: a.h };
    const cs = getComputedStyle(this.node),
      edge = parseFloat(cs.borderTopWidth) + parseFloat(cs.borderBottomWidth) || 0;
    const at = placePopup(
      anchor,
      { w: window.innerWidth, h: window.innerHeight },
      this.ask,
      this.content === null ? null : this.content + edge,
    );
    Object.assign(this.node.style, { left: `${at.x}px`, top: `${at.y}px`, width: `${at.w}px`, height: `${at.h}px` });
    this.node.dataset.side = at.side;
    this.node.style.setProperty("--ox", `${Math.max(12, Math.min(at.w - 12, anchor.x + anchor.w / 2 - at.x))}px`);
    if (this.shown) this.events.placed({ side: at.side, w: at.w, h: at.h });
  }
  /** Its page's height: placed so, and shown. */
  sized(h: number): void {
    if (this.closed) return;
    this.content = h;
    this.place();
    if (this.shown) return;
    this.shown = true;
    const n = this.node;
    n.classList.remove("placing");
    n.classList.add("grow"); // (while it grows in: its class gone once it has -- none to run, at once: popups.ts's)
    const grown = () => n.classList.remove("grow");
    if (getComputedStyle(n).animationName === "none") grown();
    else {
      n.addEventListener("animationend", grown, { once: true });
      n.addEventListener("animationcancel", grown, { once: true });
    }
    this.place(); // (its panel told where it is)
  }
  /** A press in its opener's frame (its own coordinates): on its anchor, left open; else away. */
  pressedIn(x: number, y: number): void {
    const a = this.anchorIn();
    if (x >= a.x && y >= a.y && x < a.x + a.w && y < a.y + a.h) return;
    this.close("away");
  }
  close(why: string): void {
    if (this.closed) return;
    this.closed = true;
    if (current === this) current = null;
    document.removeEventListener("keydown", this.onKey, true);
    document.removeEventListener("pointerdown", this.onDown, true);
    window.removeEventListener("resize", this.onResize);
    this.f.destroy();
    this.channel.port1.close();
    this.events.closed(why);
  }
}
const frameOf = (w: Window): PopupFrame | null => (w.frameElement && frames.get(w.frameElement)) || null;
const popupOfWindow = (w: Window): Popup | null => frameOf(w)?.open || null;

// ---------------------------------------------------------------- the frame

/** The Sidebar's frame in a snapshot, made in `place` (the list's column: the frame host's, kept there) -- what the
 * layout's side slot holds as it holds a live panel (its node, its frame, its mode told) -- or null: the snapshot
 * carries no Sidebar. */
export function snapshotPanel(
  hooks: SnapshotHooks,
  place: Element,
): {
  node: HTMLElement;
  frame: HTMLIFrameElement;
  minimized(on: boolean): void;
  destroy(): void;
} | null {
  const side = sideOf();
  if (!side) return null;
  const html = pageOf(side);
  const got: { node?: HTMLElement; frame?: HTMLIFrameElement } = {};
  const held = hold(
    place,
    createElement(
      "section",
      {
        ref: (n: HTMLElement | null) => void (n && (got.node = n)),
        className: "app-pane slot-pane",
        "data-app": APP.name,
        "data-slot": "side",
        "aria-label": APP.label,
      },
      createElement("iframe", {
        ref: (f: HTMLIFrameElement | null) => void (f && (got.frame = f)),
        className: "app-frame",
        title: APP.label,
      }),
    ),
  );
  const node = madeNode(got.node, "the Sidebar's panel"),
    frame = madeNode(got.frame, "the Sidebar's frame");
  let folded = false;
  const modes = new Set<(m: unknown) => void>();
  // the theme followed by each frame (the panel's, a popup's), told it as it changes -- a frame gone, let go of
  const themed = new Map<(t: unknown) => void, Window>();
  const onTheme = () =>
    requestAnimationFrame(() => {
      for (const [fn, w] of [...themed])
        if (w.frameElement?.isConnected) fn(theme());
        else themed.delete(fn);
    });
  window.addEventListener("ag-theme", onTheme);
  const own = (w: Window) => w.frameElement === frame;
  const host: SnapshotHost = {
    snapshot: data(),
    corner: hooks.corner,
    popupOf: (w) => frameOf(w)?.opened || null,
    follow: (call, args, w, fn) => {
      if (call === "ui.theme") {
        fn(theme());
        themed.set(fn, w);
      } else if (call === "ui.mode" && own(w)) {
        fn(folded ? "compact" : "whole");
        modes.add(fn);
      } else if (call === "ui.selection") fn(null);
      else if (call in SHELL_STREAMS) SHELL_STREAMS[call](PANE, args, fn, () => {});
    },
    call: (call, args, w) => {
      if (call === "ui.set_mode") return hooks.setMin(args.mode === "compact") ? "compact" : "whole";
      if (call === "ui.request_focus") return void (w.frameElement as HTMLIFrameElement | null)?.focus();
      if (call === "_popup_close") return void popupOfWindow(w)?.close("closed");
      if (call in SHELL) return SHELL[call](PANE, args);
      return null;
    },
    popup: (args, w, events) => {
      const ask = popupAsk(APP, args);
      const opener = w.frameElement as HTMLIFrameElement | null;
      if (!opener) return Promise.reject(new Error("a popup of no frame's"));
      current?.close("closed");
      const f = readyFrame(html);
      ready = null;
      const p = (current = new Popup(`p${++ids}`, ask, opener, events, f));
      setTimeout(() => readyFrame(html), 0); // (the next kept waiting)
      return Promise.resolve({ id: p.id, side: p.node.dataset.side || ask.place, port: p.channel.port1 });
    },
    closePopup: (id) => {
      if (current && current.id === id) current.close("closed");
    },
    sized: (w, h) => popupOfWindow(w)?.sized(h),
    pressed: (w, x, y) => {
      if (!current || popupOfWindow(w) === current) return;
      if (w.frameElement === current.opener) current.pressedIn(x, y);
      else current.close("away");
    },
    key: (_w, k) => pageKey(k as unknown as Args),
  };
  (window as unknown as { LIGHTHOUSE_SNAPSHOT_HOST: SnapshotHost }).LIGHTHOUSE_SNAPSHOT_HOST = host;
  frame.srcdoc = html;
  // a popup's frame kept waiting, once the panel's own has loaded (not its first draw's to wait on)
  frame.addEventListener("load", () => setTimeout(() => readyFrame(html), 100), { once: true });
  return {
    node,
    frame,
    minimized: (on) => {
      folded = on;
      for (const fn of [...modes]) fn(on ? "compact" : "whole");
    },
    destroy: () => {
      window.removeEventListener("ag-theme", onTheme);
      themed.clear();
      current?.close("gone");
      ready?.destroy();
      ready = null;
      modes.clear();
      held.release();
    },
  };
}
