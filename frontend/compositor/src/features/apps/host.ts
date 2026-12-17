// The page's side of an app's panel (DESIGN.md, "Apps: the platform"; frontend/packages/kit/src/lighthouse.js is
// the panel's side): an app's pane -- its iframe on the app's own origin (a port of its own: application_layer/server/
// app_ports.py), made with its box by the frame host (core/ui/FrameHost.tsx) in the place its owner gives it, and
// kept there till it goes -- with no head over it, and a small × over its top right corner that closes the panel (the
// list's row closes the app, attaches agents by its task, names it and moves it) -- and the bridge between them for
// what acts on the page: the panel's `lighthouse.ui` calls come here by postMessage, from the app's origin only, and are
// answered as calls.ts says. What the panel is told of the page (the theme, the agent in focus, the group's actors, a
// native page's still picture) goes back the same way. The rest of its calls, and its handlers' calls, go over its own
// connection to the platform (api/panel_socket.py): the page hands it a handler's call through the platform (`intent`).
// The layout (src/features/layout/app-panels.ts) keeps the pane among its others, as it keeps an actor's -- and
// MINIMIZES it by the rules an actor's pane is minimized by (features/layout/mins.ts; protocol 1.3), telling it so here
// (`minimized`): its panel told its mode (ui.mode), and drawn either in its own small form (its manifest's `[panel]
// compact`: its frame as tall as it asks, ui.compact_height) or, any other, as the page's one-line bar -- the app's
// mark, its name, its notices' count -- its frame kept as it is but not drawn, so whole again at once; the way back
// and its × beside either. Its button (beside its ×, where it can be minimized) and its own ask (ui.set_mode) go to
// the layout. Its POPUPS (ui.popup) are popups.ts's.
import { MARK, PROTOCOL } from "@lighthouse/protocol";
import type { JSONObject } from "@lighthouse/kit/lighthouse";
import { lighthouse, type Offered } from "../../core/features";
import { contributions } from "../contributions/provide";
import { layout } from "../layout/provide";
import type { AppListed, Instance } from "../../core/model/types";
import { createElement, type CSSProperties } from "react";
import { flushSync } from "react-dom";
import { create } from "zustand";
import { hold, madeNode, type Held } from "../../core/ui/FrameHost";
import { heard, PanelPartsIn, type PanelState, type PanelStore } from "./PanelParts";
import { ANSWERS, isCall, uiServed } from "./calls";
import { checked, isShell, openStream, SHELL, shellServed } from "./shell-calls";
import { groupApps, movedPane, type Moved } from "./found";
import { dragEnd, dragMove, openPanes, type DragItem } from "./drag";
import { drawing, type Drawing } from "./drawn";
import { desktop, nativePanes, nativeSoon, type NativePlace } from "./native";
import { anchorHovered, closeById, closePopupOf, pageKey, panelGone, panelOpened, pressedIn, WithPort } from "./popups";
import { paneTheme, theme, type AgTheme } from "./theme-vars";
import type { PaneHooks, PaneSaid, Selection } from "./hooks";

export { theme, type AgTheme };

/** An app found, as the host lists it (apps.list), and its open instance: as generated from the server's schema
 * (core/model/types.ts). */
export type AppInfo = AppListed;
export type { Instance } from "../../core/model/types";
export type { Actors, AgentState, OwnSaid, PaneHooks, PaneSaid, Selection } from "./hooks";
/** A panel's own small form's height (ui.compact_height), the least and the most the page gives it, and before it says. */
export const COMPACT = { least: 28, most: 240, first: 48 } as const;
/** What the page's buttons over a panel's top right corner cover: its × alone; its minimize button too; (1.4) its
 * frame's menu ("⋯"), where apps offer something on it, a button more. */
const CORNER = { x: 40, button: 32 } as const;
type Msg = Record<string, unknown> & { ag?: number; id?: number; op?: string; stream?: boolean };

export {
  load,
  readYet,
  found,
  slotted,
  inSlot,
  loaded,
  named,
  open,
  instanceOf,
  groupApps,
  attachedTo,
  handler,
  handlers,
} from "./found";

/** What a panel's element is as it is made, as its owner says (the frame host draws it so once: what changes after is
 * the owner's to set) -- its place's own classes, out of sight or inert till it is shown, its slot. */
export interface PanelLook {
  className?: string;
  hidden?: boolean;
  inert?: boolean;
  slot?: string;
}

/** What a pane is called (its label, as a head named it before panes had none): the app, then the user's name for it,
 * else its own title (not the app's name again), else its folder's name -- as the list names it (@lighthouse/ui/home/tasks's
 * appShown). */
export function paneName(app: AppInfo, i: Instance): string {
  const title = i.title !== app.label ? i.title : "";
  const n = i.name || title || (i.folder || "").split("/").filter(Boolean).pop() || "";
  return n ? `${app.label} · ${n}` : app.label;
}

/** The panels in sight now (each frame laid out: none of the places kept out of sight -- the overlay's while it is
 * closed, the new tab's while another tab shows), each once it has started (AppPane.started). */
export function startedInSight(): Promise<void>[] {
  return [...openPanes].filter((p) => p.node.isConnected && p.node.getClientRects().length > 0).map((p) => p.started);
}

// The desktop app's word that the button went up over one of its native pages, which neither the page nor any frame
// hears: told every panel (the page's own drags: core/page/press-drag.ts).
if (typeof window !== "undefined") desktop()?.onReleased?.(() => openPanes.forEach((p) => p.released()));

/** A handler's call for the panel (the definition's panel handlers), from the page's own name for it: a link to
 * something in the app opened (its `link`), one of its notices clicked (`notice_opened`), any other intent (`intent`) --
 * handed to the panel over its own connection, by the platform (the system tier's apps.handle: api/panel_socket.py). */
function handlerOf(kind: string, data: Record<string, unknown>): [string, Record<string, unknown>] {
  if (kind === "link") return ["link", data];
  if (kind === "notice") return ["notice_opened", { where: data.where ?? null, id: data.id }];
  return ["intent", { kind, data }];
}

/** One app's pane: its frame, and the bridge to the panel in it. */
export class AppPane {
  readonly node: HTMLElement;
  readonly frame: HTMLIFrameElement;
  /** Its element, the frame host's (core/ui/FrameHost.tsx): made in its place, kept there till it goes. */
  private readonly element: Held;
  /** Its panel's own connection to the platform (api/panel_socket.py), as the panel names it once it is open. */
  private conn = "";
  /** The instance's word followed (openBase): its stream while open; `gone`, once the pane is, never again. */
  private base: { close(): void } | null = null;
  private gone = false;
  private attached: string[] = [];
  private ready = false;
  private held: [string, Record<string, unknown>][] = []; // intents for a panel whose connection is not open yet
  /** its streams of the page's open (the system tier's layout.watch, notify.system), by its id: what stops each */
  private readonly streams = new Map<number, () => void>();
  private readonly onMessage = (ev: MessageEvent) => this.take(ev);
  /** Whether its panel's calls of the page are answered (hooks.vouched: null till it says; its calls held meanwhile). */
  private vouched: boolean | null = true;
  private unvouched: MessageEvent[] = [];
  private readonly onTheme = () => requestAnimationFrame(() => this.push("theme", { value: this.themeNow() }));
  /** The theme it is told: an agent pane's and an app of Lighthouse's own's with how an actor at work is drawn (the system
   * tier's ui.theme; the Monitor's cards). */
  private readonly themeNow = (): AgTheme => (this.agentPane || this.app.first_party ? paneTheme() : theme());
  /** Where its panel asks a native page of its app kept (lighthouse.ui.nativePlace), in the frame's own coordinates; and
   * where its panel was laid out as it told it (native.ts's laidOut: its frame's box, which its page is laid out to). */
  native: NativePlace | null = null;
  nativeFor = { x: 0, y: 0, w: 0, h: 0 };
  /** MINIMIZED, as the layout last said (`minimized`), and whether it can be; its small form's height. */
  private mini = false;
  private compactPx: number = COMPACT.first;
  private told = { mode: "whole", corner: CORNER.x as number };
  /** What its own parts over its frame show (PanelParts.tsx: its "⋯", its minimize button, its ×, its one-line bar). */
  private readonly parts: PanelStore = create<PanelState>()(() => ({ more: false, min: false, mini: null }));
  /** An agent pane's (its app's manifest's [panel] slot "agent": Chat's): bound to no instance, told the pane it draws
   * (`paneChanged`); its head, its × and its small form its own -- none of the page's drawn over it. */
  readonly agentPane: boolean;
  private toldPane = "";
  private readonly offChange: () => void;
  /** (1.4) Its panel takes what is dropped on it (it registered a `drop` handler: lighthouse.ui.onDrop). */
  takesDrops = false;
  /** Once its frame has loaded and its panel's own connection is open (`_ready`): what the page waits on, for the
   * panels in sight, before it loads those out of sight (slots.ts's placeLater). */
  readonly started: Promise<void>;
  private connected: () => void = () => {};
  /** (29.5) Its frame not seen till its panel says it is drawn (drawn.ts). */
  readonly drawing: Drawing;

  /** `app`'s panel for `instance`, made in `place` (the frame host's: kept there, never moved, till it goes), as `look`
   * says. */
  constructor(
    readonly app: AppInfo,
    public instance: Instance,
    readonly hooks: PaneHooks,
    place: Element,
    look: PanelLook = {},
  ) {
    this.agentPane = app.slot === "agent";
    const q = this.agentPane
      ? new URLSearchParams({ host: location.origin }) // (bound to no instance: its pane's agent told it)
      : new URLSearchParams({ gatherer: instance.gatherer, instance: instance.id, host: location.origin });
    // its panel closed (the app left open): a small × over its frame's top right corner, which the panel keeps clear
    // (frontend/packages/kit/src/lighthouse.js's --ag-corner); minimized by its button, beside its ×, where the layout lets
    // it be (as an actor's pane's: "Minimize the chat"); its frame's menu ("⋯"), shown while apps offer something on it
    // (1.4: the contribution point "panel") -- PanelParts.tsx, drawn after the frame, in its element (none for an agent
    // pane); drawn at once -- but the side's and the corner's, whose parts their slot never shows (slots.css): with the
    // page's next draw, not before its first
    const acts = {
      label: app.label,
      moreIcon: contributions.icon?.("list", 15) || null,
      more: (button: HTMLElement) => {
        const items = this.offered();
        if (items.length) hooks.menu?.(button, paneName(app, this.instance), items, `panel:${this.instance.id}`);
      },
      collapse: () => void hooks.setMin?.(true),
      minimize: hooks.minimize,
      close: () => void (hooks.end ?? hooks.close)(),
      whole: () => void this.hooks.setMin?.(false),
    };
    const parts = this.agentPane
      ? null
      : createElement(PanelPartsIn, {
          parts: this.parts,
          acts,
          later: app.slot === "side" || app.slot === "corner",
        });
    const got: { node?: HTMLElement; frame?: HTMLIFrameElement } = {};
    this.element = hold(
      place,
      createElement(
        "section",
        {
          ref: (n: HTMLElement | null) => void (n && (got.node = n)),
          className: ["app-pane", this.agentPane ? "agent-pane" : "", look.className || ""].filter(Boolean).join(" "),
          "data-app": app.name,
          "data-slot": look.slot,
          "aria-label": paneName(app, instance),
          hidden: look.hidden,
          inert: look.inert,
          style: { "--compact-h": `${this.compactPx}px` } as CSSProperties,
        },
        createElement("iframe", {
          ref: (f: HTMLIFrameElement | null) => void (f && (got.frame = f)),
          className: "app-frame",
          src: `${app.origin}/?${q}`,
          title: `${app.label}${instance.title ? ` · ${instance.title}` : ""}`,
          sandbox: "allow-scripts allow-same-origin allow-forms allow-popups allow-downloads allow-modals",
          // a page of its own may go full screen (pdf.js's presentation mode), as one on the platform's origin may:
          // another origin is let only as `allow` says (WebKit says a check it fails as an error of the page's)
          allow: "fullscreen",
        }),
        parts,
      ),
    );
    this.node = madeNode(got.node, `${app.label}'s panel`);
    this.frame = madeNode(got.frame, `${app.label}'s frame`);
    this.drawing = drawing(this.node); // (29.5: marked before the page next draws, so never seen before)
    this.started = Promise.all([
      new Promise<void>((loaded) => this.frame.addEventListener("load", () => loaded(), { once: true })),
      new Promise<void>((open) => (this.connected = open)),
    ]).then(() => {});
    // an agent pane draws its head, its × and its minimize button itself (Chat's): none of the page's over it
    if (this.agentPane) this.told.corner = 0;
    this.offChange = contributions.onChange?.(() => this.drawMore()) || (() => {});
    openPanes.add(this);
    this.drawMore(); // (what apps offer on it now)
    // (1.4) the page's own drags onto its panel, if it takes drops: drag.ts's, by where the pointer is
    window.addEventListener("message", this.onMessage);
    window.addEventListener("ag-theme", this.onTheme); // the theme changed: told to the panel
    if (hooks.vouched) {
      this.vouched = null;
      void hooks.vouched.then((ok) => {
        this.vouched = ok;
        for (const ev of this.unvouched.splice(0)) if (ok) this.take(ev);
      });
    }
  }

  /** Shown again after it was held out of sight (the layout's holdAppPane): the theme told again -- picked meanwhile
   * (in Settings, a tab of its own), a frame out of sight may have drawn it with no styles to read (Firefox's). */
  shownAgain(): void {
    this.onTheme();
  }
  /** What the old page asks of a pane (the layout's `call`): the theme, which it tells every pane of. */
  call(what: string): void {
    if (what === "theme") this.onTheme();
  }
  private lastActors = "";
  /** The page's actors changed: told to a panel that asks for them, if what it is told changed. */
  actorsChanged(): void {
    if ((!this.app.capabilities?.actors && !this.agentPane) || !this.hooks.actors) return;
    const now = this.hooks.actors();
    const sig = JSON.stringify(now);
    if (sig === this.lastActors) return;
    this.lastActors = sig;
    this.push("actors", { value: now });
  }
  selection(sel: Selection | null): void {
    this.push("selection", { value: sel });
  }
  /** An agent pane's: the pane it draws as the page has it now told to its panel, if that changed (ui.pane). */
  paneChanged(): void {
    if (!this.agentPane || !this.hooks.pane) return;
    const now = this.hooks.pane(),
      sig = JSON.stringify(now);
    if (sig === this.toldPane) return;
    this.toldPane = sig;
    this.push("pane", { value: now });
  }
  /** An intent for the panel (a link to it, one of its notices clicked, any other): held until its connection is open
   * (a pane just opened for it), then handed to it over that connection -- to the handler its panel registers for it
   * (lighthouse.js). */
  intent(kind: string, data: Record<string, unknown>): void {
    if (this.conn) this.handle(kind, data);
    else this.held.push([kind, data]);
  }
  private handle(kind: string, data: Record<string, unknown>): void {
    const [handler, args] = handlerOf(kind, data);
    lighthouse.system.apps
      .handle(this.instance.gatherer, this.instance.id, this.conn, handler, { args: args as JSONObject })
      .catch((e: unknown) =>
        console.error(`${this.app.label}: ${handler} not handed to its panel: ${(e as Error).message}`),
      );
  }

  /** (1.4) What apps offer on its frame: their [[menus]] at "panel" whose `when` holds of it (`app`, the app whose
   * panel it is; `own`, the offering app's own), each given the panel ({app, instance, group}) alone. */
  offered(): Offered[] {
    if (!contributions.at) return [];
    const name = this.app.name;
    return contributions.at("panel", (by) => ({ app: name, own: by === name }), {
      app: name,
      instance: this.instance.id,
      group: this.instance.gatherer,
    });
  }
  /** Its "⋯" shown or not, as apps offer something on it now; what the page's buttons cover told the panel. */
  drawMore(): void {
    const any = !this.mini && !this.agentPane && this.offered().length > 0; // (an agent pane: none of the page's)
    this.setParts({ more: any });
    this.tellCorner();
  }
  private cornerButtons(): number {
    const { min, more } = this.parts.getState();
    return Number(min) + Number(more) + 2 * Number(!!this.hooks.minimize); // (its minimize button and its handle)
  }
  private tellCorner(): void {
    const corner =
      this.mini || this.agentPane ? 0 : (this.hooks.corner ?? CORNER.x + CORNER.button * this.cornerButtons());
    if (corner !== this.told.corner) this.push("corner", { value: corner });
    this.told = { ...this.told, corner };
  }

  /** (1.4) `item` dropped on its panel at (`x`, `y`), its own coordinates: handed to its `drop` handler over its own
   * connection (through the platform) -> whether it took it. */
  async drop(item: DragItem, x: number, y: number): Promise<boolean> {
    if (!this.conn) return false;
    const got = (await lighthouse.system.apps.handle(this.instance.gatherer, this.instance.id, this.conn, "drop", {
      args: { item, x: Math.round(x), y: Math.round(y) } as unknown as JSONObject,
    })) as { value?: unknown } | null;
    return got?.value === true;
  }

  /** Its panel gone: its element taken out of the page, its streams stopped (the instance stays open). */
  destroy(): void {
    this.offChange();
    openPanes.delete(this);
    panelGone(this); // (its popup closed)
    window.removeEventListener("message", this.onMessage);
    window.removeEventListener("ag-theme", this.onTheme);
    this.native = null;
    nativePanes.delete(this);
    nativeSoon();
    this.gone = true;
    this.base?.close();
    for (const stop of [...this.streams.values()]) stop();
    this.streams.clear();
    this.element.release(); // (its element out of the page)
  }

  /** (1.4) The mouse's button let go where no frame hears it (over a native page of the desktop app): told the panel,
   * whose kit ends each press it follows (lighthouse.ui.followPress; its ui.drag's), as the page ends its own. */
  released(): void {
    this.push("released", {});
  }

  /** What its pane shows of its frame (features/layout/stretch.ts: the frame held larger as a bar beside it is dragged),
   * told its panel, which lays its page out to it (the kit's `showVisible`); none: as the panel lays itself out. Whether
   * the panel heard it -- once it says so (false at once: no panel connected to tell). */
  visible(v: { w: number; h: number; endX: boolean; endY: boolean } | null): Promise<boolean> {
    if (!this.ready || !this.frame.contentWindow) return Promise.resolve(false);
    const n = ++this.visibleTold;
    this.push("visible", { value: v, n });
    return new Promise((resolve) => this.visibleSaid.push([n, () => resolve(true)]));
  }
  private visibleTold = 0;
  private visibleSaid: [number, () => void][] = []; // (each said once the panel says it has that one, or a later)

  private push(kind: string, body: Record<string, unknown>): void {
    if (!this.ready || !this.frame.contentWindow) return;
    this.frame.contentWindow.postMessage({ ag: MARK, push: kind, ...body }, this.app.origin);
  }

  private reply(id: number | undefined, ok: boolean, value: unknown, error?: string, kind?: string): void {
    if (id === undefined || !this.frame.contentWindow) return;
    if (value instanceof WithPort) {
      // (a popup's answer: the panel's end of their port handed with it)
      this.frame.contentWindow.postMessage({ ag: MARK, re: id, ok, value: value.value }, this.app.origin, [value.port]);
      return;
    }
    this.frame.contentWindow.postMessage(
      { ag: MARK, re: id, ok, value, error, ...(kind ? { kind } : {}) },
      this.app.origin,
    );
  }

  /** A stream of the page's the panel opened (@lighthouse/protocol's PageCalls.stream): shell-calls.ts's openStream,
   * its items posted to the panel, kept in `streams` until it ends, the panel closes it (`_close`), or the pane goes. */
  private openStream(id: number | undefined, op: string, a: Record<string, unknown>): void {
    if (id === undefined) return;
    openStream(this, this.streams, id, op, a, (m) =>
      this.frame.contentWindow?.postMessage({ ag: MARK, re: id, ...m }, this.app.origin),
    );
  }

  /** The app, the instance's group and its id: what the platform's /api/apps routes name an instance by. */
  where(): { app: string; gatherer: string; instance: string } {
    return { app: this.app.name, gatherer: this.instance.gatherer, instance: this.instance.id };
  }
  at(): { gatherer: string; instance: string } {
    return { gatherer: this.instance.gatherer, instance: this.instance.id };
  }

  private take(ev: MessageEvent): void {
    if (ev.source !== this.frame.contentWindow || ev.origin !== this.app.origin) return;
    if (this.vouched === null) return void this.unvouched.push(ev); // (answered once vouched for)
    if (!this.vouched) return;
    const m = ev.data as Msg;
    if (!m || m.ag !== MARK || typeof m.op !== "string") return;
    const args = (m.args && typeof m.args === "object" ? m.args : {}) as Record<string, unknown>;
    if (m.stream) return this.openStream(m.id, m.op, args);
    Promise.resolve()
      .then(() => this.answer(m.op as string, args))
      .then(
        (v) => {
          this.reply(m.id, true, v ?? null);
          if (m.op === "_ready") for (const [kind, data] of this.held.splice(0)) this.handle(kind, data);
          if (m.op === "_hello" && this.agentPane) this.push("apps_said", { value: this.hooks.appsSaid?.() || [] });
        },
        (e: unknown) =>
          this.reply(m.id, false, null, String((e as Error).message || e), (e as { kind?: string })?.kind),
      );
  }

  /** A call of the panel's: the definition's (calls.ts answers it), or the kit's own ("_..."). */
  private answer(op: string, a: Record<string, unknown>): unknown {
    if (isCall(op) && ANSWERS[op]) return ANSWERS[op](this, a);
    if (isShell(op) && SHELL[op]) {
      checked(this, op, a); // (the system tier's of the page's: an app of Lighthouse's own asking its capability)
      return SHELL[op](this, a);
    }
    switch (op) {
      case "_hello":
        return this.hello();
      case "_ready": // its own connection open: its id, to hand it what is asked of it; its backend's word followed
        this.conn = String(a.conn || "");
        this.connected();
        // (an agent pane's is bound to no instance; a place of the screen's own -- the overlay's, the side's, the
        // corner's: its instance the home's own -- has no word of it to follow, nor a stream to hold)
        if (!this.agentPane && !(this.app.slot && this.app.slot !== "panel")) this.openBase();
        return null;
      case "_drawn": // (29.5) its page drawn as the page's theme says: its frame seen from now on
        return this.drawing.now();
      case "_pressed": // (a press on its popup's anchor leaves the popup open)
        pressedIn(this, Number(a.x ?? -1), Number(a.y ?? -1));
        this.hooks.pressed?.();
        layout.shownChanged(); // (the page in front: the focus in its frame now -- told again to who follows it)
        return null;
      case "_key":
        pageKey(a);
        return null;
      case "_visible": // the panel laid out to what its pane shows of it (visible)
        for (const [, done] of this.visibleSaid.filter(([k]) => k <= Number(a.n))) done();
        this.visibleSaid = this.visibleSaid.filter(([k]) => k > Number(a.n));
        return null;
      case "_drops": // (1.4) its panel takes drops now (lighthouse.ui.onDrop)
        this.takesDrops = !!a.on;
        this.node.classList.toggle("takes-drops", this.takesDrops);
        return null;
      case "_drag": // the pointer of its drag (ui.drag), as it moves
        return dragMove(this, a);
      case "_drag_end": // let go, or given up: where it went
        return dragEnd(this, a);
      case "_popup_hover": // a hover popup's: the pointer on its anchor, or not
        anchorHovered(this, String(a.id), !!a.on);
        return null;
      case "_popup_close":
        closeById(this, String(a.id));
        return null;
      case "_close": // a stream of the page's no longer wanted
        this.streams.get(Number(a.id))?.();
        this.streams.delete(Number(a.id));
        return null;
      default:
        throw new Error(`${op}: no such call`);
    }
  }

  /** The panel connected: what it is bound to, and what the page has now for it. */
  private hello(): unknown {
    this.ready = true;
    panelOpened(this); // (a frame of its popup page kept ready, an app that has popups)
    const w = this.where();
    return {
      protocol: PROTOCOL,
      instance: {
        app: w.app,
        label: this.app.label,
        group: w.gatherer,
        id: w.instance,
        title: this.instance.title,
        folder: this.instance.folder,
      },
      native: !!desktop() && !!this.app.capabilities?.native_view,
      spelling: !!desktop()?.spelling,
      calls: [...uiServed(this.app), ...shellServed(this.app)], // (its kit's lighthouse.has: the `ui` calls served
      // here, and the system tier's of the page's to an app of Lighthouse's own)
      selection: this.hooks.selection(),
      theme: this.themeNow(),
      actors: (this.app.capabilities?.actors || this.agentPane) && this.hooks.actors ? this.hooks.actors() : null,
      mode: this.told.mode,
      corner: this.told.corner,
      ...(this.agentPane ? { pane: this.paneNow() } : {}),
    };
  }
  /** An agent pane's pane as it is told now (ui.pane's first item). */
  private paneNow(): PaneSaid | null {
    const now = this.hooks.pane ? this.hooks.pane() : null;
    this.toldPane = JSON.stringify(now);
    return now;
  }

  // ---- MINIMIZED (protocol 1.3: the layout's rules, features/layout/mins.ts)

  /** The layout's word: minimized now (`on`), or whole; able to be (`can`), or not -- drawn so, and its panel told its
   * mode, and what the page's buttons cover of its corner. Minimized, its popup goes. */
  minimized(on: boolean, can: boolean): void {
    this.mini = on;
    this.node.classList.toggle("mini", on);
    this.node.classList.toggle("compact", on && !!this.app.compact);
    this.setParts({ min: !(on || !can || this.agentPane) });
    this.drawMini();
    if (on) closePopupOf(this, "gone");
    const mode = on ? "compact" : "whole";
    this.paneChanged(); // (an agent pane: whether it can be minimized, told with its pane)
    if (mode !== this.told.mode) this.push("mode", { value: mode });
    this.told = { ...this.told, mode };
    this.drawMore(); // (its "⋯" and the corner the page's buttons cover)
  }
  /** The height its own small form needs (ui.compact_height) -> the height it is given, clamped. */
  compact(px: number): number {
    if (this.app.slot === "corner" && this.hooks.slotHeight) return this.hooks.slotHeight(px); // (1.4: its height)
    if (!this.app.compact)
      throw new Error(`${this.app.label}'s manifest says no [panel] compact: minimized, the page shows its bar`);
    if (!Number.isFinite(px)) throw new Error("ui.compact_height: a number of pixels");
    this.compactPx = Math.round(Math.min(COMPACT.most, Math.max(COMPACT.least, px)));
    this.node.style.setProperty("--compact-h", `${this.compactPx}px`); // (placed again as it changes: place.ts)
    return this.compactPx;
  }
  /** Whole or minimized, as the panel asks (ui.set_mode), where the layout lets it be -> the mode it has now. */
  askMode(mode: string): string {
    if (mode !== "whole" && mode !== "compact") throw new Error('ui.set_mode: "whole" or "compact"');
    const on = this.hooks.setMin ? this.hooks.setMin(mode === "compact") : false;
    return on ? "compact" : "whole";
  }
  /** Its minimized form's own parts, drawn (again: its notices changed) -- the page's bar, for an app with no small form
   * of its own: its mark, its name and its notices' count, pressed to show it whole; and either way, the way back and
   * its ×, at its right. None, whole. */
  drawMini(): void {
    if (!this.mini || this.agentPane) return this.setParts({ mini: null });
    const say = this.app.compact
      ? null
      : {
          mark: this.app.mark ? `/apps/mark/${encodeURIComponent(this.app.name)}.svg` : null,
          letter: (this.app.label || this.app.name).slice(0, 1).toUpperCase(),
          name: paneName(this.app, this.instance),
          notices: this.hooks.notices?.() || 0,
        };
    const was = this.parts.getState().mini;
    if (JSON.stringify(was) !== JSON.stringify({ say })) this.setParts({ mini: { say } });
  }
  // what its parts show changed: drawn at once (what reads it next reads it drawn)
  private setParts(change: Partial<PanelState>): void {
    const was = this.parts.getState();
    if ((Object.keys(change) as (keyof PanelState)[]).every((k) => was[k] === change[k])) return;
    if (this.agentPane) return void this.parts.setState(change); // (none drawn)
    flushSync(() => this.parts.setState(change));
  }

  // ---- POPUPS (protocol 1.3: popups.ts)

  /** A popup of its own placed again, or closed: told its panel (its handle's events). */
  popupSaid(v: Record<string, unknown>): void {
    this.push("popup", { value: v });
  }
  /** A call of its popup's page answered as its own (popups.ts's THROUGH_OPENER: what acts on the page). */
  answerFor(op: string, a: Record<string, unknown>): unknown {
    if (!isCall(op) || !ANSWERS[op]) throw new Error(`${op}: no such call`);
    return ANSWERS[op](this, a);
  }

  /** The instance's word, followed on the page's own connection (the system tier's apps.watch): its name and the
   * agents attached to it, and its close. (What its backend tells its panels, and a tool its panel answers, reach the
   * panel over its own connection.) Open once that connection is, while the pane is; again a second after it ends --
   * the platform restarting -- but once the instance is closed. */
  private openBase(): void {
    if (this.base || this.gone) return;
    const open = () => {
      if (this.gone) return;
      let s;
      try {
        s = lighthouse.system.apps.watch(this.instance.gatherer, this.instance.id);
      } catch {
        setTimeout(open, 1000);
        return;
      }
      this.base = s;
      let closed = false;
      s.on((item) => {
        const value = item as { name?: unknown; attached?: unknown; closed?: unknown; elsewhere?: unknown };
        if (value.closed) {
          closed = true;
          if (value.closed !== "group") this.hooks.closed?.(); // (a group's merge: its move's)
          return;
        }
        if (typeof (item as Moved).machine === "string") this.instance = movedPane(this.instance, item as Moved); // (1.23)
        if (typeof value.name === "string") {
          this.instance = { ...this.instance, name: value.name };
          this.node.setAttribute("aria-label", paneName(this.app, this.instance));
        }
        this.attached = heard(this.parts, value); // (and, step 43 I5b-2, whether another instance running it runs)
      });
      void s.done.then(() => {
        if (this.base === s) this.base = null;
        if (!closed && !this.gone) setTimeout(() => this.openBase(), 1000);
      });
    };
    open();
  }

  /** The agents attached to it, as it was last told. */
  agents(): string[] {
    return [...this.attached];
  }

  /** A native page's still picture for its panel (the desktop app's, while something covers it), or none. */
  still(target: string, url: string | null): void {
    this.push("still", { value: { target, url } });
  }

  /** A channel a panel names, if it is one of its attached agents' (or a codex agent's thread its channel became);
   * else null. */
  attachedAs(channel: unknown): string | null {
    const ch = String(channel || "");
    if (this.attached.includes(ch)) return ch;
    const now = this.attached.find((c) => this.hooks.agentState(this.instance.gatherer, c)?.channel === ch);
    return now ? ch : null;
  }
  /** As `attachedAs`, refused if it is none. */
  mine(channel: unknown): string {
    const ch = this.attachedAs(channel);
    if (ch === null) throw new Error(`${String(channel || "")}: not an agent attached to this ${this.app.label}`);
    return ch;
  }

  /** Its agents, as the host has them now: read again and kept (the page opens the first below it) -- the host's
   * stream tells only of agents attached or detached later. */
  async refresh(): Promise<string[]> {
    const got = await groupApps(this.instance.gatherer);
    if (got) this.attached = got.attached[this.instance.id] || [];
    return [...this.attached];
  }
}
