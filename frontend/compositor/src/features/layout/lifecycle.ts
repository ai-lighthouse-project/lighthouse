import { closeHow } from "@lighthouse/ui/home/status";
import { lighthouse } from "../../core/features/lighthouse";
import { parse as parseKey } from "../../core/model/keys";
import * as appHost from "../apps/host";
import { drawAppClosing, instanceClosed } from "./app-panels";
import { appActor } from "./app-hooks";
import type { PageHome } from "../../core/page/types";
import { snap, state } from "./common";
import { paneNote } from "./heads";
import * as H from "./home";
import { closeItem } from "./items";
import { closesWindow, paneBack, paneFrom, paneTaken, tabBack, type TabItem } from "./close-back";
import { shownPanels } from "./open";
import { taskFacts } from "./remember";
import { loadHome } from "./page-data";
import type { Actor, Pane } from "./types";
import type { Tab } from "../../core/model/layout";
import * as store from "../../core/store/layout";
import { windowSpecHere } from "../../core/page/window";

const how = (actor: Actor) => closeHow(H.CTX, actor as Parameters<typeof closeHow>[1]);

export function canCloseAgent(group: string | null, channel: string | null): boolean {
  const actor = group && channel && appActor(group, channel);
  return !!actor && !!how(actor);
}

/** The controls in the compositor's own header, used before Chat's frame is available. */
export function bindPaneActions(pane: Pane): void {
  const minimize = document.createElement("button");
  minimize.type = "button";
  minimize.className = "pane-minimize";
  minimize.title = "Minimize pane · remove from the tab";
  minimize.setAttribute("aria-label", "Minimize pane");
  minimize.innerHTML =
    '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M4 8h8" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>';
  minimize.addEventListener("click", () => {
    if (pane.g && pane.c) void closeItem(pane.g, pane.c);
  });
  pane.close.title = "Close session";
  pane.close.setAttribute("aria-label", pane.close.title);
  pane.close.addEventListener("click", () => {
    if (pane.g && pane.c) void closeAgent(pane.g, pane.c);
  });
  const actions = document.createElement("div");
  actions.className = "pane-actions";
  pane.close.before(actions);
  actions.append(minimize, pane.close);
  drawPaneActions(pane);
}

export function drawPaneActions(pane: Pane): void {
  pane.close.hidden = !canCloseAgent(pane.g, pane.c);
  const actions = pane.close.parentElement;
  if (actions?.classList.contains("pane-actions")) actions.hidden = snap() || !pane.g || !pane.c;
}

async function endAgent(actor: Actor): Promise<void> {
  const action = how(actor);
  if (action) await lighthouse.system.agents[action](actor.session!.session_id);
}

/** Close an agent's session. Its pane goes at once, as Minimize removes it, and the session stops behind it: that takes
 * seconds (its harness exits, then its end is recorded on the data server). A session still open after a refused close
 * has its pane put back where it was (close-back.ts). A window's last pane waits: the window closes with it. */
export async function closeAgent(group: string, channel: string): Promise<void> {
  const actor = appActor(group, channel);
  if (!actor || !how(actor)) return;
  const ending = endAgent(actor).then(
    () => null,
    (err: unknown) => err as Error,
  );
  const waits = closesWindow(group, channel),
    from = waits ? null : paneFrom(group, channel);
  const failed = waits ? await ending : null; // (a window's last pane: closed once its session is)
  if (!failed)
    await closeItem(group, actor.channel).catch((err: Error) => paneNote(`Could not close the pane: ${err.message}`));
  if (from) paneTaken(from);
  const refused = failed ?? (await ending);
  await loadHome().catch(() => {});
  if (!refused || !stillOpen(group, channel)) return; // (closed all the same: by another window, or its reply lost)
  paneNote(`Could not close the session: ${refused.message}`);
  if (from) await paneBack(from).catch(() => {});
}
const stillOpen = (group: string, channel: string): boolean => {
  const now = appActor(group, channel);
  return !!now && !!how(now);
};

const closingApps = new Map<string, Promise<void>>();
export const appClosing = (id: string): boolean => closingApps.has(id);

/** Whether closing `instance` leaves its app running in the background: the last instance open of an app the reader
 * keeps running when closed (Settings' Apps page; the platform's background.ts). Its Dock menu's "Stop Background"
 * is what ends it. */
export function keptRunning(instance: string): boolean {
  const all = Object.entries(state.home?.instances || {});
  const app = all.find(([id]) => id === instance)?.[1].app;
  if (!app || appHost.named(app)?.background !== "running") return false;
  return !all.some(([id, other]) => id !== instance && other.app === app);
}

export function endApp(group: string, instance: string): Promise<void> {
  if (keptRunning(instance)) return closeItem(group, H.appItem(instance)); // (its panels closed, the instance kept)
  const pending = closingApps.get(instance);
  if (pending) return pending;
  const request = Promise.resolve()
    .then(() => lighthouse.system.apps.close(group, instance))
    .catch(async (error: unknown) => {
      // Another window may have closed it, or the server may have closed it before losing the reply.
      const home = (await lighthouse.system.home.read({ topics: ["instances"] }).catch(() => null)) as Pick<
        PageHome,
        "instances"
      > | null;
      if (!home?.instances || Object.hasOwn(home.instances, instance)) throw error;
    })
    .then(() => instanceClosed(group, instance))
    .finally(() => {
      closingApps.delete(instance);
      drawAppClosing(instance);
    });
  closingApps.set(instance, request);
  drawAppClosing(instance);
  return request;
}

export async function closeApp(group: string, instance: string): Promise<void> {
  try {
    await endApp(group, instance);
  } catch (err) {
    paneNote(`Could not close the app: ${(err as Error).message}`);
  }
}

/** End the apps and sessions of tab `was` (its tasks `tasks`, by their keys now; `shown`, the tab shown): true at once,
 * the closes going on behind it, and the tasks of what did not close put back after (close-back.ts) -- a window's last
 * tab, once all has closed (it closes the window). False: nothing may be closed. */
export function closeTabItems(tasks: string[], shown: boolean, was: Tab): Promise<boolean> {
  if (snap()) return Promise.resolve(false);
  const at = store.now().tabs.findIndex((t) => t.id === was.id);
  const panels = shown ? shownPanels() : [];
  const items = new Map<string, TabItem>();
  for (const key of tasks) {
    const { group } = parseKey(key);
    const saved = shown ? null : taskFacts(key);
    const list = shown
      ? panels.filter((panel) => panel.key === key).map((panel) => panel.item)
      : saved
        ? [
            ...(saved.first && !saved.shut ? [saved.first] : []),
            ...saved.rest,
            ...saved.apps.map((app) => H.appItem(app.id)),
          ]
        : [];
    for (const item of list) items.set(`${group}\u0000${item}`, { task: key, group, item });
  }
  const ending = [...items.values()].flatMap((e) => {
    if (H.isAppItem(e.item)) return [{ ...e, end: endApp(e.group, e.item.slice(H.APP_ITEM.length)) }];
    const actor = appActor(e.group, e.item);
    return actor ? [{ ...e, end: endAgent(actor) }] : [];
  });
  const done = Promise.allSettled(ending.map((e) => e.end)).then(async (results) => {
    if (ending.some((e) => !H.isAppItem(e.item))) await loadHome().catch(() => {});
    // what did not close: a refused app's close (one closed elsewhere is not refused: endApp), a session still open
    const kept = ending.flatMap((e, i) => {
      const result = results[i];
      if (result.status !== "rejected") return [];
      return H.isAppItem(e.item) || stillOpen(e.group, e.item) ? [{ ...e, why: String(result.reason?.message) }] : [];
    });
    if (kept.length) paneNote(`Could not close everything in the tab: ${kept.map((e) => e.why).join(", ")}`);
    return { kept, gone: ending.filter((e) => !kept.some((k) => k.item === e.item && k.group === e.group)) };
  });
  if (windowSpecHere && store.now().tabs.length < 2) return done.then(({ kept }) => !kept.length);
  void done.then(({ kept, gone }) => tabBack(was, tasks, at, kept, gone)).catch(() => {});
  return Promise.resolve(true);
}
