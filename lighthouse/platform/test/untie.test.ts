// S2 of step 35's untie (tree/untie.ts, nodes.ts's version 4 and `untie`): the list kept as before it -- each group
// a node, its box -- made folders, tasks and items alone: on a file from before (version 3), the untie marked pending
// and the titles carried over; the tree read untied before it is done; done once, in one transaction, the file copied
// right before; nothing half done when it fails; a new file never tied.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { DatabaseSync } from "node:sqlite";
import { Store, version } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { nodesOf, Snapshot, UNTIE_BACKUP, type NodeRow } from "../src/relationships/tree/nodes.ts";
import { untie, type Members } from "../src/relationships/tree/untie.ts";
import { listOf } from "../src/relationships/tree/list_tree.ts";
import { Tasks } from "../src/relationships/tasks.ts";
import { FolderError } from "../src/relationships/errors.ts";
import { CoordinatorOver } from "../src/relationships/titles.ts";
import { Kept } from "../src/relationships/tree/storage.ts";
import { untieAtStart } from "../src/relationships/tree/untie_inputs.ts";
import type { Agents } from "../src/relationships/agent_calls.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxu-")));
let n = 0;

/** A lighthouse.db as version 3 left it: groups g (titled "Lab", a folder Paper with Figs in it, a task, an app at its
 * top), h (placed in g's Paper, hidden), q (quiet, no node), start group "default" (a task and a folder), an actor on
 * its own placed in Paper, a folder of groups Shelf at the top. */
function versionThree(file: string): void {
  const db = new DatabaseSync(file);
  db.exec(`CREATE TABLE nodes (id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, name TEXT NOT NULL DEFAULT '',
    hidden TEXT, closed TEXT, at TEXT NOT NULL, changed REAL, grp TEXT)`);
  db.exec("CREATE TABLE items (item TEXT PRIMARY KEY, node TEXT NOT NULL, at TEXT NOT NULL)");
  db.exec("CREATE TABLE node_numbers (kind TEXT PRIMARY KEY, last INTEGER NOT NULL)");
  db.exec("CREATE TABLE coordinator_over (agent TEXT PRIMARY KEY, over TEXT NOT NULL)");
  const put = db.prepare("INSERT INTO nodes (id, kind, parent, name, hidden, at) VALUES (?, ?, ?, ?, ?, 't0')");
  put.run("group:g", "group", null, "Lab", null);
  put.run("folder:1", "folder", "group:g", "Paper", null);
  put.run("folder:2", "folder", "folder:1", "Figs", null);
  put.run("group:h", "group", "folder:1", "", "hidden");
  put.run("task:1", "task", "group:g", "a task", null);
  put.run("folder:3", "folder", "group:default", "Notes", null);
  put.run("task:2", "task", "group:default", "", null);
  put.run("folder:4", "folder", null, "Shelf", null);
  put.run("group:self:s1", "group", "folder:1", "", null);
  const item = db.prepare("INSERT INTO items (item, node, at) VALUES (?, ?, 't0')");
  for (const [i, node] of [
    ["c1", "folder:2"], // in g's Figs
    ["c2", "task:1"],
    ["app:a2", "task:1"], // g's task
    ["app:a1", "group:g"], // an app at g's top
    ["d1", "task:2"],
    ["d2", "task:2"],
    ["x9", "folder:99"], // a folder gone
    ["h2", "folder:2"], // h's actor, a guest in g's Figs
  ])
    item.run(i, node);
  db.prepare("INSERT INTO node_numbers (kind, last) VALUES ('folder', 7), ('task', 2)").run();
  db.prepare("INSERT INTO coordinator_over (agent, over) VALUES ('k1', 'groups:4'), ('k2', 'folder:1')").run();
  db.exec("PRAGMA user_version = 3");
  db.close();
}

const MEMBERS: Members = new Map([
  ["g", [["c1"], ["c2"], ["c3", "c3-old"], ["x9"], ["app:a1"], ["app:a2"]]],
  ["h", [["h1"], ["h2"]]],
  ["q", [["q1"]]],
  ["default", [["d1"], ["d2"], ["d3"]]],
  ["self:s1", [["s1"]]],
]);

function home(before?: (file: string) => void): Store {
  const dir = path.join(tmp, `home${++n}`);
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, "lighthouse.db");
  before?.(file);
  const store = new Store(file, open);
  nodesOf(store, () => 1000);
  new CoordinatorOver(store); // (its table declared, as relationships/ has it)
  return store;
}

const rows = (s: Snapshot) =>
  [...s.nodes.values()]
    .map((r: NodeRow) => [r.id, r.kind, r.parent, r.name, r.hidden, r.grp])
    .sort((a, b) => String(a[0]).localeCompare(String(b[0])));
const items = (s: Snapshot) => Object.fromEntries([...s.items.values()].map((i) => [i.item, i.node]));

describe("the untie (S2 of step 35)", () => {
  it("marks a file from before pending at version 4, its titles carried over; a new file never", () => {
    const old = home(versionThree);
    old.upgrade();
    assert.equal(
      old.reading((db) => version(db as DatabaseSync)),
      4,
    );
    const nodes = nodesOf(old);
    assert.equal(nodes.tied(), true);
    assert.deepEqual([...nodes.kept().titles], [["g", "Lab"]]);
    const fresh = home();
    nodesOf(fresh).change((w) => w.put("folder:1", { kind: "folder", parent: null, name: "A" }));
    assert.equal(nodesOf(fresh).tied(), false, "a new file is made untied");
  });

  it("makes each group's box a folder in its place, everything in it there, nothing of a group left", () => {
    const store = home(versionThree);
    store.upgrade();
    const raw = nodesOf(store).kept();
    const u = untie(raw, { members: MEMBERS, start: "default", at: "t1", quiet: new Set(["q"]) });
    assert.deepEqual(
      [...u.folders],
      [
        ["g", "folder:8"],
        ["h", "folder:9"],
        ["q", "folder:10"],
      ],
    );
    assert.deepEqual(rows(u.tree), [
      ["folder:1", "folder", "folder:8", "Paper", null, null],
      ["folder:10", "folder", null, "q", "hidden", "q"], // quiet: hidden, as the list hid it
      ["folder:2", "folder", "folder:1", "Figs", null, null],
      ["folder:3", "folder", null, "Notes", null, null], // the start group's: at the top
      ["folder:4", "folder", null, "Shelf", null, null],
      ["folder:8", "folder", null, "Lab", null, "g"], // its title, its group setting the group
      ["folder:9", "folder", "folder:1", "h", "hidden", "h"], // where it was placed, its mark kept
      ["task:1", "task", "folder:8", "a task", null, "g"],
      ["task:2", "task", null, "", null, "default"],
    ]);
    assert.deepEqual(items(u.tree), {
      c1: "folder:2",
      c2: "task:1",
      "app:a2": "task:1",
      "app:a1": "folder:8",
      d1: "task:2",
      d2: "task:2",
      h2: "folder:2", // a guest stays where it is filed
      s1: "folder:1", // on its own, where its node was
      c3: "folder:8", // at g's top: in g's folder
      x9: "folder:8", // its folder gone: where its group's go
      h1: "folder:9",
      q1: "folder:10",
    });
    assert.equal(u.tree.numbers.get("folder"), 10);
    for (const r of u.tree.nodes.values()) assert.ok(!String(r.parent).startsWith("group:"));
  });

  it("keeps the order the list drew the boxes in: kept places, the home's group order, not names", () => {
    const store = home(versionThree);
    store.upgrade();
    const nodes = nodesOf(store);
    // the home lists q before g: the list drew q's box above g's, so its folder stays above, whatever their names
    const members: Members = new Map([...MEMBERS].sort(([a], [b]) => (a === "q" ? -1 : b === "q" ? 1 : 0)));
    nodes.know(members, "default", new Set());
    assert.ok(nodes.untie());
    const pos = (s: Snapshot) =>
      Object.fromEntries([...s.nodes.values()].filter((r) => r.pos != null).map((r) => [r.name, r.pos]));
    assert.deepEqual(pos(nodes.kept()), {
      // the top: the start group's own folder, the folder of groups, then the groups' in the home's order
      Notes: 1,
      Shelf: 2,
      q: 3,
      Lab: 4,
      // in g's Paper: its own folder, then the group placed there
      Figs: 5,
      h: 6,
    });
    const top = (n: ReturnType<typeof listOf>["nodes"]) =>
      n.filter((x) => x.kind === "folder" && x.parent === null).map((x) => [x.name, x.pos ?? null]);
    // a folder made after has no place: after the kept ones, by name; one moved or renamed keeps its own
    nodes.change((w) => {
      w.put("folder:20", { kind: "folder", parent: null, name: "Zed" });
      w.put("folder:21", { kind: "folder", parent: null, name: "Aardvark" });
      w.put("folder:8", { name: "A lab" });
    });
    assert.deepEqual(top(listOf(nodes.kept()).nodes), [
      ["Notes", 1],
      ["Shelf", 2],
      ["q", 3],
      ["A lab", 4],
      ["Aardvark", null],
      ["Zed", null],
    ]);
    assert.deepEqual(
      listOf(nodes.kept())
        .nodes.filter((x) => x.parent === "folder:1")
        .map((x) => x.name),
      ["Figs", "h"],
    );
  });

  it("gives a version 3 file's nodes their kept places' column, none set", () => {
    const store = home(versionThree);
    store.upgrade();
    const cols = store.reading((db) =>
      (db as DatabaseSync)
        .prepare("PRAGMA table_info(nodes)")
        .all()
        .map((r) => String((r as { name: string }).name)),
    );
    assert.ok(cols.includes("pos"));
    assert.deepEqual(
      [...nodesOf(store).kept().nodes.values()].filter((r) => r.pos != null),
      [],
      "none set until the untie",
    );
  });

  it("is read untied before it is done, then done once: in one transaction, the file copied right before", () => {
    const store = home(versionThree);
    store.upgrade();
    const nodes = nodesOf(store);
    assert.throws(() => nodes.change(() => null), FolderError, "nothing changed while its members are not known");
    nodes.know(MEMBERS, "default", new Set(["q"]));
    const before = nodes.read();
    assert.equal(before.tied, false);
    assert.equal(nodes.kept().tied, true, "still kept as it was");
    assert.equal(nodes.became().get("g"), "folder:8");
    const done = nodes.untie();
    assert.ok(done);
    assert.ok(fs.existsSync(store.file + UNTIE_BACKUP), "copied right before");
    const kept = new DatabaseSync(store.file + UNTIE_BACKUP, { readOnly: true });
    assert.equal((kept.prepare("SELECT count(*) AS n FROM nodes WHERE kind = 'group'").get() as { n: number }).n, 3);
    kept.close();
    const after = nodes.kept();
    assert.equal(after.tied, false);
    assert.deepEqual(rows(after), rows(before), "the tree as it was read before");
    assert.deepEqual(items(after), items(before));
    assert.deepEqual([...nodes.became()].sort(), [
      ["g", "folder:8"],
      ["h", "folder:9"],
      ["q", "folder:10"],
    ]);
    const overs = store.reading((db) =>
      (db as DatabaseSync).prepare("SELECT agent, over FROM coordinator_over ORDER BY agent").all(),
    );
    assert.deepEqual(
      overs.map((r) => ({ ...r })),
      [
        { agent: "k1", over: "folder:4" }, // a folder of groups': its folder
        { agent: "k2", over: "folder:1" },
      ],
    );
    assert.equal(nodes.untie(), null, "again: nothing");
    nodes.change((w) => w.put("folder:11", { kind: "folder", parent: null, name: "New" }));
    assert.equal(nodes.kept().nodes.get("folder:11")?.name, "New", "changed once untied");
  });

  it("leaves nothing half done when the transaction fails, and is done the next time", () => {
    const store = home(versionThree);
    store.upgrade();
    store.transaction("relationships", ["items"], (db) =>
      db.exec("CREATE TRIGGER boom BEFORE INSERT ON items WHEN NEW.item = 'q1' BEGIN SELECT RAISE(ABORT, 'boom'); END"),
    );
    const nodes = nodesOf(store);
    const was = nodes.kept();
    nodes.know(MEMBERS, "default");
    assert.throws(() => nodes.untie(), /boom/);
    const now = nodes.kept();
    assert.equal(now.tied, true, "still to be done");
    assert.deepEqual(rows(now), rows(was), "the tree as it was");
    assert.deepEqual(items(now), items(was));
    store.transaction("relationships", ["items"], (db) => db.exec("DROP TRIGGER boom"));
    assert.ok(nodes.untie());
    assert.equal(nodes.tied(), false);
  });
  it("waits while the agent service cannot read a group whole, then unties with every member", async () => {
    const store = home(versionThree);
    store.upgrade();
    const kept = new Kept(store, () => 1000);
    const said: string[] = [];
    let busy = 2; // (the first two reads: g's log busy)
    const agents = {
      homeAgents: async () => ({
        gatherers: [...MEMBERS].map(([name, m]) =>
          name === "g" && busy-- > 0
            ? { name, agents: [], last: null, error: "database is locked" }
            : { name, agents: m.map((k) => ({ channel: k[0] })) },
        ),
      }),
    } as unknown as Agents;
    const r = {
      kept,
      agents,
      startGroup: async () => "default",
      instances: { instancesOf: async () => [], groups: () => new Map<string, string>() },
      marks: { saved: () => ({}) },
      ring: () => undefined,
    };
    assert.equal(await untieAtStart(r, (l) => said.push(l), 1, 1), false, "one try, g unread: not done");
    assert.match(said.join("\n"), /could not read the group g \(database is locked\).*tried again at the next start/);
    assert.equal(kept.nodes.tied(), true, "kept as it was");
    kept.nodes.failed = null; // (the next start)
    assert.equal(await untieAtStart(r, (l) => said.push(l), 3, 1), true, "done once g reads whole");
    assert.equal(kept.nodes.kept().items.get("c3")?.node, "folder:8", "g's member with no row: in its folder");
  });

  it("while it waits on a group it can't read: the list read with what was, tasks still made, filing refused saying why", async () => {
    const store = home(versionThree);
    store.upgrade();
    const kept = new Kept(store, () => 1000);
    const tasks = new Tasks(store, () => 1000);
    const said: string[] = [];
    const agents = {
      homeAgents: async () => ({
        gatherers: [...MEMBERS].map(([name, m]) =>
          name === "h"
            ? { name, agents: [], last: null, error: "database is locked" }
            : { name, agents: m.map((k) => ({ channel: k[0] })) },
        ),
      }),
    } as unknown as Agents;
    const r = {
      kept,
      agents,
      startGroup: async () => "default",
      instances: { instancesOf: async () => [], groups: () => new Map<string, string>() },
      marks: { saved: () => ({}) },
      ring: () => undefined,
    };
    const nodes = kept.nodes;
    assert.equal(nodes.waits(), null, "within the start's minute: nothing said");
    assert.equal(await untieAtStart(r, (l) => said.push(l), 2, 1), false);
    const w = nodes.waits();
    assert.equal(w?.state, "waiting");
    assert.match(String(w?.why), /could not read the group h \(database is locked\)/);
    assert.match(String(w?.log), /logs\/platform\.log$/);
    assert.equal(
      w?.log,
      path.join(path.dirname(store.file), "logs", "platform.log"),
      "a whole home's: beside lighthouse.db",
    );
    nodes.log = "/h/logs/platform.log"; // (step 42: an instance's lighthouse.db is its server's; main.ts names its log)
    assert.equal(nodes.waits()?.log, "/h/logs/platform.log");
    nodes.log = null;
    // the list read with the groups that were: g's member with no row in g's folder, as after the untie
    assert.equal(nodes.read().items.get("c3")?.node, "folder:8");
    // a folder made or something filed: refused, saying which group and where the log is
    assert.throws(
      () => nodes.change((w2) => w2.put("folder:30", { kind: "folder", parent: null, name: "New" })),
      (e: Error) =>
        e instanceof FolderError && /could not read the group h/.test(e.message) && /platform\.log/.test(e.message),
    );
    // an agent's own executor put in its task: done all the same, under its group's node (kept tied), its folder read
    const tid = tasks.add("g", "c3", ["app:x9"]);
    assert.equal(nodes.kept().tied, true, "still to be done");
    assert.equal(nodes.kept().nodes.get(`task:${tid}`)?.parent, "group:g");
    assert.equal(nodes.read().nodes.get(`task:${tid}`)?.parent, "folder:8", "read: in g's folder");
    // h read whole at the next start: the untie done, the task where it was read
    agents.homeAgents = async () => ({
      gatherers: [...MEMBERS].map(([name, m]) => ({ name, agents: m.map((k) => ({ channel: k[0] })) })),
    });
    nodes.failed = null;
    assert.equal(await untieAtStart(r, (l) => said.push(l), 2, 1), true);
    assert.equal(nodes.waits(), null);
    assert.equal(nodes.kept().nodes.get(`task:${tid}`)?.parent, "folder:8");
    assert.equal(nodes.kept().items.get("app:x9")?.node, `task:${tid}`);
  });

  it("waits for the agent service at the start, says why when it never answers, and keeps the list as it was", async () => {
    const store = home(versionThree);
    store.upgrade();
    const kept = new Kept(store, () => 1000);
    const said: string[] = [];
    let up = false;
    const agents = {
      homeAgents: async () => {
        if (!up) throw new Error("connection refused");
        return { gatherers: [...MEMBERS].map(([name, m]) => ({ name, agents: m.map((k) => ({ channel: k[0] })) })) };
      },
    } as unknown as Agents;
    const r = {
      kept,
      agents,
      startGroup: async () => "default",
      instances: { instancesOf: async () => [], groups: () => new Map<string, string>() },
      marks: { saved: () => ({}) },
      ring: () => undefined,
    };
    assert.equal(await untieAtStart(r, (l) => said.push(l), 3, 1), false);
    assert.match(said.join("\n"), /not made plain folders yet .*did not answer.*tried again at the next start/);
    assert.equal(kept.nodes.tied(), true, "kept as it was");
    assert.throws(() => kept.change(() => null), FolderError, "changing it refused meanwhile");
    up = true;
    kept.nodes.failed = null; // (the next start)
    assert.equal(await untieAtStart(r, (l) => said.push(l), 3, 1), true);
    assert.equal(kept.nodes.tied(), false);
    assert.match(said.at(-1) as string, /made plain folders.*g -> folder 8/);
  });
});
