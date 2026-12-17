// THE PAGE'S OWN HOME, as the layout reads it -- now that the list of actors is the Sidebar's (apps/sidebar, in its
// frame): @lighthouse/ui/home's rules (the ones the Sidebar, Groups and the Monitor read the same home by) over the page's
// home (state.home), each read when asked, a group's open apps as group-apps.ts last read them, what the reader has seen
// as the page keeps it. What a task holds and leads with, what an item is called and its state, a group's title and
// coordinator agents -- by the names the layout's modules call them by.
import * as HG from "@lighthouse/ui/home/groups";
import { APP, appItem, isApp } from "@lighthouse/ui/home/keys";
import * as HS from "@lighthouse/ui/home/status";
import * as HT from "@lighthouse/ui/home/tasks";
import type { Ctx } from "@lighthouse/ui/home/types";
import { openedActor } from "./chat-frames";
import { seen } from "./seen";
import { appInfo, gathererApps } from "./group-apps";
import { snap, state } from "./common";
import type { Actor, AppItem, Gatherer, Status } from "./types";
import * as harness from "../../core/page/harness";
import * as dom from "../../core/page/dom";
import * as icons from "../../core/page/icons";

type Task = { id: number; name?: string | null };

/** What the rules read besides their arguments: the home, the time, what the reader has seen, the actors whose turn a
 * pane's Chat saw open before ag stored it, a group's open apps -- each read when asked. */
export const CTX = {
  get home() {
    return state.home!;
  },
  get snapshot() {
    return snap();
  },
  now: () => Date.now() / 1000,
  get seenAt() {
    return seen.at;
  },
  opened: (a: Actor) => !!a.key && openedActor(a.key),
  apps: (gname: string) => gathererApps(gname),
} as unknown as Ctx<Gatherer, AppItem>;
const ctx = CTX as unknown as Ctx;

export { APP as APP_ITEM, appInfo, appItem, isApp as isAppItem };
export { appsFromHome, gathererApps, readApps, appsKnown } from "./group-apps";

// ---- tasks: what one holds, its lead, its name
export const taskById = (id: number | null | undefined): Task | null => HT.taskById(ctx, id) as Task | null;
export const taskOf = (a: Actor): number | null => HT.taskOf(ctx, a as never);
export const appTaskOf = (id: string): number | null => HT.appTaskOf(ctx, id);
export const taskMembers = (g: Gatherer, id: number): Actor[] => HT.taskMembers(ctx, g as never, id) as Actor[];
export const taskActors = (g: Gatherer, id: number): Actor[] => HT.taskActors(ctx, g as never, id) as Actor[];
export const taskLead = (g: Gatherer, id: number): Actor | null => HT.taskLead(ctx, g as never, id) as Actor | null;
export const taskApps = (g: Gatherer, id: number): AppItem[] => HT.taskApps(CTX, g, id);
export const taskName = (g: Gatherer, t: Task): string => HT.taskName(ctx, g as never, t as never);

// ---- an item: an actor or an app, what it is called, its state
export const actorOf = (g: Gatherer, c: string): Actor | null => HT.actorOf(g, c);
export const actorTitle = (a: Actor): string => HT.actorTitle(a as never);
export const appShown = (o: AppItem): string => HT.appShown(o as never);
export const appTitle = (o: AppItem): string => HT.appTitle(o as never);
export const isCoordinator = (a: Actor | null | undefined): boolean => HS.isCoordinator(a as never);
export const savedAs = (gname: string, a: Actor): string | null => HS.savedAs(ctx, gname, a as never);
/** An actor's status, as the list says it: what the page started first, a turn its harness opened before ag stored it,
 * then what data.py decided -- finished, done since the reader last looked. */
export const statusOf = (a: Actor): Status => HS.statusOf(ctx, a as never);
/** An app instance's state: its newest notification not seen; none, null. */
export const appStatusOf = (gname: string, id: string): Status | null => HS.appStatusOf(ctx, gname, id);

// ---- groups: their titles, their coordinator agents
export const titleOf = (g: Gatherer): string => HG.titleOf(g as never);
export const crewPlace = (node: string): string => HG.crewPlace(ctx, node);
/** The actor a group opens on, none chosen: the newest not closed, else the newest. */
export const firstAgent = (g: Gatherer): Actor | undefined =>
  g.agents.find((a) => a.status !== "closed") || g.agents[0];
/** A coordinator agent's name, where it is over everything (one over a node is named after it: crewPlace). */
export const CREW_GROUP = "Coordinator agent";
/** The harnesses a new actor can run on here. */
export const startable = (): string[] => (state.home?.harnesses || []).filter((h) => harness.runsHere(h));
/** The group an actor on its own runs under (ag runs every session in one): the shown actor's, else the latest active. */
export function aloneUnder(): Gatherer | null {
  const real = (state.home?.gatherers || []).filter((g) => !g.alone);
  const shown = state.selected && real.find((g) => g.name === state.selected![0]);
  return shown || [...real].sort((x, y) => (y.last || 0) - (x.last || 0))[0] || null;
}

/** An app's mark: small, beside a task's faces. */
export function appMarkOf(o: AppItem): HTMLElement {
  if (!o.app.mark) {
    const none = dom.el("span", { class: "t-app none", title: o.app.label });
    none.append(icons.strokeIcon(icons.ICONS.app, 12));
    return none;
  }
  return dom.el("img", {
    class: "t-app",
    src: `/apps/mark/${encodeURIComponent(o.app.name)}.svg`,
    alt: o.app.label,
    title: appTitle(o),
    draggable: "false",
  });
}
/** Item `k` of group `gname` an app's -> it, as last read (null: not one, or none open). */
export const appOfItem = (gname: string, k: string): AppItem | null =>
  isApp(k) ? appInfo(gname, k.slice(APP.length)) : null;
