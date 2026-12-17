// What the page answers of the system tier's calls that are the page's own (lighthouse_interface's definition, `where`
// "panel"): those an app of Lighthouse's own -- the Sidebar, Notifications, the Launcher, Monitor -- makes of the page around
// its frame, by postMessage, as a panel's `ui` calls come (calls.ts). Each checked as the platform checks every call
// (@lighthouse/protocol's `check`: the app first party, asking the call's capability, its arguments of their types), then
// answered by the feature it is of, through the page's core (core/features/): what the page shows, followed and changed
// (layout's: the new tab the Launcher draws too), what wants the reader, said (notifications'), and the page's look as
// Settings picks it (config's).
//
//   SHELL          the calls answered once
//   SHELL_STREAMS  the streams (layout.watch, notify.system, layout.new_tab): fn(pane, args, item, end) -> what stops it, the page's
//                  items sent as they come (@lighthouse/protocol's PageCalls.stream on the panel's side)
import { check, failure, SYSTEM, type LighthouseError } from "@lighthouse/protocol";
import { type Keys, type StartPlace } from "../../core/features";
import { layout } from "../layout/provide";
import { notify } from "../notify/provide";
import { shell } from "../layout/shell";
import type { AppInfo, AppPane } from "./host";

type Args = Record<string, unknown>;
type Answer = (p: AppPane, a: Args) => unknown;
/** A stream of the page's: given `item` (one to send) and `end` (it ended, failed or not) -> what stops it. */
type StreamAnswer = (
  p: AppPane,
  a: Args,
  item: (v: unknown) => void,
  end: (e: LighthouseError | null) => void,
) => () => void;

const text = (v: unknown) => String(v ?? "");
/** A place things start in, as layout.set_start gives it (step 35): {folder, group?} -- a folder's id, or null for the
 * list's top, and the group picked where it is not the folder's (a group's name, "self:" on its own); else refused. */
function placeOf(v: unknown): StartPlace {
  const p = v as { folder?: unknown; group?: unknown };
  if ((p.folder == null || Number.isInteger(p.folder)) && (p.group == null || (typeof p.group === "string" && p.group)))
    return { folder: p.folder == null ? null : Number(p.folder), ...(p.group ? { group: String(p.group) } : {}) };
  throw failure("invalid", "place: {folder, group?}");
}

export const SHELL: Record<string, Answer> = {
  /** An item shown as a click on its row shows it, by the page's tab rules (the keys held, as clicked) -- from a new
   * tab's page (the new_tab slot's app: the Launcher), in that tab, as what its page opens, an actor's box given the
   * keyboard; from another (the Sidebar's), the box in focus given it where it asks (`focus`: an actor it started) --
   * from Settings, its dialog closed first (layout/settings-page.ts). */
  "layout.show": async (p, a) => {
    if (p.app.name === "settings") await layout.closeSettings(); // (what Settings opens, out from under its dialog)
    const item = text(a.item),
      show = () => layout.showItem(text(a.group), item, (a.keys || {}) as Keys, a.view == null ? null : text(a.view));
    if (p.app.slot === "new_tab" && typeof a.tab === "string") {
      const session =
        p.app.name === "launcher" && p.app.first_party && a.session && typeof a.session === "object"
          ? (a.session as Record<string, unknown>)
          : undefined;
      if (await layout.showLaunchedActor(text(a.group), item, a.tab, a.view == null ? null : text(a.view), session))
        layout.focusBox();
    } else if (p.app.slot !== "new_tab") {
      await show();
      if (a.focus) layout.focusBox(); // (an actor just started: its box, to write to)
    } else {
      await layout.filling(show);
      if (!item.startsWith("app:") && !/^t\d+$/.test(item)) layout.focusBox(); // (an actor: its box, to go on in)
    }
    return null;
  },
  /** What is typed on the new tab's page the Launcher draws, kept with its tab (its draft). */
  "layout.set_draft": (_p, a) => {
    if (typeof a.tab === "string") {
      if (typeof a.previous !== "string") throw failure("invalid", "previous draft required");
      if (!layout.replaceNewTabDraft(a.tab, a.previous, text(a.text), a.pending === true))
        throw failure("gone", "The original New Tab draft changed or closed");
    } else layout.setNewTabDraft(text(a.text));
    return null;
  },
  /** Where this browser starts things next (a place picked or started in, a harness started on), kept by the page for
   * every start box of it: the Launcher's, the list's, the rail's. */
  "layout.set_start": (_p, a) => {
    const place = a.place == null ? undefined : placeOf(a.place);
    layout.setStart({ place, harness: a.harness == null ? undefined : text(a.harness) || undefined });
    return null;
  },
  /** An item's panes and panels closed wherever the page shows them, and out of the tabs' tasks. */
  "layout.close": async (p, a) => {
    const group = text(a.group),
      item = text(a.item);
    if (a.end_app === true && item.startsWith("app:")) {
      const id = item.slice("app:".length);
      checked(p, "apps.close", { group, id });
      await layout.endApp(group, id);
    } else await layout.closeItem(group, item);
    return null;
  },
  "layout.dock_action": async (_p, a) => {
    await layout.openDockAction(text(a.group), text(a.app), text(a.label));
    return null;
  },
  /** An item's panel's menu (an app's: where it moves, "Close panel"), opened at a point of the asking panel's frame. */
  "layout.panel_menu": (p, a) => {
    const at = p.frame.getBoundingClientRect();
    return layout.panelMenu(text(a.group), text(a.item), at.left + Number(a.x || 0), at.top + Number(a.y || 0));
  },
  /** What a change of groups (Groups', the Sidebar's list's) took, followed by the page. */
  "layout.follow": async (_p, a) => {
    const strings = (v: unknown) => (Array.isArray(v) ? v.map(text) : undefined);
    await layout.follow({
      group: a.group == null ? undefined : text(a.group),
      to: a.to == null ? undefined : text(a.to),
      actors: strings(a.actors),
      apps: strings(a.apps),
      joined: (a.joined || undefined) as Record<string, string> | undefined,
      open: Array.isArray(a.open) ? a.open.map(Number).filter(Number.isInteger) : undefined,
    });
    return null;
  },
  /** (step 34) A Lighthouse page this machine serves opened, as Settings' Lighthouses asks: in the desktop app, through it
   * (its preload's openLighthouse: the page `folder` serves, its address read there by the app); in a browser, `url` in
   * a new tab -- a page on 127.0.0.1 alone. */
  "layout.open_lighthouse": async (_p, a) => {
    const app = (window as unknown as { agApp?: { openLighthouse?: (f: string, w: string) => Promise<unknown> } })
      .agApp;
    if (app?.openLighthouse) return app.openLighthouse(text(a.folder), text(a.where));
    if (a.where !== "browser") return { opened: false, why: "this page is in a browser, not Lighthouse's desktop app" };
    const url = text(a.url);
    if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+\/?$/.test(url))
      return { opened: false, why: "not a Lighthouse page this machine serves" };
    window.open(url, "_blank", "noopener");
    return { opened: true };
  },
  /** A short note in the page, for a moment. */
  "notify.say": (_p, a) => {
    layout.paneNote(text(a.text));
    return null;
  },
  /** One of an app's notifications opened: its panel shown, handed where it said. */
  "notify.open": async (_p, a) => {
    await notify.openNotice(text(a.group), text(a.id), text(a.which));
    return null;
  },
  /** The page's look as Settings picks it (the theme, the avatar at work), each given set and kept in this browser ->
   * both as they are now. */
  "config.look": (_p, a) => shell.look(a),
  /** Whether the page may notify on the computer -- the user asked first, `ask` (a click's: a browser asks only so). */
  "notify.leave": async (_p, a) => {
    if (!("Notification" in window)) return "none";
    if (a.ask && Notification.permission === "default") await Notification.requestPermission();
    return Notification.permission;
  },
};

export const SHELL_STREAMS: Record<string, StreamAnswer> = {
  /** The new tab the Launcher draws (the new_tab slot's app), what is now first, then each time it changes. */
  "layout.new_tab": (_p, _a, item) => {
    let last = "";
    const tell = () => {
      const now = layout.newTab(),
        sig = JSON.stringify(now);
      if (sig === last) return;
      last = sig;
      item(now);
    };
    tell();
    const stops = [layout.onNewTab(tell), layout.onShown(tell)];
    return () => stops.forEach((stop) => stop());
  },
  /** What the page shows, what is now first, then each time it changes. */
  "layout.watch": (_p, _a, item) => {
    let last = "";
    const tell = () => {
      const now = layout.shown(),
        sig = JSON.stringify(now);
      if (sig === last) return;
      last = sig;
      item(now);
    };
    tell();
    return layout.onShown(tell);
  },
  /** A notification on the computer: {event: "clicked"} as the user clicks it (the page raised, as a click on one of
   * the page's own raises it), its end as it closes. Refused without the user's leave. */
  "notify.system": (_p, a, item, end) => {
    if (!("Notification" in window)) throw failure("not_found", "notify.system: no notifications here");
    if (Notification.permission !== "granted")
      throw failure("refused", "notify.system: the user has not let the platform notify on this computer");
    const n = new Notification(text(a.title), { body: text(a.text), ...(a.tag ? { tag: text(a.tag) } : {}) });
    n.onclick = () => {
      window.focus();
      (window as unknown as { agApp?: { raise?: () => void } }).agApp?.raise?.();
      item({ event: "clicked" });
    };
    n.onclose = () => end(null);
    return () => n.close();
  },
};

/** The calls of the page's own an app of `app`'s may make here, as the page's hello tells its kit (lighthouse.has): those
 * of the system tier it answers, to an app of Lighthouse's own asking their capability. */
export function shellServed(app: AppInfo): string[] {
  if (!app.first_party) return [];
  const caps = (app.capabilities || {}) as unknown as Record<string, unknown>;
  return Object.keys({ ...SHELL, ...SHELL_STREAMS }).filter((n) => !!caps[SYSTEM[n]?.capability || ""]);
}

/** Refused (by its kind) unless pane `p`'s app may make `op` with `a`, as the platform checks every call: one check. */
export function checked(p: AppPane, op: string, a: Args): void {
  const m = { name: p.app.name, label: p.app.label, capabilities: p.app.capabilities as unknown as Args };
  check(m, op, a, p.agents(), "panel", !!p.app.first_party);
}

/** Whether `op` is one of the system tier's of the page's this page answers. */
export const isShell = (op: string): boolean => op in SHELL || op in SHELL_STREAMS;

/** A stream of the page's that panel `p` opened (`id`): checked, then each item sent (`send`) as it comes until it ends
 * -- the page's side ending it says so, refused or failed by its kind -- or it is stopped through `streams` (the
 * panel's `_close`, or its pane gone). */
export function openStream(
  p: AppPane,
  streams: Map<number, () => void>,
  id: number,
  op: string,
  a: Args,
  send: (m: Args) => void,
): void {
  let over = false;
  const end = (e: Error | null) => {
    if (over) return;
    over = true;
    streams.delete(id);
    send({ end: true, ...(e ? { error: e.message, kind: (e as { kind?: string }).kind || "refused" } : {}) });
  };
  try {
    const fn = SHELL_STREAMS[op];
    if (!fn) throw Object.assign(new Error(`${op}: no stream of the page's`), { kind: "not_found" });
    checked(p, op, a);
    const stop = fn(p, a, (v) => !over && send({ item: v }), end);
    if (over) stop();
    else
      streams.set(id, () => {
        over = true;
        stop();
      });
  } catch (e) {
    end(e as Error);
  }
}
