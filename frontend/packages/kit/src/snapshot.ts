// A PANEL IN A SNAPSHOT (`@lighthouse/kit/snapshot`): a page that stands alone, its data inside it (`lighthouse --out`),
// has no server -- no app's origin to load a panel from, no panel kit served, no connection. A first party app's panel
// built for one (the Sidebar's snapshot build) runs in a frame the snapshot's page makes of it (srcdoc: the page's own
// origin) and connects to the kit's fake lighthouse (testing.ts's FakeLighthouse: the same calls, checked as the platform
// checks them), fed what the page around it hands it: the snapshot's home, and its answers to what a panel's kit asks
// of the page -- every call whose `where` is "panel" (ui.*, layout.*, notify.say, ...), its streams too -- through the
// page's SnapshotHost (on its window). What would go over the panel's connection is answered as a snapshot has it: the
// home (home.watch: the snapshot's, whole, once), no apps found, nothing else -- a snapshot writes nothing. A popup's
// page (ui.popup) is the same build in another frame the page makes, kept loaded and waiting till the page opens it (so
// one opens at once, as a live page's): its `lighthouse.popup` the page's port to its opener.
import { CALLS, SYSTEM } from "@lighthouse/protocol";
import type { LighthouseFirstParty } from "../lighthouse-system";
import { FakeLighthouse, type FakeStream } from "./testing";

type Args = Record<string, unknown>;

/** What the page tells of a popup it placed: placed (again) on a side, its size; closed, and why. */
export interface SnapshotPopupEvents {
  placed(v: { side: string; w: number; h: number }): void;
  closed(why: string): void;
}

/** What the snapshot's page answers its panels' frames (on its window, as `LIGHTHOUSE_SNAPSHOT_HOST`), each call given the
 * frame's own window. */
export interface SnapshotHost {
  /** The snapshot's data: its home, the avatars' pictures. */
  readonly snapshot: { home: unknown; avatars?: Record<string, string> } & Record<string, unknown>;
  /** What the page's own buttons cover at its panels' top right, in px (their --ag-corner); none said: a panel's × alone
   * (40px). */
  readonly corner?: number;
  /** This frame a popup's (kept loaded and waiting, then opened): once the page opens it, its name and its end of the
   * port to the panel that opened it; null, a panel's frame. */
  popupOf(w: Window): Promise<{ name: string; port: MessagePort }> | null;
  /** A stream of the page's (layout.watch, ui.theme, ui.mode, ...): fn(item) with what is now, then each change. */
  follow(call: string, args: Args, w: Window, fn: (item: unknown) => void): void;
  /** A call of the page's (layout.show, ui.set_mode, ui.request_focus, notify.say, ...): its answer. */
  call(call: string, args: Args, w: Window): unknown;
  /** ui.popup: one placed as the panel asked -> its id, the side it is on, and the panel's end of its port. */
  popup(args: Args, w: Window, events: SnapshotPopupEvents): Promise<{ id: string; side: string; port: MessagePort }>;
  /** A popup of the panel's closed by it (its handle's close()). */
  closePopup(id: string, w: Window): void;
  /** A popup's page's height, as it changes. */
  sized(w: Window, h: number): void;
  /** A press in a frame, in its own coordinates (what floats over the page, closed by a press away from it). */
  pressed(w: Window, x: number, y: number): void;
  /** A key pressed in a frame that the page takes (Esc). */
  key(w: Window, key: { key: string; code: string; meta: boolean; ctrl: boolean; shift: boolean; alt: boolean }): void;
}

/** The lighthouse handle of a popup the page placed (the kit's: lighthouse.js's ui.popup). */
function popupHandle(name: string, host: SnapshotHost, args: Args) {
  const msgs = new Set<(m: unknown) => void>(),
    early: unknown[] = [],
    placed = new Set<(v: unknown) => void>(),
    shut = new Set<(why: string) => void>();
  let side = String(args.place || "below"),
    closed = false,
    id = "",
    port: MessagePort | null = null,
    settle: (why: string) => void = () => {};
  const done = new Promise<string>((resolve) => (settle = resolve));
  const handle = {
    get name() {
      return name;
    },
    get side() {
      return side;
    },
    get closed() {
      return closed;
    },
    get done() {
      return done;
    },
    post(m: unknown) {
      if (!closed) port?.postMessage(m);
    },
    onMessage(fn: (m: unknown) => void) {
      msgs.add(fn);
      for (const m of early.splice(0)) fn(m);
      return handle;
    },
    onPlace(fn: (v: unknown) => void) {
      placed.add(fn);
      return handle;
    },
    onClose(fn: (why: string) => void) {
      shut.add(fn);
      return handle;
    },
    close() {
      if (!closed && id) host.closePopup(id, window);
    },
  };
  return host
    .popup(args, window, {
      placed: (v) => {
        side = v.side || side;
        for (const fn of [...placed]) fn(v);
      },
      closed: (why) => {
        if (closed) return;
        closed = true;
        port?.close();
        settle(why);
        for (const fn of [...shut]) fn(why);
      },
    })
    .then((got) => {
      id = got.id;
      side = got.side || side;
      port = got.port;
      port.onmessage = (ev) => {
        if (!msgs.size) early.push(ev.data);
        else for (const fn of [...msgs]) fn(ev.data);
      };
      return handle;
    });
}

/** A panel's frame in a snapshot: whether it is a popup's, and what its `Lighthouse.connect()` resolves with -- the kit's
 * fake, answered as the page around it says (`host`); in a popup's frame, once the page opens it, with its `popup` the
 * page's port to its opener. */
export function snapshotConnect(
  host: SnapshotHost,
  app: { name: string; label: string },
): { popup: boolean; connect: () => Promise<LighthouseFirstParty> } {
  const answers: Record<string, unknown> = {
    "home.watch": (_a: Args, s: FakeStream) => s.push({ home: host.snapshot.home, v: 0 }),
    "apps.list": { apps: [] },
    "ui.popup": (a: Args) => popupHandle(String(a.name || ""), host, a),
  };
  // the page's own calls -- what a panel's kit asks of the page around its frame, by postMessage -- the host's
  for (const [name, def] of [...Object.entries(CALLS), ...Object.entries(SYSTEM)]) {
    if (def.where !== "panel" || name in answers) continue;
    answers[name] = def.stream
      ? (a: Args, s: FakeStream) => host.follow(name, a, window, (v) => s.push(v))
      : (a: Args) => host.call(name, a, window);
  }
  const fake = new FakeLighthouse({
    manifest: null, // (every call made, its arguments checked by the definition)
    firstParty: true,
    instance: { app: app.name, label: app.label, group: "", id: "snapshot", title: app.label },
    origin: location.origin,
    answers,
  });
  const opened = host.popupOf(window);
  // what the page's buttons cover at a panel's top right, as the kit says it (page.js's --ag-corner)
  document.documentElement.style.setProperty("--ag-corner", `${opened ? 0 : (host.corner ?? 40)}px`);
  // what a frame's kit tells the page by itself: a press in it, Esc and the page's keys, a popup's page's height
  addEventListener("pointerdown", (ev) => host.pressed(window, ev.clientX, ev.clientY), true);
  addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || ev.defaultPrevented) return;
    host.key(window, {
      key: ev.key,
      code: ev.code,
      meta: ev.metaKey,
      ctrl: ev.ctrlKey,
      shift: ev.shiftKey,
      alt: ev.altKey,
    });
  });
  if (!opened) return { popup: false, connect: () => Promise.resolve(fake.lighthouse) };
  let told = -1;
  const sized = () => {
    const b = document.body;
    if (!b) return;
    const cs = getComputedStyle(b);
    const h = Math.ceil(
      b.getBoundingClientRect().height + (parseFloat(cs.marginTop) || 0) + (parseFloat(cs.marginBottom) || 0),
    );
    if (h === told) return;
    told = h;
    host.sized(window, h);
  };
  const watch = () =>
    typeof ResizeObserver === "undefined" ? sized() : new ResizeObserver(sized).observe(document.body);
  if (document.body) watch();
  else addEventListener("DOMContentLoaded", watch, { once: true });
  const connecting = opened.then((self) => {
    const end = self.port,
      fns = new Set<(m: unknown) => void>(),
      early: unknown[] = [];
    end.onmessage = (ev) => {
      if (!fns.size) early.push(ev.data);
      else for (const fn of [...fns]) fn(ev.data);
    };
    const popup = Object.freeze({
      name: self.name,
      post: (m: unknown) => end.postMessage(m),
      onMessage(fn: (m: unknown) => void) {
        fns.add(fn);
        for (const m of early.splice(0)) fn(m);
        return popup;
      },
      close: () => host.call("_popup_close", {}, window),
    });
    return Object.freeze({ ...fake.lighthouse, popup }) as unknown as LighthouseFirstParty;
  });
  return { popup: true, connect: () => connecting };
}
