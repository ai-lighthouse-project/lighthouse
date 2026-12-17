// The list's tree as the specs fake it: the home's `nodes` and `items` (@lighthouse/ui/home/list) made again from the views
// the home once had in their place (`listViews`: the one tree from the list's top -- its folders and what is filed in
// them -- its tasks, its hidden marks) as a test changes them (`withViews`) -- in a home it fakes, and wherever else the
// tree comes, read on the platform at its `now`: a group's apps' list (`appsTreeAs`) and a change's answer (`treeNow`,
// the shipped helpers' own: lighthouse/testing/e2e/tree.ts, where an app's tests build the tree as its nodes instead). The
// page and the list take a tree read after the one they have in its place, and leave one read before (seen.ts's
// takeTree): a home's, read before the apps' list they read last, is left -- so a test that fakes the tree in the home
// fakes it there too. (`filedAlso`: the views with folders added and items filed, the rest as they were.)
import type { Page } from "@playwright/test";
import { listFrom, listViews, type ListHome, type ListViews } from "@lighthouse/ui/home/list";
import { treeNow as treeNowOf } from "../../../lighthouse/testing/e2e/tree";
import { listAppsAs } from "./list-calls";

export { listFrom, listViews, type ListViews };
/** What a test makes of a tree's views: the views given, each in place of the one there -- or, a function, made of the
 * views there (read anew each time: a test's state as it is then). */
export type ViewsChange = Partial<ListViews> | ((had: ListViews) => Partial<ListViews>);

/** `home` -- a home, or an answer carrying the list's tree (apps.list of a group) -- with its tree (`nodes`, `items`)
 * made again from its views as `change` makes them, the other views as they were; the same object, changed. */
export function withViews<H>(home: H, change: ViewsChange): H {
  const h = home as ListHome & Record<string, unknown>;
  const had = listViews(h);
  const made = listFrom({ ...had, ...(typeof change === "function" ? change(had) : change) });
  h.nodes = made.nodes;
  h.items = made.items;
  return home;
}

/** A group's apps' list -- the Sidebar's apps.list of it, and the page's on its own connection -- with the list's tree in
 * it changed as `change` makes it (withViews): as the test changes the home's (set before the page opens). */
export const appsTreeAs = (page: Page, change: ViewsChange): Promise<void> =>
  listAppsAs(page, (got) => withViews(got, change));

/** The list's tree as a change of it answers it (tree.*'s `nodes`, `items`, `now`): the platform's as it is now, its
 * views as `change` makes them -- read after every tree the page and the list have, so taken in place of theirs. For a
 * test that answers the change itself. (The shipped helpers' treeNow, lighthouse/testing/e2e/tree.ts, which an app's own
 * tests build the tree with as nodes.) */
export const treeNow = (page: Page, change: ViewsChange) => treeNowOf(page, (tree) => withViews(tree, change));

/** The views `had` with `folders` added (each in place of one of its id) and `filed` filed as it says (null: at the
 * list's top), the rest as they were -- for a ViewsChange that adds to the tree the platform has. */
export function filedAlso(
  had: ListViews,
  folders: ListViews["tree"]["folders"],
  filed: Record<string, number | null> = {},
): Partial<ListViews> {
  const ids = new Set(folders.map((f) => f.id));
  const now: Record<string, number> = { ...had.tree.filed };
  for (const [item, at] of Object.entries(filed))
    if (at === null) delete now[item];
    else now[item] = at;
  return { tree: { folders: [...had.tree.folders.filter((f) => !ids.has(f.id)), ...folders], filed: now } };
}
