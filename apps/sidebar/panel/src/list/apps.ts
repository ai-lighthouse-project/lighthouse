// THE APPS of each gatherer: its open instances, and the agents attached to each -- taken from the home the Sidebar
// follows (its `instances`, each with its agents attached, in the group its `app_groups` says), which home.watch sends
// again only as they change (appsFromHome); read of the host (apps.list of the group: with the list's tree, and every
// app's manifest) only where the list needs them at once -- after its own act: an app opened into a task, taken out,
// renamed (`now`; -> once read) -- or of a home without them (a platform before it had them), as the list is drawn, at
// most every APPS_READ ms. Of a home and a read, the one read later on the server (its `now`) is kept: a home read before
// an act's read does not undo it. The list drawn again where they changed.
import type { Apps, Instance } from "../core/api/types";
import { as } from "./calls";
import { L, S, inPane, snap, type PageHome } from "./link";
import { renderAgents } from "./list";
import { takeTree } from "./seen";
import { hasPanel } from "./tasks";
import type { AppItem } from "./types";

/** An instance of an app, as the host lists it. */
export type { Instance } from "../core/api/types";
/** What the list knows of a gatherer's apps: its instances, and the agents attached to each. */
export interface Known {
  instances: Instance[];
  attached: Record<string, string[]>;
}
const APPS_READ = 2000;
export const appsKnown = new Map<string, Known>();
const appsRead = new Map<string, number>();
/** When each group's apps known were read on the server (a home's or a read's `now`): one read before is not taken. */
const appsAt = new Map<string, number>();
/** Group `gname`'s apps, read on the server at `at`, taken -- unless those known were read later -> whether they changed. */
function took(gname: string, known: Known, at: number): boolean {
  if (at < (appsAt.get(gname) || 0)) return false;
  appsAt.set(gname, at);
  const is = JSON.stringify(known);
  if (JSON.stringify(appsKnown.get(gname) || null) === is) return false;
  appsKnown.set(gname, JSON.parse(is) as Known);
  return true;
}
export function readApps(gname: string, now = false): Promise<void> {
  if (inPane() || snap()) return Promise.resolve();
  // none found: none installed, or not read yet -- a reload's home can come first, a tab's apps then asked of a list
  // read as having none -- so asked again once they have been read
  if (!L.appHost.found().length)
    return L.appHost.loaded().then(() => (L.appHost.found().length ? readApps(gname, now) : undefined));
  if (!now && Date.now() - (appsRead.get(gname) || 0) < APPS_READ) return Promise.resolve();
  appsRead.set(gname, Date.now());
  return L.appHost
    .groupApps(gname)
    .then((answer) => {
      if (!answer) return;
      const got = as<Apps>(answer);
      const state = S();
      const had = JSON.stringify([state.home!.nodes || [], state.home!.items || {}]);
      takeTree(got); // the list's tree as it was read with the apps, unless the page's is newer
      const moved = had !== JSON.stringify([state.home!.nodes || [], state.home!.items || {}]);
      const changed = took(gname, { instances: got.instances || [], attached: got.attached || {} }, got.now || 0);
      if (!moved && !changed) return;
      appsFollowHome(state.home!); // read before a move the home has since: where the home has it
      renderAgents();
    })
    .catch(() => {
      /* none known: none shown */
    });
}
/** Each group's apps as `home` has them (its `instances`, each in the group its `app_groups` says, its agents attached
 * apart), taken where none were read later (module doc) -> whether the home has them: false, a home without them (read
 * then as the list is drawn, and again as one opens or closes: appsGone). */
export function appsFromHome(home: PageHome): boolean {
  const all = home && home.instances;
  if (!all || inPane() || snap()) return false;
  const where = home.app_groups || {};
  const none = (): Known => ({ instances: [], attached: {} });
  const by = new Map<string, Known>([...appsKnown.keys()].map((g) => [g, none()])); // (one none now: emptied)
  for (const g of home.gatherers) by.set(g.name, none());
  for (const [id, one] of Object.entries(all)) {
    const { attached, ...instance } = one;
    const g = where[id] ?? instance.gatherer;
    if (!by.has(g)) by.set(g, none());
    const known = by.get(g)!;
    known.instances.push({ ...instance, gatherer: g } as Instance);
    known.attached[id] = attached || [];
  }
  for (const [g, known] of by) took(g, known, home.now || 0);
  return true;
}
// (Of a home without `instances`: appsFromHome takes a home's own.) The instances a home's `app_groups` has (the host's
// open ones), as the last home had them: one there then and not now was closed -- by its app itself (lighthouse's
// instances.close), another page, a group's merge -- and its group's apps are read again at once, its row gone as the
// reader's × makes it go (its panel, where one shows it, closed by its own stream's word: apps/host.ts's `closed`); one
// there now and not then was opened -- by the page (an intent, a link), an agent, another page -- and its group's apps
// read again at once too, its row there as it opens (not once the list is next drawn more than APPS_READ after its last
// read). Only what went from one home to the next: a home read as the host starts does not have every group's yet.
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
  for (const g of groups) if (appsKnown.has(g)) void readApps(g, true);
  const came = new Set(
    Object.keys(where)
      .filter((id) => before[id] === undefined)
      .map((id) => where[id]),
  );
  for (const g of came) if (g && !groups.has(g) && home.gatherers.some((x) => x.name === g)) void readApps(g, true);
}
// Each app where the home says it is (its `app_groups`, the server's app host's: read with the actors): one read under
// another group -- moved since with its task or folder -- taken over to that one, its agents with it. Else the list
// draws it twice for a moment: in its task in the new group, and alone in the old one, as last read there.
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
// an open instance as the list has it -- {app (its manifest), id, title, name (the user's), folder, inst} -- null: of an
// app not found here, or one the list shows no instance of (`hasPanel`): (1.4) one in a place of the screen's own (its
// slot, a first party app's), there always; (step 25.3) one with no panel -- an agent's own executor -- its task's still
function appOf(i: Instance, gname: string): AppItem | null {
  const app = L.appHost.named(i.app);
  return app && hasPanel(app)
    ? {
        app,
        id: i.id,
        title: i.title || "",
        detail: i.detail || "",
        name: i.name || "",
        folder: i.folder || null,
        group: gname,
        inst: i,
      }
    : null;
}
export const gathererApps = (gname: string): AppItem[] =>
  inPane() || snap()
    ? []
    : ((appsKnown.get(gname) || { instances: [] }).instances || [])
        .map((i) => appOf(i, gname))
        .filter((o): o is AppItem => !!o);
export const appInfo = (gname: string, id: string): AppItem | null =>
  gathererApps(gname).find((o) => o.id === id) || null;
