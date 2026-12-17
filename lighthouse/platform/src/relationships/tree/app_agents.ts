// (DESIGN.md 44.8) THE APP AGENTS FOLDER: a folder of the list where every agent an app makes is filed -- its task (the
// app and its own agents, tasks.ts) put there as the app makes it, its [[agents]] as an instance opens or one its
// backend starts (agents.start: own_agents.ts's `declared` and `start`, through task_links.ts's `link` with `file`). An
// agent the user opens an app with (its manifest's [agent], the start menu's pick) is filed where it was started, as any
// agent the user starts. The list shows the app in its Apps part and the agents under Agents (the Sidebar), so where a
// task is filed is where its agents are: the reader may move them out of it like any agent, and they stay the app's.
//
//     app_agents_folder   one row: the folder's node. Gone (the reader deleted it): a new one made as the next app agent
//                         is filed; one at the list's top named so already (the reader's) taken as it.
//     app_agents_filed    a row each group whose app agents filed nowhere (their task at the list's top) were put in it,
//                         once (`migrate`, as its records are first read after the update: task_links.ts's `onLoad`)
//
// The folder is no group's (step 35: filing changes no one's group); it is first among the top's folders as it is made
// (its kept place, `pos`, below every other's), open, and opened again when an agent is filed in it.
import { DROP, has, type Store } from "../../shared/store.ts";
import { opened } from "./folders.ts";
import { APP_ITEM, folderNode, nodesOf, type Nodes, type Writer } from "./nodes.ts";

export const OWNER = "relationships";
/** the folder's name, as it is made */
export const APP_AGENTS = "App agents";
export const TABLES = ["app_agents_folder", "app_agents_filed"];

const FOLDER = `CREATE TABLE IF NOT EXISTS app_agents_folder (
    one  INTEGER PRIMARY KEY CHECK (one = 1),
    node TEXT NOT NULL
)`;
const FILED = `CREATE TABLE IF NOT EXISTS app_agents_filed (
    group_name TEXT PRIMARY KEY,
    at         TEXT NOT NULL
)`;

export class AppAgents {
  private store: Store;
  private nodes: Nodes;

  constructor(store: Store, now: () => number) {
    this.store = store;
    this.nodes = nodesOf(store, now);
    store.declare({ name: "app_agents_folder", owner: OWNER, statements: [FOLDER] });
    // (a group merged into another: the other's own mark stands)
    store.declare({ name: "app_agents_filed", owner: OWNER, statements: [FILED], merged: DROP });
  }

  /** The folder's node as kept, while it is there; null: none yet, or gone. */
  folder(): string | null {
    return this.store.reading((db) => {
      if (!db || !has(db, "app_agents_folder")) return null;
      const r = db.prepare("SELECT node FROM app_agents_folder WHERE one = 1").get() as { node: string } | undefined;
      if (!r) return null;
      const n = db.prepare("SELECT kind FROM nodes WHERE id = ?").get(r.node) as { kind: string } | undefined;
      return n && n.kind === "folder" ? r.node : null;
    });
  }

  /** The folder in `w`: the one kept, else the reader's at the list's top named so, else a new one there, first among
   * its folders -- kept, and open (the folders it is in too) -> its node. */
  private folderIn(w: Writer): string {
    const kept = w.db.prepare("SELECT node FROM app_agents_folder WHERE one = 1").get() as { node: string } | undefined;
    let node = kept && w.row(kept.node)?.kind === "folder" ? kept.node : null;
    if (node === null) {
      const top = w
        .snapshot()
        .inside(null)
        .filter((n) => n.kind === "folder");
      const named = top.find((n) => n.name.toLowerCase() === APP_AGENTS.toLowerCase());
      if (named) node = named.id;
      else {
        const places = top.map((n) => n.pos).filter((p): p is number => typeof p === "number");
        node = folderNode(w.next("folder"));
        w.put(node, {
          kind: "folder",
          parent: null,
          name: APP_AGENTS,
          at: w.at,
          closed: null,
          pos: places.length ? Math.min(...places) - 1 : 0,
        });
      }
      w.db
        .prepare(
          "INSERT INTO app_agents_folder (one, node) VALUES (1, ?) ON CONFLICT (one) DO UPDATE SET node = excluded.node",
        )
        .run(node);
    }
    opened(w, node);
    return node;
  }

  /** Task `task` (its node, "task:<n>") put in the folder -> whether it was: not while the tree waits to be untied
   * (a group's top is no place to make a folder in then). */
  file(task: string): boolean {
    return this.nodes.change(
      (w) => {
        if (w.tied() || w.row(task)?.kind !== "task") return false;
        w.moveTask(task, this.folderIn(w));
        return true;
      },
      TABLES,
      { evenWaiting: true },
    );
  }

  /** Whether group `gatherer`'s app agents were filed once already (`migrate`). */
  migrated(gatherer: string): boolean {
    return this.store.reading(
      (db) =>
        !!db &&
        has(db, "app_agents_filed") &&
        db.prepare("SELECT 1 FROM app_agents_filed WHERE group_name = ?").get(gatherer) !== undefined,
    );
  }

  /** Once for group `gatherer`: each of its tasks filed nowhere -- at the list's top -- holding an app and an agent put
   * in the folder, the group marked done (a task in a folder stays: the reader filed it there) -> how many were; -1:
   * not done, the tree waiting to be untied (done once it is). The folder made only for one to put in it. */
  migrate(gatherer: string): number {
    if (this.migrated(gatherer)) return 0;
    return this.nodes.change(
      (w) => {
        if (w.tied()) return -1;
        if (w.db.prepare("SELECT 1 FROM app_agents_filed WHERE group_name = ?").get(gatherer)) return 0;
        w.db.prepare("INSERT INTO app_agents_filed (group_name, at) VALUES (?, ?)").run(gatherer, w.at);
        const s = w.snapshot();
        const loose = [...s.nodes.values()]
          .filter((n) => n.kind === "task" && n.grp === gatherer && n.parent === null)
          .filter((n) => {
            const items = w.itemsIn(n.id);
            return items.some((x) => x.startsWith(APP_ITEM)) && items.some((x) => !x.startsWith(APP_ITEM));
          })
          .map((n) => n.id)
          .sort();
        if (!loose.length) return 0;
        const at = this.folderIn(w);
        for (const t of loose) w.moveTask(t, at);
        return loose.length;
      },
      TABLES,
      { evenWaiting: true },
    );
  }
}
