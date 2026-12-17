// What the page answers of a panel's calls (the panel kit: frontend/packages/kit/src/lighthouse.js), by the definition's
// names (@lighthouse/protocol's CALLS, from lighthouse_interface's definition). Most of a panel's calls go over its own
// connection to the platform (api/panel_socket.py), served as its backend's are: every call whose `where` is "both",
// and ui.on_message (ON_SOCKET). The page answers the rest of `ui` -- what acts on the page in front of the user --
// each once (`ANSWERS`), with the page's hooks (the list's actors, the panes, the desktop app's native pages). The kit
// answers `KIT_ANSWERS` itself, from what the page pushes it (the theme, the agent in focus, the group's actors).
// calls.test.ts checks every `ui` call is answered one way.
import { CALLS, SYSTEM } from "@lighthouse/protocol";
import type { AppInfo, AppPane } from "./host";
import { dragStart } from "./drag";
import { desktop, laidOut, nativePanes, nativeSoon, stillDrawn, type NativePlace } from "./native";
import { openPopup } from "./popups";

type Args = Record<string, unknown>;
type Answer = (p: AppPane, a: Args) => unknown;

/** What each capability lets an app do, as a refusal says it lacks it. */
const LACKS: Record<string, string> = {
  message_actors: "may not message the agents",
  native_view: "shows no native page",
};

/** Refused unless the app's manifest asks `capability`, as lighthouse_interface's capabilities.py words it: the page's own
 * `ui` calls' check. The rest of a panel's calls are checked at the server, over the panel's connection, by the one
 * check of every app call (application_layer/server/apps/capabilities.py's `check`, side "panel"). */
export function need(app: AppInfo, capability: string): void {
  const caps = (app.capabilities || {}) as unknown as Record<string, unknown>;
  if (!caps[capability]) throw new Error(`${app.label} ${LACKS[capability] || `may not use ${capability}`}`);
}

const text = (v: unknown) => String(v ?? "");
export const ANSWERS: Record<string, Answer> = {
  "ui.focus": (p, a) => {
    p.hooks.focusAgent(p.instance.gatherer, p.mine(a.channel));
    return null;
  },
  "ui.show": async (p, a) => {
    need(p.app, "message_actors");
    const g = p.instance.gatherer;
    if (!p.hooks.agentState(g, text(a.channel))) throw new Error(`${text(a.channel)}: not an agent of ${g}`);
    await p.hooks.showActor?.(g, text(a.channel));
    return null;
  },
  "ui.intent": (p, a) => p.hooks.intent(text(a.kind), (a.data || {}) as Args, p).then(() => null),
  "ui.link": (p, a) => {
    if (!p.hooks.openLink) throw new Error("links to apps open only in the platform's own page");
    return Promise.resolve(p.hooks.openLink(text(a.href), p)).then(() => null);
  },
  "ui.native_place": (p, a) => {
    need(p.app, "native_view");
    if (!desktop()) throw new Error(`${p.app.label} shows no native page here: only in the desktop app`);
    const place = a.place as NativePlace | null;
    p.native = place && typeof place.target === "string" ? place : null;
    p.nativeFor = laidOut(p.frame);
    if (p.native) nativePanes.add(p);
    else nativePanes.delete(p);
    nativeSoon();
    return null;
  },
  "ui.native_release": (p) => {
    need(p.app, "native_view");
    desktop()?.focusPlatform?.();
    p.frame.focus();
    return null;
  },
  /** A native page's still picture drawn in the panel (ui.native_stills brought it): the desktop app hides the page. */
  "ui.native_drawn": (p, a) => {
    need(p.app, "native_view");
    stillDrawn(text(a.target));
    return null;
  },
  /** The keyboard, asked for by the panel: its frame focused (a frame's own script can't take focus from the page in
   * every browser: Firefox's). */
  "ui.request_focus": (p) => {
    p.frame.focus();
    return null;
  },
  "ui.spelling_check": (_p, a) => {
    const d = desktop();
    return d?.spelling ? d.spelling(text(a.word)) : null;
  },
  "ui.spelling_learn": (_p, a) => {
    const d = desktop();
    if (!d?.learn) throw new Error("spelling: only in the desktop app");
    if (!navigator.userActivation?.isActive) throw new Error("spelling: a word is learnt only as the user clicks");
    d.learn(text(a.word));
    return null;
  },
  "ui.close": async (p, a) => {
    if (typeof a.channel === "string") {
      if (!p.app.first_party || !p.agentPane || !p.hooks.end)
        throw new Error("This panel cannot close an agent session");
      await p.hooks.end(a.channel);
    } else p.hooks.close();
    return null;
  },
  // 1.3: the panel minimized, as an actor's pane is (host.ts's `minimized`); its popups (popups.ts)
  "ui.compact_height": (p, a) => p.compact(Number(a.px)),
  "ui.set_mode": (p, a) => p.askMode(text(a.mode)),
  "ui.popup": (p, a) => openPopup(p, a),
  // the system tier's, an agent pane's alone (its app's manifest's [panel] slot "agent"): the view picked in it
  "ui.set_view": (p, a) => {
    if (!p.agentPane || !p.hooks.setView) throw new Error(`${p.app.label} draws no agent's pane`);
    p.hooks.setView(text(a.view));
    return null;
  },
  "ui.pane_ready": (p, a) => {
    if (!p.agentPane || !p.hooks.paneReady) throw new Error(`${p.app.label} draws no agent's pane`);
    p.hooks.paneReady(text(a.group), text(a.channel));
    return null;
  },
  "ui.set_opened": (p, a) => {
    if (!p.agentPane || !p.hooks.setOpened) throw new Error(`${p.app.label} draws no agent's pane`);
    p.hooks.setOpened(a.opened === true);
    return null;
  },
  "ui.move": (p, a) => {
    if (!p.agentPane || !p.hooks.move) throw new Error(`${p.app.label} draws no agent's pane`);
    const r = p.frame.getBoundingClientRect(); // (its x, y the panel's: the page's own, the frame's place added)
    return p.hooks.move(text(a.what), r.left + (Number(a.x) || 0), r.top + (Number(a.y) || 0), a.alt === true);
  },
  // 1.4: a drag out of the panel (drag.ts), its pointer then the kit's to hand on (`_drag`, `_drag_end`)
  "ui.drag": (p, a) => dragStart(p, a),
};

/** The streams the page answers: their first answer (a popup's id and port), their items pushed to the kit after,
 * which makes its own handle of them (lighthouse.js's "Popups"). */
export const PUSHED = new Set(["ui.popup"]);
/** The calls the kit answers itself, from what the page pushes it (the actors: to an app asking `actors` alone; the
 * panel's mode, 1.3). */
export const KIT_ANSWERS = new Set([
  "ui.selection",
  "ui.theme",
  "ui.actors",
  "ui.native_stills",
  "ui.mode",
  // the system tier's, an agent pane's: its pane and every group's actors, pushed as they change
  "ui.pane",
  "ui.all_actors",
]);
/** The system tier's `ui` calls: an agent pane's (the page answers them, or its kit from what the page pushes). */
export const SYSTEM_UI = Object.keys(SYSTEM).filter((n) => n.startsWith("ui.") && SYSTEM[n].where === "panel");
/** The panel's calls that go over its own connection, not to the page: every one for both sides, and ui.on_message. */
export const ON_SOCKET = new Set([
  ...Object.entries(CALLS)
    .filter(([, c]) => c.where === "both")
    .map(([n]) => n),
  "ui.on_message",
]);

/** The `ui` calls a panel of `app` is served here, as the page's hello tells its kit (lighthouse.has): each the page or
 * the kit answers -- the native views only in the desktop app, to an app asking `native_view`; spelling only where the
 * desktop app has it; a small form's height to an app whose manifest's [panel] says compact, popups to one that names
 * some -- and ui.on_message, over the panel's own connection. */
export function uiServed(app: AppInfo): string[] {
  const d = desktop();
  const native = !!d && !!app.capabilities?.native_view;
  const only: Record<string, boolean> = {
    "ui.compact_height": !!app.compact || app.slot === "corner", // (1.4: the corner's app, its height)
    "ui.popup": !!app.popups?.length,
  };
  return [
    ...Object.keys(CALLS).filter(
      (n) =>
        n.startsWith("ui.") &&
        (n in only
          ? only[n]
          : n.startsWith("ui.native_")
            ? native
            : n.startsWith("ui.spelling_")
              ? !!d?.spelling
              : true),
    ),
    ...(app.slot === "agent" ? SYSTEM_UI : []), // (an agent pane's: the system tier's own)
  ];
}

/** A call the page answers: one of the definition's `ui` calls -- or the system tier's, an agent pane's -- neither the
 * kit's own nor over the panel's connection. */
export const isCall = (op: string): boolean =>
  (op in CALLS || SYSTEM_UI.includes(op)) && op.startsWith("ui.") && !KIT_ANSWERS.has(op) && !ON_SOCKET.has(op);
