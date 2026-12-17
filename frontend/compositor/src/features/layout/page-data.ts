// ------------------------------------------------------------------ data
// The page's data and its draws: the home (as the page follows it: stream.ts; read now where the page can't wait for
// the follow's next, or a snapshot's); and the page drawn from
// it -- the parts of it that read the home (the top bar's counts, the work area's blocks, the tabs' marks: the layout's
// home-drawn.ts) and each pane (its panel told what it shows: Chat's draws the rest), only where what each draws from
// changed (render), and the page's state said in the settings panel (setLive). What it draws is the features' (./link.ts).
import { lighthouse } from "../../core/features";
import { SNAPSHOT, state } from "../../core/page/state";
import { appWindowHere } from "../../core/page/window";
import { useChrome } from "../../core/store/chrome";
import { layoutState } from "../../core/store/layout";
import { clock } from "@lighthouse/ui/format";
import { signature } from "../../core/page/dom";
import type { PageActor, PageHome, PageSession, Pane } from "../../core/page/types";
import { startLook } from "./page-look";
import { drawPane } from "./main-view";
import { allPanes, paneSel } from "./pane-view";
import { home as homeCalls, layout } from "./provide";
import { workPlacer } from "./work-area";

// A create reply can arrive ahead of the workspace stream, including its first snapshot.
const launched = new Map<string, PageActor[]>();

function withLaunchedActors(home: PageHome): PageHome {
  if (!launched.size) return home;
  const groups = home.gatherers.slice();
  for (const [name, actors] of launched) {
    const at = groups.findIndex((g) => g.name === name);
    const group = groups[at] ?? {
      name,
      agents: [],
      policy: null,
      last: null,
      ...(name.startsWith("self:") ? { alone: true } : {}),
    };
    const missing = actors.filter((a) => !group.agents.some((real) => real !== a && real.channel === a.channel));
    if (!missing.length) {
      launched.delete(name);
      continue;
    }
    launched.set(name, missing);
    const next = { ...group, agents: [...missing.filter((a) => !group.agents.includes(a)), ...group.agents] };
    if (at === -1) groups.unshift(next);
    else groups[at] = next;
  }
  return { ...home, gatherers: groups };
}

/** Make the created session available to the layout before the full workspace has caught up. */
export function addLaunchedActor(group: string, session: Record<string, unknown>): void {
  const actor = {
    channel: String(session.session_id),
    session: session as unknown as PageSession,
    cwd: session.cwd,
    status: "idle",
  } as PageActor;
  launched.set(group, [...(launched.get(group) ?? []), actor]);
  state.home = withLaunchedActors(state.home ?? ({ gatherers: [], now: Date.now() / 1000 } as unknown as PageHome));
}

/** The home taken. */
export function took(home: PageHome): void {
  home = withLaunchedActors(home);
  homeCalls.takeHome(home);
  layout.enterSkipped();
}
/** The home read now (the system tier's home.read: one made a moment ago, which the follow has not brought yet), and
 * taken; a snapshot's, its own. */
export async function loadHome(): Promise<void> {
  took(SNAPSHOT ? SNAPSHOT.home : ((await lighthouse.system.home.read()) as unknown as PageHome));
}
/** What the home's parts were last drawn from (`drawn.agents`, the layout's home-drawn.ts keeps it), so a home that
 * brings them nothing new draws nothing. Not the clock. */
export const drawn: { agents: string | null } = { agents: null };
export const listSignature = (): string => {
  const h = state.home as PageHome;
  return signature([h.gatherers, h.hook_servers, h.saved, h.nodes, h.items, h.seen, h.harnesses, layout.paneSig()]);
};
/** The home and the page's own pane's actor loaded again, and drawn (`userAction`: dimmed while it loads, and drawn
 * whole). */
export async function refresh(userAction = false): Promise<void> {
  const main = document.getElementById("main") as HTMLElement;
  if (userAction) main.classList.add("stale"); // dimmed only while what the reader asked for loads
  try {
    await loadHome();
    shown(userAction);
  } catch (err) {
    setLive(`Not updated: ${(err as Error).message}`);
  } finally {
    main.classList.remove("stale");
  }
}
/** The page's first home (the follow's, stream.ts) taken and drawn whole. */
export function firstHome(home: PageHome): void {
  took(home);
  shown(true);
  document.getElementById("main")?.classList.remove("stale");
}
/** The home taken drawn: what the page kept restored, the first actor shown if none is, its tab as it was left. */
function shown(userAction: boolean): void {
  const home = state.home as PageHome;
  const blank = workPlacer?.tabs.showsExplicitBlank();
  if (!layoutState().checked && !blank) layout.restorePanes();
  if (!state.selected && !appWindowHere && !blank) {
    const first = home.gatherers.find((g) => g.agents.length);
    if (first) {
      state.selected = [first.name, homeCalls.firstAgent(first)!.channel];
      layout.setAutoShown(layout.taskKey(...state.selected)); // shown by itself: the tab's as if empty (features/layout/panes.js's viaTabs)
    }
  }
  if (state.selected) layout.showActorsApp(...state.selected); // an app's actor (features/apps/app-actors.ts): its panel above
  layout.startTabs(); // the tab shown as it was left (features/layout/panes.js)
  render(userAction);
}
/** What changed since the last draw drawn (everything, for what the reader asked for). */
export function render(userAction = false): void {
  if (!state.home) return;
  if (userAction || listSignature() !== drawn.agents) homeCalls.renderAgents();
  for (const p of allPanes()) {
    // each pane, drawn again if what it shows changed
    if (userAction || mainSignature(p) !== p.drawn.main) drawPane(p);
    layout.drawWho(p);
  }
  setLive(
    SNAPSHOT
      ? `Snapshot · ${clock(state.home.now, true)}`
      : state.paused
        ? "Paused"
        : !state.stream
          ? "Connecting…"
          : state.stream.readyState === EventSource.OPEN
            ? `Live · updated ${clock(Date.now() / 1000)}`
            : "Reconnecting…",
  );
}
/** What a pane shows, as its panel is told it: drawn again (told again) only when it changed -- its actor, its view,
 * minimized or not, able to be or not, which pane is in focus (Chat's panel draws the rest itself, from its own). */
export const mainSignature = (p: Pane): string => {
  return signature([paneSel(p), p.view, layout.chatMin(p), layout.canMinimize(p), layout.focusedPane() === p]);
};
/** The page's state, in the settings panel: its dot green while live, amber paused, red on an error; the logo's title
 * says it. */
export const setLive = (text: string): void => {
  if (useChrome.getState().live !== text) useChrome.setState({ live: text }); // (drawn by the App: app/Chrome.tsx)
};
/** What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded. */
export function start(): void {
  startLook(); // the page's look, as kept, and the settings panel's buttons
}

export { earlierTurns, setAbout, setAvatarMode, setEarlierTurns, setTheme } from "./page-look";
