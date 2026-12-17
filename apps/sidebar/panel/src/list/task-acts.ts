// TASKS (the list's tree's: {tasks: [{id, name}], tasked: {item: task id}}, each one group's items): what the reader works with
// at once -- actors and apps alike, its ITEMS: an actor by its channel, an app's instance by "app:<its id>" -- one row in
// the list (RowViews.tsx's TaskRowView), a leaf: what is in it shown in its card (CardTask.tsx), and in its layout,
// opened by a click (openTask). An item in none is a task of its own: an actor's row, an app's. Within a task every
// agent is attached to every app (task_links.py). (DESIGN.md step 44) A task is an app with its own agents: only the
// app makes one, and nothing is added to it or taken from it here. What is in a task, its lead and its state: tasks.ts.
// What a press on an item does -- shown, opened, closed -- is here too.
import { closable } from "@lighthouse/ui/home/session";
import { appInfo, readApps } from "./apps";
import { sys } from "./calls";
import { keysOf } from "../frame/page";
import { pressed as pressedItem } from "../frame/shown";
import type { AnyEvent } from "./host";
import { L, S, snap } from "./link";
import { CTX, renderAgents, setSaved } from "./list";
import { takeTree } from "./seen";
import { savedAs } from "./status";
import * as LK from "./tasks";
import type { Actor, AppItem, Gatherer } from "./types";

export const APP_ITEM = "app:";
export const appItem = (id: string): string => `${APP_ITEM}${id}`;
export const isAppItem = (k: string | null | undefined): boolean => String(k || "").startsWith(APP_ITEM);
const named = (gname: string): Gatherer | null => S().home!.gatherers.find((x) => x.name === gname) || null;
const taskKeyOf = (gname: string, id: number) => `${gname}\u0000t${id}`;
// a change's answer ({nodes, items, now}): the list's tree taken, its tasks among it (seen.ts's takeTree)
export const takeTasks = (got: unknown): void => void takeTree(got);

export async function closeSession(a: Actor): Promise<void> {
  try {
    await sys().agents.close(a.session!.session_id);
  } catch (err) {
    L.data.setLive(`Not closed: ${(err as Error).message}`);
  }
}
export async function discardSession(g: Gatherer, a: Actor): Promise<void> {
  try {
    await sys().agents.discard(a.session!.session_id);
  } catch (err) {
    return L.data.setLive(`Not closed: ${(err as Error).message}`);
  }
  await L.data.loadHome();
  for (const p of [...L.page.panes.others]) if (L.panes.isAt([p.g, p.c], g.name, a.channel)) L.panes.closePane(p);
  if (L.panes.isAt(S().selected, g.name, a.channel) && !L.panes.isAway()) return L.panes.shownGone(a.channel);
  renderAgents();
}
// An actor closed from the list (`how`: its process closed, or it discarded): closed in the screen tabs first, as its
// tab's × or its pane's would (features/layout/enter.ts's closedInTabs: alone, its tab closed if it held nothing else)
export async function closeActor(g: Gatherer, a: Actor, how: (a: Actor) => Promise<void>): Promise<void> {
  await L.panes.closedInTabs(L.panes.taskKey(g.name, a.channel), a.channel);
  await how(a);
}
// A task SAVED: every actor in it saved for later, as an actor's bookmark saves it -- the bookmark filled once every one
// is; closed, the task is then listed in its folder's saved line, not its closed one (where its first actor comes)
export async function saveTask(gname: string, id: number, save: boolean): Promise<void> {
  const g = named(gname);
  for (const a of g ? LK.taskMembers(CTX, g, id) : [])
    if (!!savedAs(CTX, gname, a) !== save) await setSaved(gname, a, save);
}
// A task CLOSED (its ×, while an actor of it runs): closed in the screen tabs first, as its tab's × would
// (features/layout/enter.ts's closedInTabs: kept as it is now, its tab closed if it held nothing else), its actors'
// processes closed, as an actor's × does, and its apps put to sleep -- kept, in the task, with nothing running for them (a
// Browser's tabs closed, their pages kept: app_host.py's `sleep_instance`) -- their panels here closed first. Clicked
// again later, it opens as it was: its apps above (a Browser's tabs opened again), its actors as closed ones are,
// started again by a message.
export async function closeTask(gname: string, id: number): Promise<void> {
  const g = named(gname);
  if (!g) return;
  const k = taskKeyOf(gname, id),
    apps = LK.taskApps(CTX, g, id);
  await L.panes.closedInTabs(k);
  if (L.panes.tasksLaidOut.has(k) && L.panes.selectedTask() === k) L.panes.rememberTask(k); // shown: opened again as it is now
  L.panes.tasksLaidOut.delete(k); // its row clicked next, even while shown: laid out again, its apps back
  await Promise.all(
    LK.taskMembers(CTX, g, id)
      .filter((a) => closable(a, snap()))
      .map(closeSession),
  );
  await Promise.all(
    apps.map((o) =>
      sys()
        .apps.sleep(gname, o.id)
        .catch((e: Error) => L.panes.paneNote(`${o.app.label}: ${e.message}`)),
    ),
  );
  await L.data.loadHome();
  renderAgents();
}
type Ev = AnyEvent | Record<string, never> | null;
// An app SELECTED, as a click on its row selects it: shown by the page's tab rules (layout.show: its task entered first,
// where another is shown; ⌘/Ctrl beside the ones shown) -- the page's to do.
export async function selectApp(gname: string, o: AppItem, ev: Ev = null): Promise<void> {
  const answered = pressedItem(gname, appItem(o.id));
  await showIt(gname, appItem(o.id), ev).finally(answered);
}
const showIt = (gname: string, item: string, ev: Ev) =>
  sys()
    .layout.show(gname, item, { keys: keysOf(ev) })
    .catch((e: unknown) => L.panes.paneNote(`Not shown: ${String((e as Error).message || e)}`));
// Close through the compositor so the panel can return in place if the request fails.
export async function closeApp(gname: string, o: AppItem): Promise<void> {
  await closeApps([{ g: gname, item: o }]);
}
// Each instance closed in turn, as closeApp closes one (one that fails says so and stays), the home read once after.
// `keep`: one whose panels alone are closed, last, the instance left open -- an app kept running when closed, in the
// background (the page's lifecycle.ts would keep it too, but reads which are open from a home not yet told of the rest).
export async function closeApps(instances: { g: string; item: AppItem }[], keep?: AppItem): Promise<void> {
  const closed = new Set<string>();
  const order = [...instances.filter(({ item }) => item !== keep), ...instances.filter(({ item }) => item === keep)];
  for (const { g, item } of order) {
    try {
      await sys().layout.close(g, appItem(item.id), item === keep ? undefined : { end_app: true });
      closed.add(g);
    } catch (e) {
      L.panes.paneNote(`Close ${item.app.label}: ${(e as Error).message}`);
    }
  }
  if (!closed.size) return;
  await L.data.loadHome();
  for (const g of closed) void readApps(g, true);
  renderAgents();
}
// A task opened, as a click on its row opens it: shown as it was left, by the page's tab rules (layout.show of "t<n>":
// where it is open, else in a tab of its own; ⌘/Ctrl beside the one shown) -- the page's to do; `focus`, the actor it
// opens on, shown in it after.
export async function openTask(gname: string, id: number, focus: string | null = null, ev: Ev = null): Promise<void> {
  const answered = pressedItem(gname, `t${id}`);
  await showIt(gname, `t${id}`, ev).finally(answered);
  if (focus) await showIt(gname, focus, null);
}
// the task of item `k` shown, if another is: entered as a click on it would -- where it is open, else in a tab of its own
export async function showItemsTask(g: Gatherer, k: string): Promise<void> {
  if (L.panes.selectedTask() === L.panes.taskKey(g.name, k)) return;
  const id = LK.itemTaskOf(CTX, g, k),
    a = isAppItem(k) ? null : LK.actorOf(g, k);
  if (a) await (id === null ? L.panes.pick(g.name, a.channel, {}) : openTask(g.name, id, null, {}));
  else {
    const o = appInfo(g.name, k.slice(APP_ITEM.length));
    if (o) await selectApp(g.name, o, {});
  }
}
