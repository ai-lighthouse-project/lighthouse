// EACH AGENT PANE, CHAT'S PANEL: the pane's view drawn by the app whose manifest's [panel] slot is "agent" (apps/chat:
// Lighthouse's first party Chat) in a frame of its own, in place of the page's own drawing of it. The pane stays the
// layout's item -- its actor (`group\0channel`), in its task, its tab, its arrangement, its view kept -- and the frame is
// the pane's: one for each pane (the page's own one too, which shows the actor the list picks: the frame told it, not
// made anew), bound to no instance of the app's, told by the page which agent it shows and how (host.ts's AppPane:
// ui.pane), minimized by the layout's rules as any panel is (its own small form: ui.mode, ui.compact_height). What the
// panel asks of the page -- its pane closed, minimized, its view picked, a link opened, the keyboard -- comes back here.
// With no such app found (its panel not built: found broken), or in a snapshot (no server: no app), the page says so in
// the pane (features/layout/main-view.ts).
import { CHAT_VIEW_KEY } from "./show";
import { key } from "../../core/model/keys";
import { coveringLaunch, revealLaunch } from "./new-tab";
import * as prefs from "../../core/prefs";
import { layoutState, setLayoutState, useLayout } from "../../core/store/layout";
import { appsSelection } from "./app-panels";
import { frameHooks } from "./app-hooks";
import { gathererNamed, frames, renderAgents, snap } from "./common";
import { NARROW } from "./heads";
import { allPanes, focusedPane, focusPane, paneKey } from "./open";
import { linkClicked } from "./pane-links";
import { pressedAway } from "./popups";
import { carried, moveMenu } from "./moves";
import { canMinimize, chatMin, setChatMin, topShown } from "./top";
import { ownOf } from "./agent-own";
import { IN_SIGHT } from "./place";
import { closeHerePane, closePane, savePanes } from "./render";
import { closeItem } from "./items";
import { canCloseAgent, closeAgent } from "./lifecycle";
import type { AppFrame, AppManifest, Instance, Pane } from "./types";
import * as H from "./home";
import * as appHost from "../apps/host";
import { newPanel } from "./common";

/** The app that draws every agent's pane: the one in the agent slot (Chat), if the host found it whole. */
export const agentApp = (): AppManifest | null => {
  const app = appHost.inSlot("agent");
  return app && !app.failed ? app : null;
};
/** Whether the agent panes are Chat's panels. */
const framed = (): boolean => !snap() && !!agentApp();

const chatFrames = new Map<Pane, AppFrame>();

// A pane SHOWN AGAIN with another actor: its frame, out of sight (display: none) while the tab showed something else --
// a new tab's page -- keeps the last picture it drew; shown again, it would show it, the actor it drew before, until its
// panel has had the page's word of the new one (ui.pane, told as it is shown) and drawn it: a frame of another
// conversation in the pane. So a pane in sight again whose actor is not the one its panel last drew in sight has its
// frame drawn unseen (opacity 0: it still draws, still takes the keyboard), its box the frame's own background meanwhile
// (an empty Chat, not the work area's darker one), for HOLD_FRAMES of the page's frames, HOLD_MS at most. Shown again
// with the same actor, its picture is that actor's: shown at once.
/** How many of the page's frames a frame shown again with another actor is held unseen. */
const HOLD_FRAMES = 3;
/** The longest it is held, the page's frames slow or none (its tab out of sight). */
const HOLD_MS = 150;
/** The actor each pane's panel was last told while its pane was in sight (paneKey's; "" none). */
const drewInSight = new WeakMap<Pane, string>();
/** Each pane's hold, while one is on: what ends it. */
const holds = new WeakMap<Pane, () => void>();
/** Pane `p` in sight again (place.ts's IN_SIGHT): its frame held unseen a moment if it last drew another actor. */
function inSightAgain(p: Pane): void {
  const panel = chatFrames.get(p),
    was = drewInSight.get(p),
    now = paneKey(p) || "";
  if (!panel || was === undefined || was === now) return;
  drewInSight.set(p, now);
  holds.get(p)?.();
  if (coveringLaunch(now)) return;
  const f = panel.frame.style,
    box = panel.frame.parentElement?.style;
  let frames = HOLD_FRAMES,
    raf = 0;
  const end = () => {
    cancelAnimationFrame(raf);
    clearTimeout(cap);
    if (holds.get(p) === end) holds.delete(p);
    f.removeProperty("opacity");
    box?.removeProperty("background-color");
  };
  const cap = setTimeout(end, HOLD_MS);
  const tick = () => {
    if (--frames > 0) raf = requestAnimationFrame(tick);
    else end();
  };
  holds.set(p, end);
  box?.setProperty("background-color", getComputedStyle(panel.frame).backgroundColor);
  f.setProperty("opacity", "0");
  raf = requestAnimationFrame(tick);
}

/** The apps of the task pane `p`'s actor is in (what contributes to its pane's menu says of them: `attached`, as the
 * list's actor.row). */
function appsOf(p: Pane): string[] {
  const g = p.g ? gathererNamed(p.g) : null,
    a = g && p.c ? H.actorOf(g, p.c) : null;
  const t = g && a ? H.taskOf(a) : null;
  return g && t !== null ? [...new Set(H.taskApps(g, t).map((o) => o.app.name))].sort() : [];
}
/** What an agent pane's panel is told of its pane (ui.pane's item): with what its agent is made of and given (`own`:
 * agent-own.ts, Details' agent section's, step 25.4). */
const paneSaid = (p: Pane) => ({
  group: p.g || null,
  channel: p.c || null,
  view: p.view || null,
  minimizable: canMinimize(p),
  closeable: canCloseAgent(p.g, p.c),
  alone: p === frames.here && !frames.others.length,
  focused: focusedPane() === p,
  top: topShown(),
  apps: appsOf(p),
  narrow: NARROW.matches,
  own: ownOf(p.g || null, p.c || null),
});

/** The actors whose turn a pane's Chat saw opened before ag stored it (ui.set_opened: its harness has the message),
 * by their keys -- the store's `opened`, by each pane's id: the list shows them running meanwhile, as it did from the
 * page's own pane. */
const opened = () => layoutState().opened;
/** Whether a pane shows actor `k` (its key) with a turn its harness opened that ag has not stored yet. */
export const openedActor = (k: string): boolean =>
  Object.entries(opened()).some(([id, at]) => at === k && allPanes().some((p) => p.id === id && paneKey(p) === k));
/** The keys of every actor openedActor says so of. */
export const openedKeys = (): string[] => [...new Set(Object.values(opened()))].filter(openedActor);
/** Pane `id`'s actor whose turn its Chat saw opened (none: it has none). */
function setOpened(id: string, k: string | null): void {
  if ((opened()[id] ?? null) === k) return;
  const now = { ...opened() };
  if (k) now[id] = k;
  else delete now[id];
  setLayoutState({ opened: now });
}

/** Its pane closed, as its × did: the page's own (its actor out of sight, the next pane's moved in), or one beside it. */
function closeOf(p: Pane): void {
  if (p.g && p.c) void closeItem(p.g, p.c);
  else if (p === frames.here) void closeHerePane();
  else closePane(p);
}

/** Pane `p`'s panel: made the first time (its frame in the pane, over its own parts: the frame host's, kept there), and
 * kept with the pane. */
function frameOf(p: Pane): AppFrame | null {
  const had = chatFrames.get(p);
  if (had) return had;
  const app = agentApp();
  if (!app) return null;
  const instance = { id: "", app: app.name, gatherer: "", folder: null, title: "", data: {}, name: "" } as Instance;
  const base = frameHooks();
  p.node.classList.add("framed");
  const panel = newPanel(
    app,
    instance,
    {
      ...base,
      close: () => closeOf(p),
      end: async (channel) => {
        if (p.g && p.c === channel && p.node.checkVisibility()) await closeAgent(p.g, channel);
      },
      openLink: (href) => {
        // (a href with no scheme from Chat: a file's path, relative, its folder not known there -- links.ts in its frame)
        const path = !/^[a-z][a-z0-9+.-]*:|^\/\//i.test(href.trim());
        if (linkClicked(href, null, path, p)) return;
        window.open(href, "_blank", "noopener"); // a web page no app here takes: a tab of its own
      },
      selection: () => appsSelection(),
      pressed: () => {
        focusPane(p);
        pressedAway();
      },
      setMin: (on: boolean) => {
        setChatMin(p, on);
        return chatMin(p);
      },
      pane: () => paneSaid(p),
      paneReady: (group, channel) => {
        if (p === frames.here && p.g === group && p.c === channel) revealLaunch(key(group, channel));
      },
      setOpened: (on: boolean) => {
        const k = paneKey(p),
          before = opened()[p.id] === k;
        setOpened(p.id, on && k ? k : null);
        if (before !== p.id in opened()) renderAgents(); // (the list's mark of it)
      },
      setView: (view: string) => {
        p.view = view; // (the store's: the page's own pane's view, or its entry's beside)
        if (p === frames.here) prefs.setText(CHAT_VIEW_KEY, view);
        else savePanes();
        chatFrames.get(p)?.paneChanged(); // (told back: its pick the page's now)
      },
      // moved by its head, or its files bar's grip (in its frame), as a panel's head moves one (moves.ts)
      move: (what: string, x: number, y: number, alt: boolean) => {
        if (what === "menu") return moveMenu(p.node, x, y);
        return carried(p.node, what, x, y, alt);
      },
      appsSaid: () =>
        (appHost.found() as AppManifest[]).map((a) => ({
          name: a.name,
          label: a.label,
          mark: a.mark ? `${location.origin}/apps/mark/${encodeURIComponent(a.name)}.svg` : null,
          asked: (a as { asked?: unknown }).asked || null,
          messages: (a as { messages?: unknown }).messages || null, // (1.10) its [[messages]]: Chat's notices of them
        })),
    },
    p.node,
  );
  panel.frame.addEventListener("focus", frameFocused);
  p.node.addEventListener(IN_SIGHT, () => inSightAgain(p));
  chatFrames.set(p, panel);
  // the layout's word as it is now: a pane placed minimized before its panel was made -- the page loaded again, the
  // apps found after the layout's first placing -- was told to no panel then, and the layout tells only of changes
  panel.minimized(chatMin(p), canMinimize(p));
  return panel;
}

/** A press in a pane's panel gives its frame the focus as it comes -- the page's own events: the frame's focus, the
 * page's blur -- and the pane is put in focus then, not once the panel's word of the press has crossed (`pressed`). */
function frameFocused(): void {
  const at = document.activeElement;
  for (const [p, panel] of chatFrames)
    if (panel.frame === at && focusedPane() !== p && allPanes().includes(p)) return focusPane(p);
}
window.addEventListener("blur", frameFocused);

/** Pane `p` drawn by its panel, if the agent panes are Chat's: its frame made if it has none, and told the pane as it
 * is now -> whether it was (the page draws nothing of its own in it then). */
export function framedPane(p: Pane): boolean {
  if (!framed()) return false;
  const panel = frameOf(p);
  if (!panel) return false;
  panel.paneChanged();
  if (!p.node.classList.contains("lay-away")) drewInSight.set(p, paneKey(p) || ""); // (in sight: what it draws now)
  return true;
}
/** Pane `p` minimized or whole again, as the layout says: its panel told (its mode; whether it can be). */
export function framedMin(p: Pane): void {
  const panel = chatFrames.get(p);
  if (panel) panel.minimized(chatMin(p), canMinimize(p));
}
/** The panes' panels told what changed of them (the pane in focus, another pane beside one). */
export function framesChanged(): void {
  for (const [p, panel] of chatFrames) {
    if (!allPanes().includes(p)) continue;
    panel.paneChanged();
  }
}
// the page at a phone's width or not: each pane's panel told (its own narrow layout, as the page's pane had)
NARROW.addEventListener("change", () => framesChanged());

/** A pane gone: its panel with it. */
export function frameGone(p: Pane): void {
  const panel = chatFrames.get(p);
  if (p.id in opened()) {
    setOpened(p.id, null);
    renderAgents();
  }
  if (!panel) return;
  holds.get(p)?.();
  chatFrames.delete(p);
  panel.destroy(); // (its element out of the pane)
}
/** The panes' panels told the home changed: the actors (every group's: whom a message between actors names), and each
 * its pane where what it says of it changed with them (its agent's own: an executor moved, an app given). */
export function framesActors(): void {
  for (const panel of chatFrames.values()) {
    panel.actorsChanged();
    panel.paneChanged();
  }
}
/** The pane `p`'s panel's frame given the keyboard (its message box, inside, takes it): what focusing its box was. */
export function focusFramed(p: Pane): boolean {
  const panel = chatFrames.get(p);
  if (!panel) return false;
  panel.frame.focus();
  return true;
}
/** The message box of pane `p` focused: its panel's frame given the keys (the box inside takes them). */
export function focusBoxOf(p: Pane | null): void {
  if (p) focusFramed(p);
}

// The page's own pane aimed at another actor (the list's pick: the page's selection): its panel told in the task that
// picked it -- not with the page's draw, a frame later, which its panel's own draw would come a frame after -- once
// that task's own changes are made (a pane opened beside it by the same click: told it is no longer alone with it, not
// after it has drawn the actor alone, its head then growing under the conversation).
useLayout.subscribe((now, was) => {
  if (now.selected === was.selected) return;
  queueMicrotask(() => {
    const p = frames.here,
      panel = p && chatFrames.get(p);
    if (panel) panel.paneChanged();
  });
});
