// AN ITEM SHOWN, CLOSED, FOLLOWED -- as a click on its row in the list shows it, its row's × closes it, a move of groups
// takes it -- by the page's tab rules: what the Sidebar asks of the page (the system tier's layout.show, layout.close,
// layout.follow: features/apps/shell-calls.ts), and what the page's own parts do the same way (a notification opened,
// a link to an app, a tab of a task shown). An item as the page keys it: an actor by its channel, an app's instance
// "app:<id>", a task of several "t<n>".
import { listViews } from "@lighthouse/ui/home/list";
import { failure } from "@lighthouse/protocol";
import type { GroupsChange, Keys } from "../../core/features";
import { markSeen } from "./seen";
import { key, parse as parseKey, taskNumber } from "../../core/model/keys";
import { appInfo, appItem, appTaskOf, isAppItem, readApps, taskActors, taskLead, APP_ITEM } from "./home";
import { itemTaskOf } from "@lighthouse/ui/home/tasks";
import { CTX } from "./home";
import { frames, isAt, renderAgents, snap, state } from "./common";
import * as P from "./panes";
import { foldersToOpen } from "./shown";
import type { Actor, AppItem, AppPanel, Gatherer } from "./types";
import * as pageData from "./page-data";
import * as appHost from "../apps/host";
import { coverLaunch } from "./new-tab";

type Ev = { altKey?: boolean; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; inTabs?: boolean } | null;
const named = (gname: string): Gatherer | null => state.home?.gatherers.find((x) => x.name === gname) || null;
const taskKeyOf = (gname: string, id: number) => key(gname, `t${id}`);
const besideKey = (ev: Ev) => !!ev && !!(ev.ctrlKey || ev.metaKey);
/** The keys held as a click, as a row's click event has them: what the page's tab rules read. */
const click = (k: Keys): Ev => ({ altKey: !!k.alt, shiftKey: !!k.shift, ctrlKey: !!k.ctrl, metaKey: !!k.meta });

/** An actor SELECTED: the page's own pane's, its panel told it (Chat's, which draws it, kept or loading). */
export async function select(g: string, c: string): Promise<void> {
  state.selected = [g, c];
  markSeen();
  P.savePanes();
  P.appsSelected();
  P.showActorsApp(g, c); // an app's actor: its app's panel above it (features/apps/app-actors.ts)
  if (snap() || state.paused) {
    await pageData.refresh(true);
    return;
  }
  pageData.render(true);
}

/** An app SELECTED, as an actor is (open.ts's selectAppPane): its task entered first, if another is shown -- as a click on
 * that task would; one of apps only, its apps alone shown (enterAppTask) -- its panel shown (opened, if it was not) and
 * selected. ⌘/Ctrl: no task entered, its panel added beside the ones shown. */
export async function selectApp(gname: string, o: AppItem, ev: Ev = null): Promise<void> {
  P.aClick(); // (a click: one before it no longer takes the focus late)
  if (!named(gname)) return;
  const there = await P.viaTabs(P.taskKey(gname, appItem(o.id)), ev || {}, appItem(o.id)); // where its task is open
  if (there === "window") return; // (shown in another window of the app's)
  const g = named(gname);
  if (!g) return;
  if (there || !(besideKey(ev) && !snap())) {
    const k = P.taskKey(gname, appItem(o.id))!;
    retaskEntered(k); // (the task entered, the one it was just put in)
    if (P.selectedTask() !== k) {
      const id = appTaskOf(o.id),
        lead = id === null ? null : taskLead(g, id);
      if (lead) await openTask(gname, id!);
      else P.enterAppTask(gname, k);
      const entered = P.taskNow();
      await P.taskAppsOpening;
      // the reader gone elsewhere while the group's apps were read ("+", another tab or task): this click's panel not
      // shown there (a loaded machine's late read put it in the new tab: layout-tabs-kept:63, 2026-12-09)
      if (P.taskNow() !== entered) return;
    }
  }
  let p: AppPanel | null | undefined = frames.apps.find((q) => q.instance.id === o.id);
  if (p)
    p = P.showAppPanel(o.app, p.instance); // (one held out of sight: shown)
  else {
    const entered = P.taskNow();
    const inst = await appHost.instanceOf(o.app.name, gname, o.id).catch(() => null);
    if (P.taskNow() !== entered) return; // (the same: the reader gone elsewhere while it was read)
    if (!inst) {
      P.paneNote(`${o.app.label}: closed`);
      void readApps(gname, true);
      return;
    }
    p = P.showAppPanel(o.app, inst);
  }
  P.selectAppPane(p);
}

/** A task OPENED: shown as it was left (enter.ts's enterTask, remember.ts's rememberTask) -- `focus`, else the one in
 * focus then, else its lead, in the pane in focus -- or, never left, its actors not closed side by side, its apps above.
 * The task shown already: as it is (an actor's pane closed in it stays closed) -- but one shown by chance, never laid out
 * in this page (as the page opened on one of its actors), laid out as at first; one whose actor is out of sight in this
 * page's pane with nothing else of it shown (its pane and panels closed), laid out again as it was left. One of apps
 * only: its apps alone (enterAppTask); one left with its actor's pane closed by the reader (render.ts's closeHerePane),
 * its apps alone, that actor out of sight in this page's pane (`shut`) till it is asked for. ⌘/Ctrl: the whole task
 * beside the one shown (enter.ts's openTaskBeside). */
export async function openTask(gname: string, id: number, focus: string | null = null, ev: Ev = null): Promise<void> {
  const still = P.aClick();
  if (!named(gname)) return;
  const there = await P.viaTabs(taskKeyOf(gname, id), ev || {}); // where it is open
  if (there === "window") return; // (shown in another window of the app's)
  const g = named(gname);
  if (!g) return;
  const k = taskKeyOf(gname, id),
    sel = P.focusedActor(),
    was = P.taskLayout(k);
  const wait = !(ev && ev.inTabs); // a tab being shown (enter.ts's enterTasks): its actor's Chat not waited on
  const ok = (c: string | null | undefined) => !!c && taskActors(g, id).some((a) => a.channel === c);
  const mine = !P.appsOnlyKey() && !!sel && P.taskKey(sel[0], sel[1]) === k; // its actor in the pane in focus
  const blank = mine && P.isAway() && !P.shownPanels().some((s) => s.key === k); // ... out of sight, nothing else of it shown
  if (blank) P.tasksLaidOut.delete(k); // laid out again, as it was left (enterTask)
  const laid = mine && !blank && P.tasksLaidOut.has(k); // shown already, laid out: as it is
  const shut =
    !focus && !blank && !laid && was && ok(was.shut) && !was.actors.some(ok) && (was.apps || []).length
      ? was.shut!
      : null;
  // as it was left: its panes in their order (the first in this page's own), the one in focus then in focus again
  const first =
    shut ||
    focus ||
    (was && ok(was.actors[0]) ? was.actors[0] : null) ||
    (was && ok(was.focus) ? was.focus! : null) ||
    (taskLead(g, id) || ({} as Partial<Actor>)).channel;
  if (!first) {
    // apps only
    if (P.selectedTask() === k) return;
    P.enterAppTask(gname, k);
    await P.taskAppsOpening;
    const apps = frames.apps;
    const p =
      apps.find((q) => !q.held && q.instance.id === (was && was.focusApp)) ||
      apps.find((q) => !q.held && P.appPaneTask(q) === k);
    if (p) P.selectAppPane(p);
    return;
  }
  if (!there && besideKey(ev) && !snap()) return P.openTaskBeside(gname, k, first, still); // the whole task, beside
  if (mine && !blank && (focus || laid)) {
    // shown already, laid out: as it is -- `focus`, if asked for, shown in the pane in focus
    if (focus) await P.show(gname, focus, null, wait);
    return;
  }
  // as it was left, in place of what is shown -- or, shown by chance (as the page opened on it), laid out now: one plan
  // (enter.ts's openTaskHere), the actor in focus then in focus again
  await P.openTaskHere(k, focus, wait);
  if (!focus && was && (was.focusApp || shut)) {
    // an app selected in it when it was left: selected again (its actor's pane closed: one of its apps)
    await P.taskAppsOpening;
    const apps = frames.apps;
    const p =
      apps.find((q) => q.instance.id === was.focusApp && !q.held) ||
      (shut ? apps.find((q) => !q.held && P.appPaneTask(q) === k) : null);
    if (p) P.selectAppPane(p);
  }
}

/** The task of item `k` shown, if another is: entered as a click on it would -- where it is open, else in a tab of its
 * own. */
export async function showItemsTask(g: Gatherer, k: string): Promise<void> {
  if (P.selectedTask() === P.taskKey(g.name, k)) return;
  const id = itemTaskOf(CTX as never, g as never, k),
    a = isAppItem(k) ? null : g.agents.find((x) => x.channel === k);
  if (a) await (id === null ? P.pick(g.name, a.channel, {}) : openTask(g.name, id, null, {}));
  else {
    const o = appInfo(g.name, k.slice(APP_ITEM.length));
    if (o) await selectApp(g.name, o, {});
  }
}
/** The task shown, its key changed by a change of the tasks (a lone item made one with others, or one joined): laid out
 * still, and still the one entered, under its new key. */
export function retask(was: string | null): void {
  const now = P.selectedTask();
  if (!was || !now || was === now) return;
  if (P.tasksLaidOut.has(was)) P.tasksLaidOut.add(now);
  P.rekeyTask(was, now);
}

/** The task entered and laid out, made one with others since -- its actor's or app's own, put in task `k` (the Sidebar's
 * "+" adding an app to it) -- laid out still, and still the one entered, under its new key, as the page's own changes of
 * the tasks keep it (retask). */
function retaskEntered(k: string | null): void {
  const was = P.taskNow();
  if (!k || !was || was === k || !P.tasksLaidOut.has(was)) return;
  const { group, id } = parseKey(was);
  if (taskNumber(id) !== null || P.taskKey(group, id) !== k) return; // (a task of several keeps its key)
  P.tasksLaidOut.add(k);
  P.rekeyTask(was, k);
}

/** An item shown as a click on its row shows it: an app's (selectApp), a task's (openTask), an actor's (the layout's
 * pick, then its pane on `view`) -- one the page has not had yet read with the home first. None such: not_found. */
export async function showItem(g: string, item: string, keys: Keys, view: string | null): Promise<void> {
  const ev = click(keys);
  // a read it waits on first (the page's home, a group's apps): the reader gone to another tab meanwhile -- one shown,
  // one dropped in from another window -- this click goes no further, never into that tab (2026-12-09: a row clicked
  // before the page's first home came, a tab dropped while its read went, put the row's actor in the dropped tab)
  const tab = tabNow(),
    moved = () => tabNow() !== tab;
  if (isAppItem(item)) {
    // An app launched on its own can reach the Sidebar before its new group reaches the compositor.
    if (!named(g)) await pageData.loadHome();
    if (moved()) return;
    const id = item.slice(APP_ITEM.length);
    let o = appInfo(g, id);
    if (!o) {
      await readApps(g, true);
      if (moved()) return;
      o = appInfo(g, id);
    }
    if (!o) throw failure("not_found", `${item}: no such app open in ${g}`);
    return selectApp(g, o, ev);
  }
  const n = taskNumber(item);
  if (n !== null) {
    const known = () => !!state.home && !!listViews(state.home).tasks.tasks.some((t) => t.id === n);
    if (!known()) await pageData.loadHome(); // (one made a moment ago, the page's follow not come with it yet: read now)
    if (moved()) return;
    if (!known()) throw failure("not_found", `${item}: no such task of ${g}`);
    return openTask(g, n, null, ev);
  }
  const has = () => !!named(g)?.agents.some((a) => a.channel === item);
  if (!has()) await pageData.loadHome(); // (one started a moment ago, the page's follow not come with it yet: read now)
  if (moved()) return;
  if (!has()) throw failure("not_found", `${item}: no such agent of ${g}`);
  await P.pick(g, item, ev as never);
  if (view) await P.show(g, item, view);
}

/** Place the actor in the Launcher tab that sent its first message. True if its Chat can take focus. */
export async function showLaunchedActor(
  g: string,
  actor: string,
  tab: string,
  view: string | null,
  session?: Record<string, unknown>,
): Promise<boolean> {
  const has = () => !!named(g)?.agents.some((a) => a.channel === actor);
  if (!has() && session?.session_id === actor && session.gatherer === g) pageData.addLaunchedActor(g, session);
  if (!has()) await pageData.loadHome();
  if (!has()) throw failure("not_found", `${actor}: no such agent of ${g}`);
  const task = P.taskKey(g, actor),
    tabs = P.workPlacer?.tabs;
  if (!task || !tabs) return false;
  let covered: Promise<void> | undefined;
  const shown = await tabs.launch(tab, task, actor, view, () => {
    if (view === "files" && appHost.inSlot("agent")?.name === "chat") covered = coverLaunch(tab, task, key(g, actor));
  });
  await covered;
  return shown && tabs.shownTab().id === tab && isAt(P.focusedActor(), g, actor);
}

/** The tab shown ("": no tabs). */
const tabNow = (): string => P.workPlacer?.tabs.shownTab().id ?? "";

/** An item's panes and panels closed wherever the page shows them, as its row's × closes them there (the screen tabs:
 * enter.ts's closedInTabs) -- a task's whole. */
export function closeItem(g: string, item: string): Promise<void> {
  if (taskNumber(item) !== null) return P.closedInTabs(key(g, item));
  return P.closedInTabs(P.taskKey(g, item) ?? key(g, item), item);
}

/** What a change of groups took -- Groups', the Sidebar's list's (layout.follow) -- followed: the home read again, the
 * panes and panels showing what moved from `group` shown in `to` (an app closed for `to`'s own, as that one), the actor
 * selected selected there, the page drawn again; the folders it says to show open told the Sidebar, whose list they are
 * in (layout.watch's `open_folders`). */
export async function follow(f: GroupsChange): Promise<void> {
  await pageData.loadHome();
  const moved = (f.actors || []).length + (f.apps || []).length + Object.keys(f.joined || {}).length;
  if (f.group && f.to && moved) await followMoved(f.group, f.to, f.actors || [], f.apps || [], f.joined || {});
  if (f.to && f.open && f.open.length) foldersToOpen(f.to, f.open);
  renderAgents();
}
/** After a move: a pane showing an actor that moved shows it in its new group, and an app's that moved (`apps`, their
 * ids) is opened again there -- its panel was opened for its old group -- and one closed for the new group's own one
 * (`joined`, {its id: that one's}) shows that one. */
async function followMoved(
  from: string,
  to: string,
  moved: string[],
  apps: string[] = [],
  joined: Record<string, string> = {},
): Promise<void> {
  const gone = new Set(moved);
  for (const p of P.actorPanes())
    if (p.g === from && p.c !== null && gone.has(p.c)) {
      P.retarget(p, to, p.c);
      void P.paneGiven(p); // drawn for it there (its calls and view loaded again)
    }
  P.savePanes();
  if (apps.length || Object.keys(joined).length) {
    await Promise.all([readApps(from, true), readApps(to, true)]);
    for (const p of frames.apps.filter((q) => apps.includes(q.instance.id) && q.instance.gatherer === from))
      P.swapAppPane(p, { ...p.instance, gatherer: to });
    for (const p of frames.apps.filter((q) => q.instance.id in joined && q.instance.gatherer === from)) {
      const there = appInfo(to, joined[p.instance.id]);
      if (there && frames.apps.some((q) => q.instance.id === there.id))
        P.closeAppPane(p); // shown already
      else if (there) P.swapAppPane(p, there.inst as never);
    }
  }
  const sel = state.selected;
  if (sel && sel[0] === from && gone.has(sel[1])) await select(to, sel[1]);
}
