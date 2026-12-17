// The test home's folders as the server keeps them (the list's one tree: step 35), for the folder tests (folders.spec.ts,
// rail-move.spec.ts, folder-close.spec.ts): read, made with the page's own tree.* calls (lighthouse/testing/e2e's
// treeCall), and all taken away again after a test.
import type { Page } from "@playwright/test";
import { listViews, type ListHome } from "@lighthouse/ui/home/list";
import { treeCall } from "../../../lighthouse/testing/e2e/tree";
import { GATHERER } from "./home";

type Home = ListHome & {
  gatherers: { name: string; agents: { harness?: string; channel: string }[] }[];
  app_groups?: Record<string, string>;
  saved?: Record<string, Record<string, string>>;
};
export const homeOf = async (page: Page) => (await (await page.request.get("/api/home")).json()) as Home;
/** The list's folders and what is filed in them, read from the home's tree (its `nodes` and `items`). */
export const treeOf = async (page: Page) => listViews(await homeOf(page)).tree;
/** Where each of `items` is filed: {item: folder id}, one at the list's top left out -- what a test moved, whatever
 * else earlier tests on this platform left filed. */
export async function filedOf(page: Page, items: string[]): Promise<Record<string, number>> {
  const filed = (await treeOf(page)).filed;
  return Object.fromEntries(items.filter((i) => i in filed).map((i) => [i, filed[i]]));
}
/** The id of a folder made in `parent` (null: the list's top), as the page makes one (tree.make). */
export async function newFolder(page: Page, name: string, parent: number | null = null): Promise<number> {
  const got = (await treeCall(page, "tree.make", { name, parent: parent === null ? "all" : `folder:${parent}` })) as {
    made: string;
  };
  return Number(got.made.split(":")[1]);
}
/** Items of group `group` filed in folder `id` (null: the list's top), as a drop files them (tree.move). */
export const fileIn = (page: Page, group: string, items: string[], id: number | null) =>
  treeCall(page, "tree.move", { to: id === null ? "all" : `folder:${id}`, items, group });
/** The test group's own folder -- what its box became at step 35's untie (the home's `became`): the test home's
 * folder "demo", holding its actors, what starts in it demo's. */
export async function groupFolder(page: Page): Promise<number> {
  const g = (await homeOf(page)).gatherers.find((x) => x.name === GATHERER) as { became?: string } | undefined;
  const id = Number((g?.became || "").split(":")[1]);
  if (!id) throw new Error(`${GATHERER} became no folder`);
  return id;
}
/** The tree as the test home has it to begin with: no folder but the test group's own (groupFolder), the test group's
 * actors in it, every other item at the list's top -- whatever a test made, moved or deleted. */
export async function noFolders(page: Page) {
  const own = await groupFolder(page);
  for (const f of (await treeOf(page)).folders)
    if (f.id !== own) await treeCall(page, "tree.remove", { node: `folder:${f.id}` }).catch(() => {}); // (in one gone)
  const home = await homeOf(page);
  const tree = listViews(home).tree;
  const own_ = tree.folders.find((f) => f.id === own);
  if (own_ && own_.parent !== null) await treeCall(page, "tree.move", { to: "all", nodes: [`folder:${own}`] });
  const groupOf = new Map<string, string>();
  for (const g of home.gatherers) for (const a of g.agents) groupOf.set(a.channel, g.name);
  for (const [id, g] of Object.entries(home.app_groups || {})) groupOf.set(`app:${id}`, g);
  const by = new Map<string, string[]>();
  for (const item of Object.keys(tree.filed)) {
    const g = groupOf.get(item);
    if (g && g !== GATHERER) by.set(g, [...(by.get(g) || []), item]);
  }
  for (const [g, items] of by) await fileIn(page, g, items, null);
  const mine = home.gatherers.find((g) => g.name === GATHERER)?.agents.map((a) => a.channel) ?? [];
  const away = mine.filter((c) => tree.filed[c] !== own);
  if (away.length) await fileIn(page, GATHERER, away, own);
}
/** The channel of the test gatherer's actor run by `harness`. */
export async function channelOf(page: Page, harness: string) {
  const g = (await homeOf(page)).gatherers.find((x) => x.name === GATHERER)!;
  return g.agents.find((a) => a.harness === harness)!.channel;
}
