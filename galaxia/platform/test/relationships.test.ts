// relationships/ (step 15.3, as relationships/) and its marks, their own rules -- what the conformance suite cannot
// reach black-box yet: an app's instances without apps/ (a fake host of the apps: opened, named, attached into a task,
// detached, moved, closed, read back from the host's records, the home's own kept in galaxia.db), what the agent
// layer's changes of groups do to every part's rows (shared/store.ts's moveActors, mergeGroup, discardActor: UPDATE OR
// REPLACE, the tasks' own rules), the tasks grouped once, the coordinators' scopes, Python's habits. The marks and the
// avatars: avatars.test.ts.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileIn, mk } from "./list_view.ts";
import { Tree } from "../src/relationships/tree/walk.ts";
import { compare } from "../src/shared/order.ts";
import { isoMicros } from "../src/shared/clock.ts";
import { linesOf, oneLine, quoted } from "../src/shared/text.ts";
import { whole } from "../src/shared/arguments.ts";
import { backupOf, version } from "../src/shared/store.ts";
import { DatabaseSync } from "node:sqlite";
import { adoptAll, OwnAgentsTable } from "../src/apps/own_agents.ts";
import { manifest, platform, type Row } from "./relationships_home.ts";

describe("an actor's initial filing", () => {
  it("does not repeat an applied move or override a newer move back to the top", async () => {
    const { places } = platform();
    const first = "folder:" + places.filing.folders.make("First", null);
    const second = "folder:" + places.filing.folders.make("Second", null);
    assert.equal(places.filing.fileInitial("c1", first, "g"), true);
    assert.equal(places.filing.fileInitial("c1", first, "g"), false);
    await places.treeCalls.move({ items: ["c1"], group: "g", to: second });
    await places.treeCalls.move({ items: ["c1"], group: "g", to: "all" });
    assert.equal(places.filing.fileInitial("c1", first, "g"), false);
    assert.equal(places.filing.read().items.has("c1"), false);
  });

  it("honors a move to the top before the first filing request and rolls back a refused filing", async () => {
    const { places } = platform();
    const first = "folder:" + places.filing.folders.make("First", null);
    await places.treeCalls.move({ items: ["c1"], group: "g", to: "all" });
    assert.equal(places.filing.fileInitial("c1", first, "g"), false);
    assert.throws(() => places.filing.fileInitial("c2", "folder:9999", "g"), /no folder/);
    assert.equal(places.filing.fileInitial("c2", first, "g"), true);
    assert.equal(places.filing.read().items.get("c2")?.node, first);
  });
});

describe("an app's instances, kept by apps/ for relationships/", () => {
  it("opens one per folder, names it, refuses the reader's attaching, puts its own agent with it, moves, closes", async () => {
    const { places, apps, home } = platform();
    const ins = places.instances;
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    const a = await ins.open("pad", "g", work);
    assert.equal(a.title, "work");
    assert.equal((await ins.open("pad", "g", work)).id, a.id, "one per folder: the same again");
    assert.equal((await ins.rename("g", a.id, "  Shopping   list ")).name, "Shopping list");
    await assert.rejects(places.instanceAnswers.attach("g", a.id), /PAD's agents are the ones it makes/);
    await assert.rejects(places.instanceAnswers.detach("g", a.id), /PAD's agents are the ones it makes/);
    assert.equal(await places.links.link("g", a.id, "c1"), true); // (its own agent: apps/own_agents.ts puts it)
    assert.deepEqual(ins.agentsOf(a.id), ["c1"]);
    assert.deepEqual(places.tasksKept.of("g").tasked, { c1: 1, [`app:${a.id}`]: 1 }, "the app's record of its agent");
    await ins.detach("g", a.id, "c1", "task"); // (as the host detaches it, the two apart again: DESIGN.md step 44)
    places.tasksKept.takeOut("g", ["c1"]);
    assert.deepEqual(ins.agentsOf(a.id), []);
    assert.deepEqual(places.tasksKept.of("g").tasked, {});
    await ins.regroup("g", a.id, "h");
    await assert.rejects(ins.instance("g", a.id), /no such instance in g/);
    await ins.closeInstance("h", a.id);
    assert.equal(ins.get(a.id), null);
    assert.deepEqual(
      apps.recorded.map(([, kind, payload, channel]) => [kind, channel, payload.by ?? payload.group ?? payload.name]),
      [
        ["app_opened", null, "user"],
        ["app_named", null, "user"],
        ["app_attached", "c1", "task"],
        ["app_detached", "c1", "task"],
        ["app_regrouped", null, "h"],
        ["app_closed", null, "user"],
      ],
    );
    assert.deepEqual(apps.told, [
      [a.id, "c1", true],
      [a.id, "c1", false],
    ]);
  });

  it("reads a group's instances back from the host's records, once, and the home's own from galaxia.db", async () => {
    const opened = { id: "a".repeat(16), app: "pad", gatherer: "g", folder: null, title: "t", data: {}, name: "" };
    const gone = { ...opened, id: "b".repeat(16) };
    const at = (type: string, instance: string, payload: Row, channel?: string) => ({
      type,
      payload,
      properties: { app: "pad", instance, ...(channel ? { channel } : {}) },
    });
    const { places, agents } = platform({
      events: {
        g: [
          at("app_opened", opened.id, { instance: opened }),
          at("app_opened", gone.id, { instance: gone }),
          at("app_named", opened.id, { name: "Kept" }),
          at("app_attached", opened.id, { by: "user" }, "c1"),
          at("app_attached", opened.id, { by: "user" }, "c2"),
          at("app_detached", opened.id, { by: "user" }, "c2"),
          at("app_closed", gone.id, {}),
        ],
      },
    });
    const got = await places.instances.instancesOf("g");
    assert.deepEqual(
      got.map((i) => [i.id, i.name]),
      [[opened.id, "Kept"]],
    );
    await places.instances.instancesOf("g");
    assert.equal(agents.asked.filter(([op]) => op === "app_events").length, 1, "read once");
    assert.equal(places.tasksKept.grouped("g"), true, "its items sharing an app made one task, once");
    // (DESIGN.md step 44) a task holds an app and its own agents alone: c1 is not its own, so taken out, detached
    assert.deepEqual(places.tasksKept.of("g").tasked, {});
    assert.deepEqual(places.instances.agentsOf(opened.id), []);
  });

  it("startup adopts legacy instances but never recreates ones already closed or moved", async () => {
    const closed = "a".repeat(16);
    const resurrected = "b".repeat(16);
    const moved = "c".repeat(16);
    const legacy = "d".repeat(16);
    const at = (type: string, instance: string, payload: Row) => ({
      type,
      payload,
      properties: { app: "pad", instance },
    });
    const opened = (id: string, by: string) =>
      at("app_opened", id, {
        instance: { id, app: "pad", gatherer: "g", folder: "/legacy" },
        by,
      });
    const history = [
      opened(closed, "adopted"),
      at("app_closed", closed, { by: "user" }),
      opened(resurrected, "user"),
      at("app_closed", resurrected, { by: "user" }),
      opened(resurrected, "adopted"),
      {
        ...at("app_attached", resurrected, { by: "adopted" }),
        properties: { app: "pad", instance: resurrected, channel: resurrected },
      },
      opened(moved, "adopted"),
      at("app_regrouped", moved, { group: "h", was: "g" }),
    ];
    const rows = [closed, resurrected, moved, legacy].map((session_id) => ({ session_id, gatherer: "g" }));

    for (let restart = 0; restart < 2; restart++) {
      const { places, apps, store } = platform({ rows, events: { g: history } });
      const own = new OwnAgentsTable(store);
      for (const { session_id } of rows) own.put(session_id, "pad", session_id);
      const appPlaces = places.instanceAnswers.appPlaces();
      const linked: string[] = [];
      await adoptAll(rows, own, () => true, {
        ...appPlaces,
        link: async (_group, id) => {
          linked.push(id);
          return true;
        },
      });

      assert.deepEqual(linked, [legacy]);
      assert.equal(places.instances.get(closed), null);
      assert.equal(places.instances.get(resurrected), null);
      assert.deepEqual(places.instances.agentsOf(resurrected), []);
      assert.equal(places.instances.get(moved)?.gatherer, "h");
      assert.equal(places.instances.get(legacy)?.gatherer, "g");
      const newOpens = apps.recorded.filter(([, type]) => type === "app_opened");
      assert.deepEqual(
        newOpens.map(([id]) => id),
        restart === 0 ? [legacy] : [],
      );
      for (const [id, type, payload] of newOpens) history.push(at(type, id, payload));
    }
  });

  it("can open a fresh app explicitly after closing the old instance", async () => {
    const { places } = platform();
    const ins = places.instances;
    const first = await ins.open("pad", "g", "/work");
    await ins.closeInstance("g", first.id);
    await assert.rejects(ins.adopt("pad", "g", first.id, "/work", "c1"), /is closed/);
    const next = await ins.open("pad", "g", "/work");
    assert.notEqual(next.id, first.id);
  });

  it("finds the instance a panel's connection names, its group read first where it was not yet", async () => {
    const opened = { id: "c".repeat(16), app: "pad", gatherer: "g", folder: null, title: "t", data: {}, name: "" };
    const { places } = platform({
      events: {
        g: [{ type: "app_opened", payload: { instance: opened }, properties: { app: "pad", instance: opened.id } }],
      },
    });
    const gate = places.instanceAnswers.gateInstances();
    assert.throws(() => gate.of("pad", { id: opened.id, gatherer: "g" }), /no such instance/); // (not read yet)
    assert.equal((await gate.found("pad", { id: opened.id, gatherer: "g" })).id, opened.id);
    await assert.rejects(gate.found("pad", { id: "d".repeat(16), gatherer: "g" }), /no such instance/);
    await assert.rejects(gate.found("board", { id: opened.id, gatherer: "g" }), /not an instance of board/);
  });

  it("links an instance's pane for agents to point the user to it: an app with a panel's alone", async () => {
    const { places } = platform({
      apps: [manifest("pad", { panel: { entry: "index.html" } } as never), manifest("board", { access: "group" })],
    });
    assert.equal(places.application.paneLink({ id: "a1b2", app: "pad" }), "ag://pad?instance=a1b2");
    assert.equal(places.application.paneLink({ id: "a1b2", app: "board" }), null, "no panel: no pane");
    assert.equal(places.application.paneLink({ id: "a1b2", app: "gone" }), null, "no such app");
  });

  it("lets go of a discarded agent: detached from each instance it was attached to", async () => {
    const { places, home } = platform();
    const ins = places.instances;
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    const a = await ins.open("pad", "g", work);
    await places.links.link("g", a.id, "c1"); // (its own agents, as apps/own_agents.ts puts them)
    await places.links.link("g", a.id, "c2");
    assert.deepEqual(ins.agentsOf(a.id), ["c1", "c2"]);
    await places.application.agentDiscarded("g", "c2"); // (never started: the agent layer forgot it)
    assert.deepEqual(ins.agentsOf(a.id), ["c1"]);
  });

  it("tells the agent layer an agent's own window is its agent's -- to go where it goes -- not its group's one", async () => {
    const { places, home } = platform();
    const ins = places.instances;
    const work = path.join(home, "work");
    fs.mkdirSync(work);
    const shared = await ins.open("pad", "g", work);
    const own = await ins.open("pad", "g", work, {}, "user", null, "c1"); // (step 25: an executor opened for c1)
    assert.notEqual(own.id, shared.id);
    const told = async (g: string) =>
      Object.fromEntries(
        (await places.application.appInstances(g)).map((i) => [i.id, [i.one_per_group, i.own_agents]]),
      );
    assert.deepEqual(await told("g"), { [shared.id]: [true, []], [own.id]: [false, ["c1"]] });
    await places.application.groupsChanged({
      tag: "agents_moved",
      source: "g",
      group: "h",
      items: [`app:${own.id}`, "c1"],
      agents: ["c1"],
      apps: [own.id],
      replaced: {},
    });
    assert.deepEqual(await told("h"), { [own.id]: [false, ["c1"]] }, "moved with its agent, still its own");
    assert.equal((await ins.instance("h", own.id)).agent, "c1");
  });

  it("keeps the home's own in galaxia.db, a first party app's alone", async () => {
    const { places, store } = platform();
    await assert.rejects(places.instances.open("pad", ""), /only an app that comes with Galaxia/);
    places.instances.firstPartyOf = () => true;
    const own = await places.instances.open("pad", "");
    const kept = store.reading((db) =>
      (db?.prepare("SELECT id, app FROM home_instances").all() ?? []).map((r) => ({ ...r })),
    );
    assert.deepEqual(kept, [{ id: own.id, app: "pad" }]);
    await assert.rejects(places.instances.attach("", own.id, "c1"), /the home's own/);
  });

  it("refuses the reader's attaching an agent to any app, and the host a coordinator agent", async () => {
    const { places } = platform({ rows: [{ session_id: "boss", gatherer: "g", role: "coordinator" }] });
    const b = await places.instances.open("board", "g");
    await assert.rejects(places.instanceAnswers.attach("g", b.id), /BOARD's agents are the ones it makes/);
    const p = await places.instances.open("pad", "g");
    await assert.rejects(places.instances.attach("g", p.id, "boss"), /is the coordinator agent/);
  });

  it("refuses the reader's adding to a task or taking from one: what a task is now, an app makes (step 44)", async () => {
    const { places } = platform({ rows: [{ session_id: "boss", gatherer: "g", role: "coordinator" }] });
    const p = await places.instances.open("pad", "g");
    const refused = /an app's agents are the ones it makes: nothing is added to an app or taken from it/;
    await assert.rejects(places.taskChange({ gatherer: "g", do: "add", to: "boss", items: [`app:${p.id}`] }), refused);
    await assert.rejects(places.taskChange({ gatherer: "g", do: "add", to: "c1", items: [`app:${p.id}`] }), refused);
    await assert.rejects(places.taskChange({ gatherer: "g", do: "out", items: ["c1"] }), refused);
    assert.deepEqual(places.tasksKept.of("g").tasked, {}, "as it was");
  });

  it("takes out of a task, filed where it was, every item but an app and its own agents (step 44: the migration)", async () => {
    const { places, apps, store } = platform();
    const p = await places.instances.open("pad", "g");
    const q = await places.instances.open(
      "pad",
      "g",
      fs.mkdtempSync(path.join(fs.realpathSync(process.env.TMPDIR || "/tmp"), "q-")),
    );
    apps.host.ownAgents.put("own", "pad", p.id);
    places.tasksKept.add("g", "own", [`app:${p.id}`, "added", `app:${q.id}`], "Pad"); // (made before: the reader's too)
    places.tasksKept.add("g", "lone", ["other"], "Pair"); // (agents alone: no app's)
    assert.deepEqual(await places.links.ownOnly("g"), [], "the group read once already: migrated, nothing more");
    store.transaction("relationships", ["tasks_own_only"], (db) => db.exec("DELETE FROM tasks_own_only")); // (of before)
    assert.deepEqual((await places.links.ownOnly("g")).sort(), [`app:${q.id}`, "added", "lone", "other"].sort());
    assert.deepEqual(places.tasksKept.of("g").tasked, { own: 1, [`app:${p.id}`]: 1 }, "the app and its own agent");
    assert.deepEqual(places.tasksKept.of("g").tasks, [{ id: 1, name: "Pad" }], "its name kept");
    // kept as left by their tasks, for a screen tab holding one: "Pad" (task 1) and "Pair" (task 2, gone)
    assert.deepEqual(places.tasksKept.left(), { "1": ["added", `app:${q.id}`].sort(), "2": ["lone", "other"] });
    assert.deepEqual(places.listTree().left, places.tasksKept.left(), "sent with the list's tree");
    places.tasksKept.add("g", "own", ["late"]); // (after it: never again)
    assert.deepEqual(await places.links.ownOnly("g"), [], "once only");
    assert.equal(places.tasksKept.left()["1"].includes("late"), false);
  });
});

describe("what the agent layer's changes of groups do to every part's rows", () => {
  it("moves an actor's rows, replacing the other group's, its task with it; merges; discards", async () => {
    const { places, reader, store, apps } = platform();
    reader.choose("g", "c1", true);
    reader.choose("h", "c1", true); // made there meanwhile: replaced, never twice
    apps.host.ownAgents.put("c1", "pad", "x1"); // (an app's record of its own agent, step 44: what a task is now)
    places.tasksKept.add("g", "c1", ["app:x1"], "Pair");
    places.titlesKept.give("g", "Lab");
    await places.application.groupsChanged({
      tag: "agents_moved",
      source: "g",
      group: "h",
      items: ["c1", "app:x1"],
      agents: ["c1"],
      apps: [],
      replaced: {},
    });
    assert.deepEqual(Object.keys(reader.saved()), ["h"]);
    assert.deepEqual(places.tasksKept.stored(), {
      h: { tasks: [{ id: 1, name: "Pair" }], tasked: { c1: 1, "app:x1": 1 } },
    });
    await places.application.groupsChanged({
      tag: "group_merged",
      source: "h",
      group: "g",
      agents: [],
      apps: [],
      replaced: {},
    });
    assert.deepEqual(Object.keys(reader.saved()), ["g"]);
    assert.deepEqual(Object.keys(places.tasksKept.stored()), ["g"]);
    await places.application.agentDiscarded("g", "c1");
    assert.deepEqual(places.tasksKept.stored(), {}, "a task left with one item: gone");
    assert.equal(
      store.reading(
        (db) =>
          (db?.prepare("SELECT count(*) AS n FROM items WHERE node LIKE 'task:%'").get() as { n: number }).n +
          (db?.prepare("SELECT count(*) AS n FROM nodes WHERE kind = 'task'").get() as { n: number }).n,
      ),
      0,
    );
    await places.application.groupsChanged({ tag: "group_made", group: "x2", title: "My X" });
    assert.equal(places.titles().x2, "My X");
  });
});

/** A galaxia.db of version 1: the list kept in the tables before the tree's nodes. */
function versionOne(file: string): void {
  const db = new DatabaseSync(file);
  db.exec(`
    CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT, group_name TEXT NOT NULL, parent INTEGER,
      name TEXT NOT NULL, at TEXT NOT NULL, closed TEXT);
    CREATE TABLE filed (group_name TEXT NOT NULL, channel TEXT NOT NULL, folder INTEGER NOT NULL, at TEXT NOT NULL,
      PRIMARY KEY (group_name, channel));
    CREATE TABLE placed (item TEXT PRIMARY KEY, group_name TEXT NOT NULL, folder INTEGER, at TEXT NOT NULL);
    CREATE TABLE folders_changed (group_name TEXT PRIMARY KEY, at REAL NOT NULL);
    CREATE TABLE gatherer_folders (id INTEGER PRIMARY KEY AUTOINCREMENT, parent INTEGER, name TEXT NOT NULL,
      at TEXT NOT NULL);
    CREATE TABLE gatherers_filed (group_name TEXT PRIMARY KEY, folder INTEGER NOT NULL, at TEXT NOT NULL);
    CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, group_name TEXT NOT NULL, name TEXT NOT NULL,
      at TEXT NOT NULL);
    CREATE TABLE tasked (group_name TEXT NOT NULL, channel TEXT NOT NULL, task INTEGER NOT NULL, at TEXT NOT NULL,
      PRIMARY KEY (group_name, channel));
    CREATE TABLE titles (group_name TEXT PRIMARY KEY, title TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE hiding (group_name TEXT PRIMARY KEY, choice TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE coordinator_over (agent TEXT PRIMARY KEY, over TEXT NOT NULL);
    INSERT INTO folders VALUES (1, 'g', NULL, 'Paper', 't1', NULL), (2, 'g', 1, 'Figs', 't2', 't9'),
      (3, 'h', NULL, 'Inbox', 't3', NULL), (5, 'g', NULL, 'Gone', 't4', NULL);
    DELETE FROM folders WHERE id = 5;
    INSERT INTO filed VALUES ('g', 'c1', 1, 't5'), ('g', 'c2', 2, 't6'), ('h', 'c3', 1, 't7');
    INSERT INTO placed VALUES ('app:w1', 'g', 2, 't5'), ('app:w2', 'g', NULL, 't6'), ('group:h', 'g', 1, 't7');
    INSERT INTO gatherer_folders VALUES (1, NULL, 'Work', 't1'), (2, 1, 'Old', 't2');
    INSERT INTO gatherers_filed VALUES ('k', 2, 't3');
    INSERT INTO tasks VALUES (4, 'g', 'Pair', 't8'), (7, 'g', 'Gone', 't8');
    DELETE FROM tasks WHERE id = 7;
    INSERT INTO tasked VALUES ('g', 'c2', 4, 't8'), ('g', 'app:w1', 4, 't9');
    INSERT INTO titles VALUES ('g', 'Lab', 't1');
    INSERT INTO hiding VALUES ('g', 'hidden', 't1'), ('groups:1', 'shown', 't1'), ('folder:1', 'hidden', 't1');
    INSERT INTO folders_changed VALUES ('g', 123.5);
    INSERT INTO coordinator_over VALUES ('boss', 'groups:2'), ('boss2', 'groups:1');
    PRAGMA user_version = 1;
  `);
  db.close();
}

describe("galaxia.db's tree as nodes (version 2), untied (version 4)", () => {
  it("carries every table of version 1 over once, then makes each group's box a folder in its place", () => {
    const { places, store } = platform({ before: versionOne });
    store.upgrade();
    assert.equal(
      store.reading((db) => version(db as DatabaseSync)),
      4, // (on to step 35's group settings and the untie)
    );
    assert.ok(fs.existsSync(backupOf(store.file, 1)), "the file as it was, copied beside it first");
    const raw = places.kept.nodes.kept();
    assert.equal(raw.tied, true, "a file from before: the untie to be done");
    const rows = (s: typeof raw) =>
      [...s.nodes.values()]
        .map((n) => [n.id, n.parent, n.name, n.hidden, n.closed, n.grp])
        .sort((a, b) => String(a[0]).localeCompare(String(b[0])));
    // version 2's carry-over: the folders of groups numbered after the highest folder ever (5): 1 -> 6, 2 -> 7
    assert.deepEqual(rows(raw), [
      ["folder:1", "group:g", "Paper", "hidden", null, null],
      ["folder:2", "folder:1", "Figs", null, "t9", null],
      ["folder:3", "group:h", "Inbox", null, null, null],
      ["folder:6", null, "Work", "shown", null, null],
      ["folder:7", "folder:6", "Old", null, null, null],
      ["group:g", null, "Lab", "hidden", null, null],
      ["group:h", "folder:1", "", null, null, null],
      ["group:k", "folder:7", "", null, null, null],
      ["task:4", "folder:2", "Pair", null, null, null], // where its first actor is
    ]);
    assert.deepEqual(places.titlesKept.stored(), { g: "Lab" }, "the titles in their own table (version 4)");
    places.kept.nodes.know(
      new Map([
        ["g", [["c1"], ["c2"], ["app:w1"], ["app:w2"]]],
        ["h", [["c3"]]],
        ["k", []],
      ]),
      "default",
    );
    assert.ok(places.kept.nodes.untie());
    const s = places.kept.nodes.kept();
    assert.deepEqual(rows(s), [
      ["folder:1", "folder:8", "Paper", "hidden", null, null],
      ["folder:10", "folder:7", "k", null, null, "k"],
      ["folder:2", "folder:1", "Figs", null, "t9", null],
      ["folder:3", "folder:9", "Inbox", null, null, null],
      ["folder:6", null, "Work", "shown", null, null],
      ["folder:7", "folder:6", "Old", null, null, null],
      ["folder:8", null, "Lab", "hidden", null, "g"],
      ["folder:9", "folder:1", "h", null, null, "h"],
      ["task:4", "folder:2", "Pair", null, null, "g"],
    ]);
    assert.deepEqual(Object.fromEntries([...s.items.values()].map((x) => [x.item, x.node])), {
      c1: "folder:1",
      c2: "task:4",
      "app:w1": "task:4",
      "app:w2": "folder:8", // at g's top: in its folder
      c3: "folder:9", // filed in g's folder before, read at h's top: in h's folder
    });
    assert.deepEqual(places.tasksKept.stored(), {
      g: { tasks: [{ id: 4, name: "Pair" }], tasked: { c2: 4, "app:w1": 4 } },
    });
    assert.deepEqual(places.marks.hidden.stored(), { "folder:1": "hidden", "folder:6": "shown", "folder:8": "hidden" });
    assert.deepEqual(places.over.overs(), { boss: "folder:7", boss2: "folder:6" });
    assert.equal(mk({ places }, "New"), 11, "a number never used again");
    assert.equal(places.tasksKept.add("g", "c1", ["c4"]), 8, "a task's: after the highest ever (7)");
    const old = store.reading((db) => (db?.prepare("SELECT count(*) AS n FROM folders").get() as { n: number }).n);
    assert.equal(old, 3, "the old tables left as they were");
    store.upgrade(); // once only
    assert.deepEqual(places.titlesKept.stored(), { g: "Lab" });
  });
});

describe("the list's tree as calls (tree.*)", () => {
  it("makes, renames, files, tasks, moves, hides and removes, by node; a group is no node", async () => {
    const { places } = platform();
    const t = places.treeCalls;
    type Node = { id: string; kind: string; parent: string | null; name: string; hidden: string | null };
    type Got = { nodes: Node[]; items: Record<string, string>; [k: string]: unknown };
    const node = (got: Got, id: string) => got.nodes.find((n) => n.id === id);
    const paper = (await t.make({ name: "Paper" })).made as string;
    assert.match(paper, /^folder:\d+$/);
    const figs = (await t.make({ name: "Figs", parent: paper })).made as string;
    const shelf = (await t.make({ name: "Shelf" })).made as string;
    let got = (await t.rename({ node: "group:g", name: "Lab" })) as Got;
    assert.equal(node(got, "group:g"), undefined, "a group's title: no node");
    assert.deepEqual(places.titlesKept.stored(), { g: "Lab" });
    assert.deepEqual(
      [node(got, figs)?.parent, node(got, paper)?.parent, node(got, shelf)?.parent],
      [paper, null, null],
    );
    got = (await t.move({ to: figs, group: "g", items: ["c1", "c2"] })) as Got;
    assert.deepEqual(got.items, { c1: figs, c2: figs });
    // (DESIGN.md step 44) a task is an app's record of its own agents: the reader makes none, takes nothing from one
    await assert.rejects(t.task({ group: "g", items: ["c1", "c2"], name: "Pair" }), /an app's agents are the ones/);
    const task = `task:${places.tasksKept.add("g", "c1", ["c2"], "Pair")}`; // (as an app makes one)
    got = (await t.move({ to: paper, nodes: [task] })) as Got; // the task, its items with it
    assert.deepEqual([node(got, task)?.parent, got.items], [paper, { c1: task, c2: task }]);
    got = (await t.move({ to: shelf, group: "g", items: ["c2"] })) as Got; // an item of a task: its whole task with it
    assert.deepEqual([node(got, task)?.parent, got.items], [shelf, { c1: task, c2: task }]);
    places.tasksKept.takeOut("g", ["c2"]); // (its last item a task of its own again: the task gone)
    got = (await t.move({ to: "all", group: "g", items: ["c2"] })) as Got;
    assert.deepEqual([node(got, task), got.items], [undefined, { c1: shelf }]);
    got = (await t.move({ to: shelf, nodes: [paper] })) as Got;
    assert.equal(node(got, paper)?.parent, shelf);
    got = (await t.move({ to: "all", nodes: [paper] })) as Got;
    assert.equal(node(got, paper)?.parent, null);
    got = (await t.hide({ node: paper, choice: "hidden" })) as Got;
    assert.equal(node(got, paper)?.hidden, "hidden");
    got = (await t.remove({ node: figs })) as Got;
    assert.deepEqual(
      got.nodes.filter((n) => n.kind === "folder").map((n) => n.name),
      ["Paper", "Shelf"],
    );
    assert.deepEqual(await t.move({ to: paper, group: "g", items: ["c1"], plan: true }), {}, "nothing to ask");
    await assert.rejects(t.move({ to: paper, items: ["c1"] }), /whose items/);
    await assert.rejects(t.move({ to: "group:g", group: "g", items: ["c1"] }), /no place in the list/);
    await assert.rejects(t.make({ name: "x", parent: "group:g" }), /no place in the list/);
    await assert.rejects(t.rename({ node: "folder:999", name: "x" }), /no folder/);
    await assert.rejects(t.make({ name: "x", kind: "group", parent: paper }), /no place in the list/);
    await assert.rejects(t.move({ to: "nowhere", group: "g", items: ["c1"] }), /no node "nowhere"/);
  });
});

describe("the list's tree", () => {
  it("scopes: a folder's actors, whatever their group, and the coordinators under it; a group's, its own", () => {
    const { places } = platform();
    const paper = mk({ places }, "Paper");
    const figs = mk({ places }, "Figures", paper);
    fileIn({ places }, ["c1", "h1"], figs); // h1: h's
    fileIn({ places }, ["app:w1"], paper); // an app window filed there: not an agent, so in no scope
    const t = new Tree(places.kept.read(), ["g", "h", "self:c9"], {});
    const crews = { boss: "group:g", fig: `folder:${figs}`, pap: `folder:${paper}` };
    const member = { boss: "g", fig: "g", pap: "g" };
    assert.deepEqual(t.scope(`folder:${paper}`, crews, member, "pap"), {
      all: false,
      groups: [],
      agents: ["c1", "h1", "fig", "pap"], // its actors; the coordinators under it, and its own
      label: "Paper",
    });
    assert.deepEqual(t.scope(`folder:${figs}`, crews, member, "fig").agents, ["c1", "h1", "fig"]);
    assert.deepEqual(t.scope("group:g", crews, member, "boss").groups, ["g"]);
    assert.deepEqual(t.scope("all", crews, { ...member, c9: "self:c9" }), {
      all: true,
      groups: [],
      agents: ["c9"],
      label: "list root",
    });
    assert.deepEqual(t.path(`folder:${figs}`), ["all", `folder:${paper}`, `folder:${figs}`]);
    assert.equal(t.label(`folder:${figs}`), "Paper/Figures");
    assert.equal(t.path("folder:999"), null);
    assert.deepEqual(t.path(`groups:${paper}`), ["all", `folder:${paper}`], "a folder of groups' name: its folder's");
  });

  it("holds tasks as leaves: their actors and app windows, where they sit, their name", async () => {
    const { places } = platform();
    const paper = mk({ places }, "Paper");
    fileIn({ places }, ["c1", "c2", "app:w1"], paper);
    const tid = places.tasksKept.add("g", "c1", ["c2", "app:w1"], "Intro");
    const t = new Tree(places.kept.read(), ["g"], {});
    const node = t.taskOf("g", "c2");
    assert.equal(node, `task:${tid}`);
    assert.equal(t.taskOf("g", "c3"), null);
    assert.deepEqual(t.actorsOf(node as string).sort(), ["c1", "c2"]);
    assert.deepEqual(t.windowsOf(node as string), ["w1"]);
    assert.deepEqual(t.path(node), ["all", `folder:${paper}`, `task:${tid}`]);
    assert.equal(t.groupOf(node as string), "g");
    assert.equal(t.label(node), "Intro");
    assert.equal(t.path("task:999"), null);
    assert.deepEqual((await places.tree()).windowsOf(node as string), ["w1"]);
  });
});

describe("the shared helpers: text, arguments, order, times", () => {
  it("say and read values plainly", () => {
    assert.equal(oneLine("  a   b\t\n"), "a b");
    assert.equal(quoted("it's"), `"it's"`);
    assert.equal(quoted(["a", null, true]), '["a",null,true]');
    assert.equal(whole(" 12 "), 12);
    assert.throws(() => whole("x"), { name: "ValueError", message: 'not a whole number: "x"' });
    assert.ok(compare("a", "b") < 0 && compare("b", "a") > 0 && compare("a", "a") === 0);
    assert.equal(isoMicros(1_700_000_000_000_000), "2023-11-14T22:13:20+00:00");
    assert.equal(isoMicros(1_700_000_000_000_001), "2023-11-14T22:13:20.000001+00:00");
    assert.deepEqual(linesOf("a\r\nb\n\nc\n"), ["a", "b", "", "c"]);
  });
});
