// An app's POPUPS (protocol 1.3: lighthouse.ui.popup; frontend/packages/kit/src/lighthouse.js's "Popups"): one of the app's
// manifest's `[panel] popups`, opened by its panel -- the app's own page again, the same entry on its own origin, in a
// second frame the page places outside the panel: below its anchor (a rect in the panel's own coordinates), or above
// it where that has more room, as wide as asked within the window, as tall as its page within what was asked and the
// room there. The page's, one at a time, as Chat's card (features/chat/mini/card.ts) is: another opened closes it; Esc
// closes it from anywhere on the page -- a panel's, the popup's own -- a press away from it and its anchor does (the
// page's, another panel's, a native page's), and a hover popup the pointer off it and its anchor a moment; its panel
// minimized, closed or out of sight, it goes. The page hands the two frames a MessagePort of their own and carries
// nothing over it. In the desktop app it floats over a native page (class "floats": native.ts), shown once the pages
// under it are out of sight under their pictures (onceUncovered), never under one.
//
// So one opens at once, the page keeps a frame of the app's popup page loaded and waiting, per app that declares
// popups, while a panel of it is open (`?popup=1`: the kit's `Lighthouse.connect()` waits there to be opened); the one
// opened, the next is loaded.
import { MARK } from "@lighthouse/protocol";
import { createElement } from "react";
import { hold, madeNode, PAGE, type Held } from "../../core/ui/FrameHost";
import type { AppInfo, AppPane } from "./host";
import { desktop, onceUncovered } from "./native";
import { theme } from "./theme-vars";

type Args = Record<string, unknown>;
export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}
type Side = "above" | "below";
/** What a panel asked (ui.popup's args), read. */
export interface PopupAsk {
  name: string;
  anchor: Rect | null;
  place: Side;
  width: [number, number];
  height: [number, number];
  hover: boolean;
}

export const MARGIN = 8, // a popup's least distance from the window's edges
  GAP = 6, // and from its anchor
  WIDTH: [number, number] = [240, 360],
  HEIGHT: [number, number] = [48, 420],
  SHUT_MS = 260, // a hover popup, the pointer off it and its anchor this long: closed (as Chat's card)
  SHOW_MS = 300, // a popup's page that says no height this long: shown as tall as it may be
  COVER_WAIT = 400, // and the native pages under it out of sight, this long at most (native.ts)
  HELLO_MS = 10_000; // a popup's page not connected this long: gone

/** A range asked: a number, or [least, most]; none, `dflt`. */
function range(v: unknown, dflt: [number, number]): [number, number] {
  const n = (x: unknown) => (typeof x === "number" && Number.isFinite(x) && x > 0 ? x : null);
  if (n(v) !== null) return [n(v)!, n(v)!];
  if (Array.isArray(v) && v.length === 2 && n(v[0]) !== null && n(v[1]) !== null)
    return [Math.min(n(v[0])!, n(v[1])!), Math.max(n(v[0])!, n(v[1])!)];
  if (v !== undefined && v !== null) throw new Error("a popup's width and height: a number, or [least, most]");
  return dflt;
}
/** ui.popup's args, read and checked: refused (thrown) as the app would be told. */
export function popupAsk(app: AppInfo, a: Args): PopupAsk {
  const name = String(a.name ?? "");
  const popups = app.popups || [];
  if (!popups.includes(name))
    throw new Error(
      `${app.label} has no popup ${JSON.stringify(name)}${popups.length ? ` (its manifest's [panel] popups: ${popups.join(", ")})` : ": its manifest's [panel] says no popups"}`,
    );
  const r = a.anchor as Partial<Rect> | null | undefined;
  const anchor = r && typeof r === "object" ? { x: +r.x! || 0, y: +r.y! || 0, w: +r.w! || 0, h: +r.h! || 0 } : null;
  if (a.place !== undefined && a.place !== "above" && a.place !== "below")
    throw new Error('a popup\'s place: "below" or "above"');
  if (a.close !== undefined && a.close !== "press" && a.close !== "hover")
    throw new Error('a popup\'s close: "press" or "hover"');
  return {
    name,
    anchor,
    place: (a.place as Side) || "below",
    width: range(a.width, WIDTH),
    height: range(a.height, HEIGHT),
    hover: a.close === "hover",
  };
}

/** Where a popup goes, `anchor` its anchor in the window (`view` its size): the side asked, or the other where that has
 * more room and the side asked too little for it; as wide as the most asked, within the window (never under the least
 * while the window has room); as tall as its page (`content`; none yet: the most) within what was asked and the room on
 * its side; at its anchor's left, within the window. */
export function placePopup(
  anchor: Rect,
  view: { w: number; h: number },
  ask: Pick<PopupAsk, "place" | "width" | "height">,
  content: number | null,
): { side: Side; x: number; y: number; w: number; h: number } {
  const room = Math.max(0, view.w - 2 * MARGIN);
  const w = Math.min(ask.width[1], room);
  const x = Math.max(MARGIN, Math.min(anchor.x, view.w - MARGIN - w));
  const below = view.h - (anchor.y + anchor.h) - GAP - MARGIN,
    above = anchor.y - GAP - MARGIN;
  const want = Math.min(ask.height[1], Math.max(ask.height[0], content ?? ask.height[1]));
  const roomOf = (s: Side) => (s === "below" ? below : above);
  const other: Side = ask.place === "below" ? "above" : "below";
  const side = roomOf(ask.place) < want && roomOf(other) > roomOf(ask.place) ? other : ask.place;
  const h = Math.max(24, Math.min(want, roomOf(side)));
  const y = side === "below" ? anchor.y + anchor.h + GAP : anchor.y - GAP - h;
  return { side, x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) };
}

/** An answer of the page's with a port to hand the panel with it (host.ts's reply transfers it). */
export class WithPort {
  constructor(
    readonly value: Args,
    readonly port: MessagePort,
  ) {}
}

/** Keys a frame of an app's told the page (its kit's `_key`: Esc, and keys with Ctrl or ⌘ it left unhandled): as if
 * pressed on the page. */
export function pageKey(a: Args): void {
  document.dispatchEvent(
    new KeyboardEvent("keydown", {
      key: String(a.key),
      code: String(a.code || ""),
      metaKey: !!a.meta,
      ctrlKey: !!a.ctrl,
      shiftKey: !!a.shift,
      altKey: !!a.alt,
      bubbles: true,
      cancelable: true,
    }),
  );
}

// ---------------------------------------------------------------- a popup's frame

/** The `ui` calls a popup's page is served, through the panel that opened it: what acts on the page. */
const THROUGH_OPENER = new Set([
  "ui.focus",
  "ui.show",
  "ui.intent",
  "ui.link",
  "ui.spelling_check",
  "ui.spelling_learn",
]);

/** One frame of an app's popup page: loaded and waiting (`?popup=1`), then a popup once opened. */
class PopupFrame {
  readonly node: HTMLDivElement;
  readonly frame: HTMLIFrameElement;
  private readonly held: Held; // (its element the frame host's, at the page's own level: core/ui/FrameHost.tsx)
  /** Its page connected (its kit's hello): ready to be opened. */
  hello = false;
  private waiting: (() => void)[] = [];
  /** The popup it is, once opened. */
  open: Open | null = null;
  private readonly onMessage = (ev: MessageEvent) => this.take(ev);
  private readonly onTheme = () => requestAnimationFrame(() => this.hello && this.push("theme", { value: theme() }));

  constructor(readonly app: AppInfo) {
    const got: { node?: HTMLDivElement; frame?: HTMLIFrameElement } = {};
    this.held = hold(
      PAGE,
      createElement(
        "div",
        {
          ref: (n: HTMLDivElement | null) => void (n && (got.node = n)),
          className: "app-popup waiting",
          "data-app": app.name,
        },
        createElement("iframe", {
          ref: (f: HTMLIFrameElement | null) => void (f && (got.frame = f)),
          className: "app-popup-frame",
          title: `${app.label} popup`,
          sandbox: "allow-scripts allow-same-origin allow-forms allow-popups allow-downloads allow-modals",
          src: `${app.origin}/?${new URLSearchParams({ popup: "1", host: location.origin })}`,
        }),
      ),
    );
    this.node = madeNode(got.node, `${app.label}'s popup`);
    this.frame = madeNode(got.frame, `${app.label}'s popup frame`);
    window.addEventListener("message", this.onMessage);
    window.addEventListener("ag-theme", this.onTheme); // the theme changed: told to its page, as to a panel
  }

  /** `then` once its page has connected (at once, if it has). */
  ready(then: () => void): void {
    if (this.hello) then();
    else this.waiting.push(then);
  }
  push(kind: string, body: Args, transfer: Transferable[] = []): void {
    this.frame.contentWindow?.postMessage({ ag: MARK, push: kind, ...body }, this.app.origin, transfer);
  }
  private reply(id: unknown, ok: boolean, value: unknown, error?: string): void {
    if (id === undefined) return;
    this.frame.contentWindow?.postMessage({ ag: MARK, re: id, ok, value, error }, this.app.origin);
  }
  private take(ev: MessageEvent): void {
    if (ev.source !== this.frame.contentWindow || ev.origin !== this.app.origin) return;
    const m = ev.data as Args & { ag?: number; id?: number; op?: string };
    if (!m || m.ag !== MARK || typeof m.op !== "string") return;
    const a = (m.args && typeof m.args === "object" ? m.args : {}) as Args;
    Promise.resolve()
      .then(() => this.answer(m.op as string, a))
      .then(
        (v) => this.reply(m.id, true, v ?? null),
        (e: unknown) => this.reply(m.id, false, null, String((e as Error).message || e)),
      );
  }
  private answer(op: string, a: Args): unknown {
    const o = this.open;
    switch (op) {
      case "_hello": {
        const d = desktop();
        this.hello = true;
        for (const then of this.waiting.splice(0)) then();
        return {
          protocol: a.protocol,
          popup: true,
          spelling: !!d?.spelling,
          calls: [
            "ui.theme",
            "ui.selection",
            "ui.request_focus",
            ...[...THROUGH_OPENER].filter((n) => !n.startsWith("ui.spelling_") || !!d?.spelling),
          ],
          theme: theme(),
        };
      }
      case "_key":
        pageKey(a);
        return null;
      case "_pressed": // a press in the popup: nothing closed (the page's own menus are, as a press in a panel closes them)
        o?.pane.hooks.pressed?.();
        return null;
      case "_popup_size":
        if (o) o.sized(Number(a.h) || 0);
        return null;
      case "_popup_hover": // the pointer on it, or off it (its own page's word: the page hears nothing in a frame)
        o?.onPopup(!!a.on);
        return null;
      case "_popup_close":
        o?.close("closed");
        return null;
      case "ui.request_focus":
        this.frame.focus();
        return null;
    }
    if (!o) throw new Error(`${op}: this popup is not open`);
    if (THROUGH_OPENER.has(op)) return o.pane.answerFor(op, a);
    throw new Error(`${op}: not a popup's (ask the panel that opened it)`);
  }
  destroy(): void {
    window.removeEventListener("message", this.onMessage);
    window.removeEventListener("ag-theme", this.onTheme);
    this.held.release();
  }
}

// ---------------------------------------------------------------- the frames kept ready, and the popup open

const readyFrames = new Map<string, PopupFrame>(); // by app: one loaded and waiting
const openers = new Map<string, Set<AppPane>>(); // by app: its panels open
let current: Open | null = null;
let seq = 0;

/** A panel of an app that declares popups, open (its page connected): a frame of its popup page kept ready. */
export function panelOpened(pane: AppPane): void {
  if (!pane.app.popups?.length) return;
  const name = pane.app.name;
  if (!openers.has(name)) openers.set(name, new Set());
  openers.get(name)!.add(pane);
  if (!readyFrames.has(name)) readyFrames.set(name, new PopupFrame(pane.app));
}
/** A panel gone: its popup closed; the last of its app's, the frame kept ready for it gone too. */
export function panelGone(pane: AppPane): void {
  if (current?.pane === pane) current.close("gone");
  const name = pane.app.name,
    of = openers.get(name);
  if (!of) return;
  of.delete(pane);
  if (of.size) return;
  openers.delete(name);
  readyFrames.get(name)?.destroy();
  readyFrames.delete(name);
}
/** The popup a panel opened, closed (its panel minimized, say): `why` told it. */
export function closePopupOf(pane: AppPane, why: string): void {
  if (current?.pane === pane) current.close(why);
}
/** The popup open, closed: `why` told its panel. */
export function closePopups(why = "closed"): void {
  current?.close(why);
}

/** Popup `ask` of panel `pane` opened -> the panel's answer: the popup's id, where it is, and the panel's end of their
 * port. */
export function openPopup(pane: AppPane, a: Args): Promise<WithPort> {
  const ask = popupAsk(pane.app, a);
  if (!pane.frame.isConnected || !pane.frame.checkVisibility())
    throw new Error(`${pane.app.label}: its panel is not shown, so it opens no popup`);
  current?.close("closed");
  const name = pane.app.name;
  let f = readyFrames.get(name);
  readyFrames.delete(name);
  if (!f || f.open) f = new PopupFrame(pane.app);
  setTimeout(() => {
    if (openers.has(name) && !readyFrames.has(name)) readyFrames.set(name, new PopupFrame(pane.app)); // the next
  }, 0);
  const o = new Open(`p${++seq}`, pane, ask, f);
  current = o;
  return o.start();
}
/** A press in a panel's frame (its kit's `_pressed`, at `x`, `y` in its own coordinates): the popup open closed, unless
 * it was on that popup's anchor. */
export function pressedIn(pane: AppPane, x: number, y: number): void {
  const o = current;
  if (!o) return;
  if (o.pane === pane && inRect(o.anchorIn(), x, y)) return;
  o.close("away");
}
/** A hover popup's panel's word: whether the pointer is on its anchor. */
export function anchorHovered(pane: AppPane, id: string, on: boolean): void {
  if (current && current.pane === pane && current.id === id) current.onAnchor(on);
}
/** The panel's own close of its popup (its handle's close()). */
export function closeById(pane: AppPane, id: string): void {
  if (current && current.pane === pane && current.id === id) current.close("closed");
}
const inRect = (r: Rect, x: number, y: number): boolean => x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;

class Open {
  private content: number | null = null;
  private shown = false;
  private closed = false;
  private onIt = { anchor: true, popup: false };
  private shut = 0;
  private showAt = 0;
  private told = "";
  private uncover: () => void = () => {};
  private readonly channel = new MessageChannel();
  private readonly watch = new ResizeObserver(() => this.place());
  private readonly onKey = (ev: KeyboardEvent): void => {
    if (ev.key !== "Escape") return;
    ev.preventDefault();
    ev.stopPropagation();
    this.close("esc");
  };
  private readonly onDown = (ev: PointerEvent): void => {
    if (!this.f.node.contains(ev.target as Node)) this.close("away");
  };
  private readonly onResize = () => this.place();

  constructor(
    readonly id: string,
    readonly pane: AppPane,
    readonly ask: PopupAsk,
    readonly f: PopupFrame,
  ) {
    f.open = this;
  }

  /** Placed (not shown yet), its page told once it has connected, and the panel's answer. */
  start(): Promise<WithPort> {
    const node = this.f.node;
    node.classList.remove("waiting");
    node.classList.add("placing", "floats");
    node.setAttribute("role", "dialog");
    node.setAttribute("aria-label", `${this.pane.app.label}: ${this.ask.name}`);
    document.addEventListener("keydown", this.onKey, true);
    document.addEventListener("pointerdown", this.onDown, true);
    window.addEventListener("resize", this.onResize);
    this.watch.observe(this.pane.frame);
    this.place();
    return new Promise((resolve, reject) => {
      const gone = setTimeout(() => {
        reject(new Error(`${this.pane.app.label}: its popup's page did not connect`));
        this.close("gone");
      }, HELLO_MS);
      this.f.ready(() => {
        clearTimeout(gone);
        if (this.closed) return reject(new Error("closed"));
        const inst = this.pane.instance;
        this.f.push(
          "opened",
          {
            value: {
              name: this.ask.name,
              instance: {
                app: this.pane.app.name,
                label: this.pane.app.label,
                group: inst.gatherer,
                id: inst.id,
                title: inst.title,
                folder: inst.folder,
              },
              selection: this.pane.hooks.selection(),
              theme: theme(),
            },
          },
          [this.channel.port2],
        );
        this.showAt = window.setTimeout(() => this.sized(null), SHOW_MS); // (a page that says no height)
        resolve(new WithPort(this.where(), this.channel.port1));
      });
    });
  }

  /** Its anchor, in the panel's own coordinates (the whole panel, none asked). */
  anchorIn(): Rect {
    const f = this.pane.frame;
    return this.ask.anchor || { x: 0, y: 0, w: f.clientWidth, h: f.clientHeight };
  }
  private where(): Args {
    const n = this.f.node;
    return {
      id: this.id,
      side: n.dataset.side || this.ask.place,
      w: Math.round(n.offsetWidth),
      h: Math.round(n.offsetHeight),
    };
  }

  /** Placed (again) where it goes, its panel's frame where it is now: gone if that frame is out of sight. */
  place(): void {
    if (this.closed) return;
    const f = this.pane.frame;
    if (!f.isConnected || !f.checkVisibility()) return this.close("gone");
    const r = f.getBoundingClientRect(),
      a = this.anchorIn();
    const anchor = { x: r.left + f.clientLeft + a.x, y: r.top + f.clientTop + a.y, w: a.w, h: a.h };
    const n = this.f.node;
    // its page's height, and its box's edge around its frame: the frame as tall as its page said, not that less the
    // edge -- a page as tall as its frame (Chat's card, its body scrolling) would say that again, and the popup shrink
    // by the edge each time, to its least
    const cs = getComputedStyle(n),
      edge = parseFloat(cs.borderTopWidth) + parseFloat(cs.borderBottomWidth) || 0;
    const content = this.content === null ? null : this.content + edge;
    const at = placePopup(anchor, { w: window.innerWidth, h: window.innerHeight }, this.ask, content);
    Object.assign(n.style, { left: `${at.x}px`, top: `${at.y}px`, width: `${at.w}px`, height: `${at.h}px` });
    n.dataset.side = at.side;
    n.style.setProperty("--ox", `${Math.max(12, Math.min(at.w - 12, anchor.x + anchor.w / 2 - at.x))}px`);
    const said = JSON.stringify([at.side, at.w, at.h]);
    if (this.shown && said !== this.told) {
      this.told = said;
      this.pane.popupSaid({ id: this.id, event: "placed", side: at.side, w: at.w, h: at.h });
    }
  }
  /** Its page's height (null: none said in time): placed so, and shown, the native pages under it out of sight first. */
  sized(h: number | null): void {
    if (this.closed) return;
    if (h !== null) this.content = h;
    this.place();
    if (this.shown || this.showAt === -1) return;
    clearTimeout(this.showAt);
    this.showAt = -1;
    this.uncover = onceUncovered(this.f.node, COVER_WAIT, () => this.reveal());
  }
  private reveal(): void {
    if (this.closed) return;
    this.shown = true;
    const n = this.f.node;
    n.classList.remove("placing");
    n.classList.add("grow"); // (while it grows in: its class gone once it has -- none to run, at once)
    const grown = () => n.classList.remove("grow");
    if (getComputedStyle(n).animationName === "none") grown();
    else {
      n.addEventListener("animationend", grown, { once: true });
      n.addEventListener("animationcancel", grown, { once: true });
    }
    this.told = "";
    this.place(); // (its panel told where it is)
  }

  onAnchor(on: boolean): void {
    this.onIt.anchor = on;
    this.hovered();
  }
  onPopup(on: boolean): void {
    this.onIt.popup = on;
    this.hovered();
  }
  // a hover popup: closed a moment after the pointer is on neither it nor its anchor
  private hovered(): void {
    if (!this.ask.hover || this.closed) return;
    clearTimeout(this.shut);
    if (!this.onIt.anchor && !this.onIt.popup) this.shut = window.setTimeout(() => this.close("hover"), SHUT_MS);
  }

  close(why: string): void {
    if (this.closed) return;
    this.closed = true;
    if (current === this) current = null;
    clearTimeout(this.shut);
    clearTimeout(this.showAt);
    this.uncover();
    this.watch.disconnect();
    document.removeEventListener("keydown", this.onKey, true);
    document.removeEventListener("pointerdown", this.onDown, true);
    window.removeEventListener("resize", this.onResize);
    this.f.destroy();
    this.channel.port1.close();
    this.pane.popupSaid({ id: this.id, event: "closed", why });
  }
}

// a press on a native page of the desktop app's (which the page never hears): the popup open closed, as a press on the
// page closes it
if (typeof window !== "undefined") desktop()?.onPressed?.(() => closePopups("away"));
