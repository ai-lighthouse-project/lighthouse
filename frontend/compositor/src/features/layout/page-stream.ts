// THE HOME FOLLOWED: the system tier's home.watch on the page's own connection, as every first party panel follows it
// (@lighthouse/kit/home's followHome) -- the home whole first, then each change made into it; asked whole again where a
// change doesn't fit it; followed again a second after the platform ends it (restarting) -- asked as the page's script
// starts, where it asked GET /api/home before. (Not from the page's head, as the Sidebar asks its own: asked there, the
// home is read while the server still serves the page's script, and the first draw came ~3 ms later -- DESIGN.md, step
// 12's phase 3.) Each home handed to the page as a copy of its own (core/store/home.ts). The home alone: what an actor's
// pane shows -- its conversation (Chat's backend's), what ag recorded of its calls (agents.view) -- Chat's panel follows
// itself (apps/chat), so the follow is the same whichever actors the panes show. Stopped while paused.
import { followHome, type HomeFollow, type Watching } from "@lighthouse/kit/home";
import { lighthouse } from "../../core/features";
import { HomeCopies } from "../../core/store";
import { SNAPSHOT, state } from "../../core/page/state";
import { appWindowHere } from "../../core/page/window";
import type { PageHome } from "../../core/page/types";
import { firstHome, render, setLive, took } from "./page-data";
import { workPlacer } from "./work-area";
import { home as homeCalls, layout } from "./provide";

let follow: HomeFollow<PageHome> | null = null;
let came = false; // a home has come on the follow since it (or the page's connection) last began
let first = true; // the follow's first home: drawn whole

/** The home followed from now (`fresh`: asked whole again), if it is not (none while paused: stopped). */
export function connect(fresh = false): void {
  if (SNAPSHOT) return;
  if (state.paused) {
    stop();
    return;
  }
  if (follow) {
    if (fresh) follow.again();
    return;
  }
  const copies = new HomeCopies();
  came = false;
  first = true; // (the page's first, or the first since it was paused)
  const mine = followHome<PageHome>(lighthouse as unknown as Watching, null, (home) => take(copies.copy(home)));
  follow = mine;
  state.stream = {
    get readyState() {
      return follow === mine && came ? EventSource.OPEN : EventSource.CONNECTING;
    },
    close: () => {
      if (follow === mine) stop();
    },
  };
}

/** The follow stopped (paused). */
function stop(): void {
  follow?.stop();
  follow = null;
  state.stream = null;
}

/** The page's connection gone (the platform restarting): said, till the home comes again. */
export function connectionGone(): void {
  came = false;
  if (follow && !state.paused) setLive("Reconnecting…");
}

/** A home followed, taken: the page's first drawn whole -- what the page kept restored, the first actor shown -- and
 * each after it drawn where it changed. */
function take(home: PageHome): void {
  try {
    came = true;
    if (first) {
      first = false;
      firstHome(home);
      return;
    }
    took(home); // (a tab's tasks skipped for lack of their groups: entered now, if they have come)
    if (!state.selected && !appWindowHere && !workPlacer?.tabs.showsExplicitBlank()) {
      // the first agent to appear: shown (not in an app's window of its own: core/page/window.ts)
      const g = home.gatherers.find((x) => x.agents.length);
      if (g) {
        state.selected = [g.name, homeCalls.firstAgent(g)!.channel];
        layout.setAutoShown(layout.taskKey(...state.selected)); // shown by itself: the tab's as if empty (features/layout/panes.js's viaTabs)
        layout.showActorsApp(...state.selected); // an app's actor: its panel above (features/apps/app-actors.ts)
        render(true);
      }
    }
    layout.startTabs(); // the tab shown as it was left (features/layout/panes.js)
    render();
  } catch (err) {
    setLive(`Not updated: ${(err as Error).message}`);
  }
}
