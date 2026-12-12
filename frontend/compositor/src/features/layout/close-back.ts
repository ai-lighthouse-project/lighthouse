// A CLOSE PUT BACK. An agent's pane (Close session) or a screen tab (Close tab) goes as its Close is pressed: a session's
// stop takes seconds (its harness exits, then its end is recorded on the data server), and an app's close a round trip.
// What does not close after all comes back where it was -- in the tab it was closed from, if that is still the tab
// shown; else into that tab, or a tab of its own at its place, not shown: the reader's moves since are kept. Nothing comes
// back that did close, nor anything the reader has opened again meanwhile. A window's last tab or pane (29.3) is the
// exception: the window closes with it, so it waits for its closes, and stays if any is refused.
import { windowSpecHere } from "../../core/page/window";
import * as model from "../../core/model/layout";
import { keepActor, putBack } from "../../core/model/layout-back";
import * as store from "../../core/store/layout";
import { isAt, renderAgents, state } from "./common";
import { takesTask } from "./enter";
import * as H from "./home";
import { actorPanes, awayOf, isAway, shownPanels, taskKey } from "./open";
import { openBeside, pick, show } from "./show";
import { workPlacer } from "./work-area";

/** Where an agent's pane is closed from: the tab shown, its place, and the tabs holding its task once it is closed. */
export interface PaneFrom {
  g: string;
  c: string;
  k: string;
  tab: model.Tab;
  at: number;
  /** the tabs holding its task after the close, and whether the close took the tab itself (closed, or emptied) */
  held: string[];
  tabGone: boolean;
}

/** Actor `c`'s pane about to be closed here: where from (null: no task, or no tabs). */
export function paneFrom(g: string, c: string): PaneFrom | null {
  const k = taskKey(g, c),
    l = store.now(),
    tab = model.shownTab(l);
  return k && workPlacer ? { g, c, k, tab, at: l.tabs.indexOf(tab), held: [], tabGone: false } : null;
}
/** ... and closed: what the close left of its tab. */
export function paneTaken(from: PaneFrom): void {
  const l = store.now(),
    tab = l.tabs.find((t) => t.id === from.tab.id);
  from.held = l.tabs.filter((t) => t.tasks.includes(from.k)).map((t) => t.id);
  from.tabGone = !tab || !model.holds(tab);
}

/** Whether closing actor `c`'s pane here closes this window: a window of its own's last tab, showing nothing else. */
export function closesWindow(g: string, c: string): boolean {
  const k = taskKey(g, c);
  if (!windowSpecHere || !k || store.now().tabs.length > 1 || !takesTask(k, c)) return false;
  return shownPanels().every((p) => p.key === k);
}

const shownHere = (g: string, c: string): boolean =>
  actorPanes().some((p) => isAt([p.g, p.c], g, c)) || (isAt(state.selected, g, c) && !isAway());

/** The pane closed from `from` back, its session not closed (module doc). */
export async function paneBack(from: PaneFrom): Promise<void> {
  const { g, c, k } = from,
    tabs = workPlacer?.tabs,
    l = store.now();
  if (!tabs) return;
  const holding = l.tabs.filter((t) => t.tasks.includes(k)).map((t) => t.id);
  const inItsTab = holding.includes(from.tab.id) && from.held.includes(from.tab.id);
  // opened again meanwhile: shown, its task in a tab the close had not left it in, or it with its task as kept
  if (shownHere(g, c) || holding.some((id) => !from.held.includes(id))) return;
  if (inItsTab && l.tasks[k]?.left?.actors.includes(c) && tabs.shownTab().id !== from.tab.id) return;
  if (tabs.shownTab().id === from.tab.id) {
    if (inItsTab) return isAt(awayOf(), g, c) ? show(g, c) : openBeside(g, c); // its task shown: in it
    return pick(g, c, { metaKey: shownPanels().length > 0 }); // beside what the tab shows now, if anything
  }
  if (inItsTab) {
    store.update(keepActor, k, c); // opened with its task when that tab is shown again
    store.persist();
  } else if (from.tabGone || l.tabs.some((t) => t.id === from.tab.id)) {
    await tabs.again((now) => putBack(now, from.tab, [k], from.at, [], !from.tabGone));
    store.persist();
  }
  renderAgents();
}

/** An item of a closed tab: its task, its group, and the item (an actor's channel, an app's "app:<id>"). */
export interface TabItem {
  task: string;
  group: string;
  item: string;
}
/** Tab `was` (its tasks `tasks`, by their keys then), closed from place `at`, put back with the tasks of what did not
 * close (`kept`), by their keys now -- an app closed takes its task with it, its agents back in tasks of their own --
 * what did close (`gone`) left out of them; its arrangement kept only if it all comes back as it was (layout-back.ts). */
export async function tabBack(was: model.Tab, tasks: string[], at: number, kept: TabItem[], gone: TabItem[]) {
  const tabs = workPlacer?.tabs;
  if (!tabs || !kept.length) return;
  for (const { task, item } of gone)
    if (H.isAppItem(item)) store.update(model.forgetApp, task, item.slice(H.APP_ITEM.length));
    else store.update(model.forgetActor, task, item);
  const back = tasks.flatMap((k) => kept.filter((e) => e.task === k).map((e) => taskKey(e.group, e.item) ?? e.task));
  const items = gone.map((e) => e.item);
  await tabs.again((now) => putBack(now, { ...was, tasks }, back, at, items));
  store.persist();
}
