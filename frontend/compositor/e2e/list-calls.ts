// The list's calls of the platform -- the system tier's (the Sidebar's list/calls.ts: tree.*, agents.save, rename,
// close and discard, apps.rename, sleep and close, home.seen), on the Sidebar's own connection (its frame's
// /_lighthouse/ws: panel-as.ts), and the page's own (/_lighthouse/ws: what the page itself makes of them, home.seen) --
// taken by the test (`listCalls`): each kept as it was made, in order -- {call, ...its arguments} -- and answered with
// what `answer` makes of it: a value (undefined: {}), PASS (passed on to the platform, its answer the page's), or
// thrown (refused: a Refused's kind, else "refused").
import type { Page } from "@playwright/test";
import { panelRouted } from "./panel-as";
import { appsListedAs, isPageOwn, pageHomeRouted, pageRouted, PASS, type CallGo } from "./test";

export { PASS };
/** A call of the list's as it was made: its name and its arguments, by name. */
export type Asked = { call: string } & Record<string, unknown>;
/** A refusal a call taken here is answered with (thrown by `answer`): its kind and why. */
export class Refused extends Error {
  constructor(
    public kind: string,
    message: string,
  ) {
    super(message);
  }
}
/** The calls the list makes of the platform. */
export const LIST_CALLS = /^tree\.|^agents\.(save|rename|close|discard)$|^apps\.(rename|sleep|close)$|^home\.seen$/;

/** The list's calls named by `which` (a pattern of their names: the list's own, LIST_CALLS, by default) taken here --
 * each kept, in order, and answered with what `answer` makes of it (module doc) -- the rest passed on. */
export async function listCalls(
  page: Page,
  answer: (asked: Asked) => unknown = () => ({}),
  which: RegExp = LIST_CALLS,
): Promise<Asked[]> {
  const asked: Asked[] = [];
  const take = (call: string, args: Record<string, unknown>, go: CallGo) => {
    if (!which.test(call)) return false;
    const made: Asked = { call, ...args };
    asked.push(made);
    void (async () => {
      try {
        const v = await answer(made);
        if (v === PASS) go.pass();
        else go.answer(v ?? {});
      } catch (e) {
        go.refuse(e instanceof Refused ? e.kind : "refused", String((e as Error).message || e));
      }
    })();
    return true;
  };
  (await panelRouted(page, "sidebar")).takers.push(take);
  (await pageRouted(page)).calls.push((call, args, go, url) => isPageOwn(url) && take(call, args, go));
  return asked;
}

type Loose = Record<string, unknown>;
type Open = Loose & { id: string; gatherer?: string; attached?: string[] };
/** `home` with its open instances (`instances`, each with its agents attached, in the group `app_groups` names) as a
 * group's apps' list would be changed by `change`: each group's made an answer of apps.list of it ({instances,
 * attached}, with the home's tree and `now`), changed, and put back -- what the list, and the page, take a group's apps
 * from (apps/sidebar/panel/src/list/apps.ts's appsFromHome; features/layout/group-apps.ts's). */
export function homeAppsAs(home: Loose, change: (got: Loose, group: string) => unknown): Loose {
  const all = (home.instances || {}) as Record<string, Open>;
  const where = (home.app_groups || {}) as Record<string, string>;
  const groups = new Set([
    ...((home.gatherers || []) as { name: string }[]).map((g) => g.name),
    ...Object.keys(all).map((id) => where[id] ?? all[id].gatherer ?? ""),
  ]);
  const instances: Record<string, Open> = {},
    groupOf: Record<string, string> = {};
  for (const g of groups) {
    if (!g) continue;
    const mine = Object.entries(all).filter(([id, i]) => (where[id] ?? i.gatherer) === g);
    const asked: Loose = {
      apps: [],
      broken: [],
      instances: mine.map(([, i]) => {
        const one: Open = { ...i, gatherer: g };
        delete one.attached; // (apart, in `attached`)
        return one;
      }),
      attached: Object.fromEntries(mine.map(([id, i]) => [id, i.attached || []])),
      nodes: home.nodes,
      items: home.items,
      now: home.now,
    };
    const got = (change(structuredClone(asked), g) || asked) as {
      instances?: Open[];
      attached?: Record<string, string[]>;
    };
    for (const i of got.instances || []) {
      if (instances[i.id]) continue; // (one in two groups' lists: the first's)
      const at = i.gatherer || g;
      instances[i.id] = {
        name: "",
        data: {},
        folder: null,
        title: "",
        ...i,
        gatherer: at,
        attached: (got.attached || {})[i.id] || [],
      };
      groupOf[i.id] = at;
    }
  }
  return { ...home, instances, app_groups: groupOf };
}

/** A group's apps as the list reads them (the Sidebar's apps.list of it) and the page does (the apps' host's apps.list of
 * it, on the page's own connection: its open instances, the agents attached to each, its tasks) changed on their way:
 * fn(answer, group) -> the answer -- and the open instances of the homes they follow, which they take each group's apps
 * from, changed as those answers are (homeAppsAs). */
export async function listAppsAs(page: Page, change: (got: Record<string, unknown>, group: string) => unknown) {
  const list = await panelRouted(page, "sidebar");
  list.replies.push((call, args, value) =>
    call === "apps.list" && typeof args.group === "string" && value && typeof value === "object"
      ? change(structuredClone(value) as Record<string, unknown>, args.group)
      : value,
  );
  list.change.push((home) => homeAppsAs(home, change));
  (await pageHomeRouted(page)).change.push((home) => homeAppsAs(home, change));
  await appsListedAs(page, (got, group) => (group === undefined ? got : change(got, group)));
}

/** A group's apps read slowly (the Sidebar's apps.list of it; the page's, on its own connection), each `ms` late. */
export async function appsSlow(page: Page, ms: number) {
  const late = (call: string, args: Record<string, unknown>, go: CallGo) => {
    if (call !== "apps.list" || typeof args.group !== "string" || !args.group) return false;
    setTimeout(() => go.pass(), ms);
    return true;
  };
  (await panelRouted(page, "sidebar")).takers.push(late);
  (await pageRouted(page)).calls.push((call, args, go, url) => isPageOwn(url) && late(call, args, go));
}

/** The apps found as the page reads them (the apps' host's apps.list of none, on the page's own connection) and as the
 * list does (the Sidebar's apps.list of none: every app found) changed on their way: fn(answer) -> the answer, its
 * `apps` the manifests. */
export async function appsFoundAs(page: Page, change: (got: { apps: Record<string, unknown>[] }) => unknown) {
  (await panelRouted(page, "sidebar")).replies.push((call, args, value) =>
    call === "apps.list" && args.group === undefined && value && typeof value === "object"
      ? change(structuredClone(value) as { apps: Record<string, unknown>[] })
      : value,
  );
  await appsListedAs(page, (got, group) => (group === undefined ? change(got) : got));
}
