// The LIST'S TREE as a browser test fakes it -- an app's in its own repository, or Lighthouse's own: the home's `nodes`
// and `items` (the platform's relationships/tree/nodes.ts, `listOf`; the page reads them with @lighthouse/ui/home/list),
// built here, and put where the page reads the tree.
//
//     nodes   each folder and task, and the list's top ("all") with a hidden mark: {id, kind, parent (the node it is
//             in; null: the list's top), name (a folder's or task's), hidden ("hidden" | "shown"; null: none), closed
//             (when a folder was closed; null: open), group? (a folder's own group setting: what starts in it gets)}
//     items   {item: the node it is under}: an actor by its channel, an app window as "app:<instance id>" (`appItem`);
//             an item in none, at the list's top
//
// One tree from the list's top, whatever group each item is in (step 35: a group has no node). Built -- each on the
// home, or a group's apps.list answer, it is given, changed: `inFolder` (a folder, and what is filed in it), `inTask` (a
// task, and the actors and app windows in it), `withNodes` (any nodes and items). Put: `treeAs` (set before the page opens) -- in the home the page follows and
// reads, and in every group's apps.list on its own connection, which carries the tree too, read at its `now`: the page
// takes whichever tree was read later and leaves the other, so a tree faked in one alone is replaced by the other's;
// and `treeNow` -- the tree as a change of it answers (tree.*'s `nodes`, `items`, `now`), for a test that answers one
// itself. Changed on the server, as the page changes it: `treeCall` -- one of the system tier's tree.* calls, made over a
// connection of the page's own (step 35: no route of the list's folders) -- for a test that arranges the real tree.
//
//     await treeAs(page, (tree) => inTask(tree, 99, [channel, appItem(KEY)]));   // an actor and its app one task
import type { Page } from "./pw";
import { appsListedAs, pageHomeAs, type PageHome } from "./connection";
import { GATHERER } from "./home";

export type NodeKind = "folder" | "task" | "all";
/** A node of the list's tree (module doc). */
export interface TreeNode {
  id: string;
  kind: NodeKind;
  parent: string | null;
  name: string;
  hidden: string | null;
  closed: string | null;
  group?: string;
  /** a folder's kept place among those beside it (step 35: the untie's); none, by name after those with one */
  pos?: number;
}
/** What carries the list's tree: the home, a group's apps.list answer, a change's answer. */
export interface Tree {
  nodes?: TreeNode[] | null;
  items?: Record<string, string> | null;
}
/** A node as a test gives it: its id, and what it says of the rest (a node there: the rest as it was; else as a new
 * one's: at the list's top, no name, no mark, open). */
export type NodeGiven = { id: string } & Partial<Omit<TreeNode, "id">>;

/** The list's top, as a node: a mark on the whole list ("hidden": the list's hidden part shown or not). */
export const TOP = "all";
export const folderNode = (n: number): string => `folder:${n}`;
export const taskNode = (n: number): string => `task:${n}`;
/** An app window, as an item: its instance's id. */
export const appItem = (instance: string): string => `app:${instance}`;

/** Node `id`'s kind, from the id. */
function kindOf(id: string): NodeKind {
  if (id === TOP) return "all";
  const numbered = /^(folder|task):\d+$/.exec(id);
  if (numbered) return numbered[1] as NodeKind;
  throw new Error(
    `not a node of the list's tree: ${JSON.stringify(id)} (folder:<n>, task:<n>, all)`,
  );
}

/** `tree` with `nodes` -- each in place of the one of its id there, what it leaves out as that one had it (none there:
 * as a new one has it, NodeGiven) -- and each item of `items` under the node it names (null: in none, at the list's
 * top); the same object, changed. */
export function withNodes<T extends Tree>(
  tree: T,
  nodes: NodeGiven[],
  items: Record<string, string | null> = {},
): T {
  const made = new Map((tree.nodes ?? []).map((n) => [n.id, n]));
  for (const given of nodes) {
    const was = made.get(given.id) ?? {
      id: given.id,
      kind: kindOf(given.id),
      parent: null,
      name: "",
      hidden: null,
      closed: null,
    };
    const said = Object.fromEntries(
      Object.entries(given).filter(([, v]) => v !== undefined),
    );
    made.set(given.id, { ...was, ...said });
  }
  tree.nodes = [...made.values()];
  const under = { ...(tree.items ?? {}) };
  for (const [item, node] of Object.entries(items))
    if (node === null) delete under[item];
    else under[item] = node;
  tree.items = under;
  return tree;
}

/** Whether `tree` has node `id`. */
const has = (tree: Tree, id: string): boolean =>
  (tree.nodes ?? []).some((n) => n.id === id);

/** `tree` with folder `n` -- in `parent` (a new one: at the list's top, by default), named `name` (a new one: "Folder
 * <n>"), closed at `closed` (null: open), what starts in it given `group` (none: its parent's) -- and `items` filed in
 * it. */
export function inFolder<T extends Tree>(
  tree: T,
  n: number,
  items: string[] = [],
  o: {
    parent?: string | null;
    name?: string;
    closed?: string | null;
    group?: string;
  } = {},
): T {
  const id = folderNode(n);
  const fresh = !has(tree, id);
  return withNodes(
    tree,
    [
      {
        id,
        parent: "parent" in o ? o.parent : fresh ? null : undefined,
        name: o.name ?? (fresh ? `Folder ${n}` : undefined),
        closed: o.closed,
        group: o.group,
      },
    ],
    Object.fromEntries(items.map((item) => [item, id])),
  );
}

/** `tree` with task `n` -- in `parent` (a new one: where its first item is, as the platform makes one, else at the
 * list's top), named `name` (a new one: "", the list names it by what is in it) -- and `items` in it: actors by their
 * channels, app windows as appItem(<instance id>). A task is where its items are: each under it. */
export function inTask<T extends Tree>(
  tree: T,
  n: number,
  items: string[],
  o: { parent?: string; name?: string } = {},
): T {
  const id = taskNode(n);
  const fresh = !has(tree, id);
  // (where its first item is: the node it is under -- one in a task, where that task is)
  let first: string | null = tree.items?.[items[0]] ?? null;
  if (first?.startsWith("task:"))
    first =
      (tree.nodes ?? []).find((node) => node.id === first)?.parent ?? null;
  return withNodes(
    tree,
    [
      {
        id,
        parent: o.parent ?? (fresh ? first : undefined),
        name: o.name ?? (fresh ? "" : undefined),
      },
    ],
    Object.fromEntries(items.map((item) => [item, id])),
  );
}

/** The platform's own origin, where the test's requests go (its baseURL). */
async function platformOrigin(page: Page): Promise<string> {
  return new URL((await page.request.get("/api/apps")).url()).origin;
}
/** The protocol the platform speaks, as its first hello said it (a refused one names it). */
let spoken = "1.0";
type Said = {
  hello?: { refused?: string; protocol?: string };
  reply?: number;
  value?: unknown;
  error?: string;
  message?: string;
};
/** A connection of the page's own (/_lighthouse/ws on the platform's origin, bound to no instance: the system tier's), its
 * hellos exchanged -- or null, its hello refused for its protocol (`spoken` then the platform's). */
function pageSocket(origin: string): Promise<WebSocket | null> {
  // (Node's WebSocket, undici's: an Origin of the page's own, as only the platform's page may open it)
  const Socket = WebSocket as unknown as new (
    url: string,
    init: { headers: Record<string, string> },
  ) => WebSocket;
  const ws = new Socket(`${origin.replace(/^http/, "ws")}/_lighthouse/ws`, {
    headers: { Origin: origin },
  });
  return new Promise((done, failed) => {
    ws.onerror = () =>
      failed(new Error(`the page's connection to ${origin} failed`));
    ws.onopen = () =>
      ws.send(
        JSON.stringify({
          hello: { protocol: spoken, library: "lighthouse-testing-e2e" },
        }),
      );
    ws.onmessage = (ev) => {
      const m = JSON.parse(String(ev.data)) as Said;
      if (!m.hello) return;
      ws.onmessage = null;
      if (m.hello.refused) {
        spoken = m.hello.protocol || spoken;
        ws.close();
        return done(null);
      }
      done(ws);
    };
  });
}
/** One of the system tier's calls (`call`: "tree.make", "tree.move", ...) made with `args` as the platform's own page
 * makes it -- over a connection of its own, closed after -- for a test that arranges the list's tree on the server:
 * -> its answer; refused, thrown with the platform's words. */
export async function treeCall(
  page: Page,
  call: string,
  args: Record<string, unknown> = {},
): Promise<unknown> {
  const origin = await platformOrigin(page);
  const ws = (await pageSocket(origin)) ?? (await pageSocket(origin));
  if (!ws)
    throw new Error(`the platform refused the page's protocol ${spoken}`);
  try {
    return await new Promise((done, failed) => {
      ws.onmessage = (ev) => {
        const m = JSON.parse(String(ev.data)) as Said;
        if (m.reply !== 1) return;
        if (m.error)
          failed(new Error(`${call}: ${m.error}: ${m.message || ""}`));
        else done(m.value);
      };
      ws.onclose = () =>
        failed(new Error(`${call}: the page's connection closed`));
      ws.send(JSON.stringify({ id: 1, call, args }));
    });
  } finally {
    ws.onclose = null;
    ws.close();
  }
}

/** What a test makes of a tree: changed in place (returning nothing), or another returned in its place. */
export type TreeChange = (tree: Tree) => Tree | void;
const made = <T extends Tree>(change: TreeChange, tree: T): T =>
  (change(tree) as T | undefined) ?? tree;

/** The list's tree the page reads, as `change` makes it (set before the page opens): in the home the page follows and
 * reads now (connection.ts's pageHomeAs; `still`: the home held still from its first, as a load reads it) and in every
 * group's apps.list on the page's own connection (appsListedAs), which carries the tree too, at its `now` (the
 * platform's, kept) -- the page takes the tree read later and leaves the other, so one faked in the home alone would be
 * replaced by the apps' list's. `change` is given each home and each answer whole: its other fields too. -> the
 * page's home (connection.ts's PageHome), for a test that changes it on. */
export async function treeAs(
  page: Page,
  change: TreeChange,
  o: { still?: boolean } = {},
): Promise<PageHome> {
  await appsListedAs(page, (got, group) =>
    group === undefined ? got : made(change, got),
  );
  return pageHomeAs(page, (home) => made(change, home), o);
}

/** The list's tree as a change of it answers it (tree.*'s `nodes`, `items`, `now`): the platform's now -- its home, as
 * the test's own request reads it -- as `change` makes it, at the platform's time now (a group's apps.list says it,
 * read as it is asked: the home may be a read shared from a moment before), so read after every tree the page has, and
 * taken in place of them. For a test that answers a change of the list itself (a held call's answer: holdCalls). */
export async function treeNow(
  page: Page,
  change: TreeChange = () => {},
): Promise<{ nodes: TreeNode[]; items: Record<string, string>; now: number }> {
  const home = (await (await page.request.get("/api/home")).json()) as Tree;
  const { now } = (await (
    await page.request.get(`/api/apps?gatherer=${encodeURIComponent(GATHERER)}`)
  ).json()) as { now: number };
  const tree = made(change, home);
  return { nodes: tree.nodes ?? [], items: tree.items ?? {}, now };
}
