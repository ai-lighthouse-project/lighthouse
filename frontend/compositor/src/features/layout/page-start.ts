// ------------------------------------------------------------------ start
// The page started, last of its modules: its Pause, its own pane's ×, the home followed (its first drawn whole), the
// work area placed, the apps read and their panels opened again, the "ago" texts redrawn.
import { AGO_MS, SNAPSHOT, state } from "../../core/page/state";
import { chromeActs, useChrome } from "../../core/store/chrome";
import { frames } from "../../core/page/frames";
import { refresh, render } from "./page-data";
import { restoreChatWhileLoading } from "./restore-chat";
import { connect } from "./page-stream";
import { home as homeCalls, layout } from "./provide";
import { bindPaneActions } from "./lifecycle";
import { apps } from "../apps/provide";

const $ = (id: string) => document.getElementById(id) as HTMLElement;

/** What this module did as the page's script ran, in that order: app/start.ts runs it once every module is loaded. */
export function start(): void {
  chromeActs({
    pause: () => {
      state.paused = !state.paused;
      useChrome.setState({ paused: state.paused }); // (its button says Resume: the App's, app/About.tsx)
      connect(); // (resumed: followed again, its first home drawn whole)
      if (state.paused) render();
    },
  });
  if (SNAPSHOT) useChrome.setState({ snapshot: true }); // (no Pause)
  bindPaneActions(frames.here);
  $("pane-here").addEventListener("pointerdown", () => layout.focusPane(frames.here), true);
  layout.watchTop($("pane-head"), "here");
  if (SNAPSHOT) void refresh(true);
  else {
    $("main").classList.add("stale"); // dimmed till the first home has come (data.ts's firstHome)
    connect();
  }
  if (!SNAPSHOT) {
    layout.startPlacing(); // the work area placed from now on (features/layout/panes.js's placeWork)
    apps
      .load()
      .then(() => {
        apps.watchReach(); // (github issue 1: the apps' origins out of this browser's reach, said, not left blank)
        restoreChatWhileLoading();
        return layout.restoreAppPanes();
      })
      // (1.4: the screen's own places' apps, not waited for -- in every window of the app's: each a whole Lighthouse)
      .then(() => void layout.placeSlots())
      .then(() => {
        if (state.selected) layout.showActorsApp(...state.selected); // an app's actor selected before the apps were known
        if (state.home) homeCalls.renderAgents();
        layout.topChanged(); // the panes' buttons for the apps now known, the row as restored
      });
  }
  if (!SNAPSHOT)
    setInterval(() => {
      if (!state.paused) render();
    }, AGO_MS);
}
