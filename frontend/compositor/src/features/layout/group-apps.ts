// A GROUP'S APPS, as the page reads them (the apps' host's list of a group: its open instances, the agents attached to
// each, its tasks with them -- which an app is in): kept once for the page (core/model/home-read.ts), read again at most
// every APPS_READ ms (`now`: at once; -> once read), the page drawn again where they changed (home.ts's homeDrawn). Or
// taken from the home the page follows (its `instances`, each with its agents attached: appsFromHome), where it has
// them, without a read: a group's whose instance closed, a group's a tab's map shows before any of it is shown. Of a
// read and a home, the one read later on the server (its `now`) is kept. What the layout knows of a group's apps -- a
// task's panels, a tab's, an app's place -- it reads here. (The Sidebar takes its own from the home it follows.)
import { hasPanel } from "@lighthouse/ui/home/tasks";
import type { Apps, Instance } from "../../core/model/types";
import { appsKnown, appsRead, newerTree, tookApps, type Known } from "../../core/model/home-read";
import type { PageHome } from "../../core/page/types";
import { frames, renderAgents, snap, state } from "./common";
import type { AppItem } from "./types";
import * as appHost from "../apps/host";

const APPS_READ = 2000;

export { appsKnown };
/** Group `gname`'s apps read again (`now`: whatever the time since they were last). */
export function readApps(gname: string, now = false): Promise<void> {
  if (snap()) return Promise.resolve();
  // none found: none installed, or not read yet -- a reload's home can come first, a tab's apps then asked of a group
  // read as having none -- so asked again once they have been read
  if (!appHost.found().length)
    return appHost.loaded().then(() => (appHost.found().length ? readApps(gname, now) : undefined));
  if (!now && Date.now() - (appsRead.get(gname) || 0) < APPS_READ) return Promise.resolve();
  appsRead.set(gname, Date.now());
  return appHost
    .groupApps(gname)
    .then((answer) => {
      if (!answer || !state.home) return;
      const got = answer as Apps;
      const had = JSON.stringify([state.home.nodes || [], state.home.items || {}]);
      if (newerTree(got)) Object.assign(state.home, { nodes: got.nodes, items: got.items || {} }); // read with the apps
      const moved = had !== JSON.stringify([state.home.nodes || [], state.home.items || {}]);
      const changed = tookApps(gname, { instances: got.instances || [], attached: got.attached || {} }, got.now || 0);
      if (!moved && !changed) return;
      appsFollowHome(state.home as unknown as PageHome); // read before a move the home has since: where the home has it
      renderAgents();
    })
    .catch(() => {
      /* none known: none shown */
    });
}

/** Group `gname`'s apps as `home` has them: each of its `instances` in that group (by its `app_groups`), its agents
 * attached apart; null, a home without them (a platform before it had them). */
function appsOfHome(home: PageHome | null, gname: string): Known | null {
  const all = home && home.instances;
  if (!all) return null;
  const where = home.app_groups || {};
  const known: Known = { instances: [], attached: {} };
  for (const [id, one] of Object.entries(all)) {
    const { attached, ...instance } = one;
    if ((where[id] ?? instance.gatherer) !== gname) continue;
    known.instances.push({ ...instance, gatherer: gname } as Instance);
    known.attached[id] = attached || [];
  }
  return known;
}
/** Group `gname`'s apps taken from `home` (the page's, by default) where none were read since (module doc), the page
 * drawn again once it has taken it if they changed -> whether the home has them (false: read them). */
export function appsFromHome(gname: string, home: PageHome | null = state.home as PageHome | null): boolean {
  const known = snap() ? null : appsOfHome(home, gname);
  if (!known) return false;
  if (tookApps(gname, known, home!.now || 0)) queueMicrotask(() => renderAgents()); // (a home being taken: once it is)
  return true;
}
/** Whether the page's home says group `gname`'s instance `id` is closed: its `app_groups` (every open instance of the
 * groups the host has read, each by its group) lists others of that group, so has read it whole, and not this one -- and
 * no panel of the page's shows it (one opened a moment ago, the home not brought since). Not known -- a home without
 * them, or none of that group listed (not read yet: a home read as the host starts) -- not closed, so a tab keeps it. */
export function appClosed(gname: string, id: string): boolean {
  const where = (state.home as PageHome | null)?.app_groups;
  if (snap() || !where || where[id] !== undefined) return false;
  if (frames.apps.some((p) => p.instance.id === id)) return false;
  return Object.values(where).includes(gname);
}
/** The instances agent `channel` of group `gname` is attached to, as the page's home has them; null, a home without
 * them (read them: the apps' host's attachedTo). */
export function attachedHere(gname: string, channel: string): Instance[] | null {
  const known = appsOfHome(state.home as PageHome | null, gname);
  return known && known.instances.filter((i) => (known.attached[i.id] || []).includes(channel));
}

// The instances a home's `app_groups` has (the host's open ones), as the last home had them: one there then and not now
// was closed -- by its app itself (lighthouse's instances.close), another page, a group's merge -- and its group's apps
// taken from that home, or read again at once of a home without them (its panel, where one shows it, closed by its own
// stream's word: apps/host.ts's `closed`). Only what went from one home to the next: a home read as the host starts does
// not have every group's yet.
let groupsBefore: Record<string, string> | null = null;
export function appsGone(home: PageHome): void {
  const where = home && home.app_groups;
  if (!where) return;
  const before = groupsBefore;
  groupsBefore = { ...where };
  if (!before) return;
  const groups = new Set(
    Object.keys(before)
      .filter((id) => where[id] === undefined)
      .map((id) => before[id]),
  );
  for (const g of groups) if (appsKnown.has(g) && !appsFromHome(g, home)) void readApps(g, true);
}

/** Each app where the home says it is (its `app_groups`, the server's app host's: read with the actors): one read under
 * another group -- moved since with its task or folder -- taken over to that one, its agents with it. */
export function appsFollowHome(home: PageHome): void {
  const where = home && home.app_groups;
  if (!where) return;
  for (const [g, known] of [...appsKnown]) {
    const gone = (known.instances || []).filter((i) => where[i.id] !== undefined && where[i.id] !== g);
    if (!gone.length) continue;
    const ids = new Set(gone.map((i) => i.id)),
      attached = known.attached || {};
    appsKnown.set(g, {
      ...known,
      instances: known.instances.filter((i) => !ids.has(i.id)),
      attached: Object.fromEntries(Object.entries(attached).filter(([id]) => !ids.has(id))),
    });
    for (const i of gone) {
      const to = where[i.id],
        there = appsKnown.get(to) || { instances: [], attached: {} };
      appsKnown.set(to, {
        ...there,
        instances: [...(there.instances || []).filter((x) => x.id !== i.id), { ...i, gatherer: to }],
        attached: { ...(there.attached || {}), [i.id]: attached[i.id] || [] },
      });
    }
  }
}

/** An open instance as the page has it -- {app (its manifest), id, title, name (the user's), folder, inst} -- null: of an
 * app not found here, or one the page shows no instance of (@lighthouse/ui's `hasPanel`): one in a place of the screen's
 * own (its slot, a first party app's: always there, no item), or (step 25.3) one with no panel -- an agent's own
 * executor -- no box of a tab's map, no panel of its task's, its task's still. */
function appOf(i: Instance, gname: string): AppItem | null {
  const app = appHost.named(i.app);
  return app && hasPanel(app)
    ? ({
        app,
        id: i.id,
        title: i.title || "",
        name: i.name || "",
        folder: i.folder || null,
        group: gname,
        inst: i,
      } as AppItem)
    : null;
}
/** Group `gname`'s open apps, as last read. */
export const gathererApps = (gname: string): AppItem[] =>
  snap()
    ? []
    : ((appsKnown.get(gname) || { instances: [] }).instances || [])
        .map((i) => appOf(i, gname))
        .filter((o): o is AppItem => !!o);
/** One of them, by its instance's id; null: none open. */
export const appInfo = (gname: string, id: string): AppItem | null =>
  gathererApps(gname).find((o) => o.id === id) || null;
