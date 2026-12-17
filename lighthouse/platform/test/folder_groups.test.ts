// Step 35: a folder's GROUP SETTING (lighthouse.db version 3, nodes.ts's `grp`; tree.set_group) and a group changed apart
// from where things are filed (tree.regroup, set_group's `move`; S2's untie: a group is no place in the list): the
// column added to a version 2 file, the file copied first; a setting read down the tree (`startGroup`), set and unset
// and refused; the agent layer's move and merge made, nothing in the list moved.
import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import { DatabaseSync } from "node:sqlite";
import { backupOf, type Store, version } from "../src/shared/store.ts";
import { platform, type Row } from "./relationships_home.ts";

/** (step 35) A lighthouse.db as version 2 left it: the tree's nodes with no group settings -- a folder in g, one in it,
 * one of groups at the top, g titled, h placed in that folder of groups. */
function versionTwo(file: string): void {
  const db = new DatabaseSync(file);
  db.exec(`CREATE TABLE nodes (id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, name TEXT NOT NULL DEFAULT '',
    hidden TEXT, closed TEXT, at TEXT NOT NULL, changed REAL)`);
  db.exec("CREATE TABLE items (item TEXT PRIMARY KEY, node TEXT NOT NULL, at TEXT NOT NULL)");
  db.exec("CREATE TABLE node_numbers (kind TEXT PRIMARY KEY, last INTEGER NOT NULL)");
  const put = db.prepare("INSERT INTO nodes (id, kind, parent, name, at) VALUES (?, ?, ?, ?, 't0')");
  put.run("folder:1", "folder", "group:g", "Paper");
  put.run("folder:2", "folder", "folder:1", "Figs");
  put.run("folder:3", "folder", null, "Shelf");
  put.run("group:g", "group", null, "Lab");
  put.run("group:h", "group", "folder:3", "");
  db.prepare("INSERT INTO items (item, node, at) VALUES ('c1', 'folder:2', 't0')").run();
  db.prepare("INSERT INTO node_numbers (kind, last) VALUES ('folder', 3)").run();
  db.exec("PRAGMA user_version = 2");
  db.close();
}

describe("folders' group settings (step 35)", () => {
  it("adds the column at version 3, the file copied first, every node as it was and unset", () => {
    const { places, store } = platform({ before: versionTwo });
    store.upgrade();
    assert.equal(
      store.reading((db) => version(db as DatabaseSync)),
      4, // (and on to the untie, S2)
    );
    const backup = backupOf(store.file, 2);
    const kept = new DatabaseSync(backup, { readOnly: true });
    assert.equal(version(kept), 2, "the copy as the file was");
    assert.equal((kept.prepare("SELECT count(*) AS n FROM nodes").get() as { n: number }).n, 5);
    kept.close();
    const s = places.kept.nodes.kept();
    assert.deepEqual(
      [...s.nodes.values()].map((n) => [n.id, n.parent, n.name, n.grp]),
      [
        ["folder:1", "group:g", "Paper", null],
        ["folder:2", "folder:1", "Figs", null],
        ["folder:3", null, "Shelf", null],
        ["group:g", null, "Lab", null],
        ["group:h", "folder:3", "", null],
      ],
    );
    const at = fs.statSync(backup).mtimeMs;
    store.upgrade(); // again: nothing
    assert.equal(fs.statSync(backup).mtimeMs, at, "not copied again");
    // what starts where, none set (as kept before the untie): a group's folders its own, the top the top's
    assert.deepEqual(
      ["folder:2", "folder:1", "group:g", "group:h", "folder:3", null].map((n) => s.startGroup(n, "default")),
      ["g", "g", "g", "h", "default", "default"],
    );
  });

  it("is set on a folder by tree.set_group, unset by none, and read down the tree", async () => {
    const { places } = platform();
    const t = places.treeCalls;
    type Node = { id: string; group?: string | null };
    type Got = { nodes: Node[]; set?: Row };
    const paper = (await t.make({ name: "Paper" })).made as string;
    const figs = (await t.make({ name: "Figs", parent: paper })).made as string;
    let got = (await t.setGroup({ node: paper, group: "h" })) as Got;
    assert.deepEqual(got.set, { node: paper, group: "h" });
    assert.equal(got.nodes.find((n) => n.id === paper)?.group, "h");
    let s = places.kept.read();
    assert.deepEqual(
      [figs, paper, null].map((n) => s.startGroup(n, "default")),
      ["h", "h", "default"],
      "a new folder in it unset: its parent's",
    );
    await t.setGroup({ node: figs, group: "self:" });
    s = places.kept.read();
    assert.deepEqual([s.startGroup(figs, "x"), s.startGroup(paper, "x")], ["self:", "h"]);
    got = (await t.setGroup({ node: paper, group: "" })) as Got;
    assert.equal(got.nodes.find((n) => n.id === paper)?.group, undefined, "unset: none said");
    assert.equal(places.kept.read().startGroup(paper, "x"), "x", "unset: the top's");
    await assert.rejects(t.setGroup({ node: paper, group: "nope" }), /no group "nope"/);
    await assert.rejects(t.setGroup({ node: "group:g", group: "h" }), /no place in the list/);
    await assert.rejects(t.setGroup({ node: "folder:999", group: "g" }), /no folder/);
    await assert.rejects(t.setGroup({ node: "all", group: "g" }), /which node/);
    await assert.rejects(t.setGroup({ node: paper, group: "self:x" }), /a group's name, or "self:"/);
  });
});

describe("a group changed apart from where things are filed (step 35)", () => {
  /** relationships/ over a fake agent layer whose move tells the platform as the real one does (the store's
   * moveActors), its sessions in the groups `rows` says. */
  function moving(rows: Row[]) {
    const moved: Row[] = [];
    let store: Store | null = null;
    const got = platform({
      rows,
      answer: (op, args) => {
        if (op === "start_options") return { start_group: "default" };
        if (op === "group_names") return ["g", "h", "k"];
        if (op === "home_agents")
          return {
            gatherers: ["g", "h", "k"].map((name) => ({
              name,
              agents: rows.filter((x) => x.gatherer === name).map((x) => ({ channel: x.session_id })),
            })),
          };
        if (op === "move_plan") return { actors: args.agents, from: args.source, to: args.group };
        if (op !== "move") return undefined;
        moved.push(args);
        const agents = (args.agents as string[]).map(String);
        const s = store as Store | null;
        s?.told((db) => s.moveActors(db, String(args.source), String(args.group), agents));
        return {
          actors: agents.filter((a) => !a.startsWith("app:")),
          apps: agents.filter((a) => a.startsWith("app:")).map((a) => a.slice(4)),
          from: args.source,
          to: args.group,
        };
      },
    });
    store = got.store;
    return { ...got, moved };
  }
  const rows = [
    { session_id: "c1", gatherer: "g" },
    { session_id: "c2", gatherer: "g" },
    { session_id: "c3", gatherer: "h" },
  ];

  it("tree.regroup moves to another group and keeps each where it is filed; plans first", async () => {
    const { places, moved } = moving(rows);
    const t = places.treeCalls;
    const paper = (await t.make({ name: "Paper" })).made as string;
    await t.move({ to: paper, group: "g", items: ["c1", "c2"] });
    assert.deepEqual(await t.regroup({ items: ["c1"], to: "h", plan: true }), {
      plans: [{ from: "g", actors: ["c1"], to: "h" }],
    });
    assert.deepEqual(moved, [], "a plan moves nothing");
    const got = (await t.regroup({ items: ["c1"], to: "h" })) as Row & { items: Record<string, string> };
    assert.deepEqual(got.regrouped, { to: "h", actors: ["c1"], apps: [] });
    assert.deepEqual(moved, [{ agents: ["c1"], group: "h", source: "g" }]);
    assert.deepEqual(got.items, { c1: paper, c2: paper }, "still in Paper");
    assert.deepEqual((await t.regroup({ items: ["c3"], to: "h" })).regrouped, { to: "h", actors: [], apps: [] });
    await assert.rejects(t.regroup({ items: [], to: "h" }), /regroup what/);
    await assert.rejects(t.regroup({ items: ["zz"], to: "h" }), /in no group: "zz"/);
    await assert.rejects(t.regroup({ items: ["app:x"], to: "self:" }), /not on its own/);
    await assert.rejects(t.regroup({ items: ["c1"], to: "self:x" }), /a group's name, or "self:"/);
  });

  it("tree.regroup's from_group: a whole group into another -- the merge, nothing in the list moved; plans first", async () => {
    const rs = rows.map((r) => ({ ...r }));
    const asked: string[] = [];
    const { places } = platform({
      rows: rs,
      answer: (op, args) => {
        if (op === "start_options") return { start_group: "default" };
        if (op === "merge_plan") {
          asked.push(op);
          return { from: args.source, to: args.into, actors: 2, before: { g: 2, h: 1 }, apps: [] };
        }
        if (op !== "merge_groups") return undefined;
        asked.push(op);
        for (const r of rs) if (r.gatherer === args.source) r.gatherer = String(args.into);
        return { group: args.into, actors: ["c1", "c2"], apps: [], joined: {}, from: args.source };
      },
    });
    const t = places.treeCalls;
    const paper = (await t.make({ name: "Paper" })).made as string;
    await t.move({ to: paper, group: "g", items: ["c1"] });
    const before = await places.listTree();
    const plan = (await t.regroup({ from_group: "g", to: "h", plan: true })) as Row & { merge: Row };
    assert.deepEqual([plan.merge.from, plan.merge.to, plan.merge.actors], ["g", "h", 2]);
    assert.deepEqual(asked, ["merge_plan"], "a plan merges nothing");
    const got = (await t.regroup({ from_group: "g", to: "h" })) as Row & { merged: Row };
    assert.deepEqual([got.merged.group, got.merged.from, got.merged.actors], ["h", "g", ["c1", "c2"]]);
    assert.deepEqual(places.listTree(), before, "nothing in the list moved");
    await assert.rejects(t.regroup({ from_group: "h", to: "h" }), /not into itself/);
    await assert.rejects(t.regroup({ from_group: "self:c3", to: "h" }), /no group to merge/);
    await assert.rejects(t.regroup({ from_group: "h", items: ["c3"], to: "g" }), /not both/);
  });

  it("tree.set_group's move: everything under it, whatever its group, to the one it gives, each where it is", async () => {
    const { places, moved } = moving([...rows, { session_id: "c4", gatherer: "k" }]);
    const t = places.treeCalls;
    const paper = (await t.make({ name: "Paper" })).made as string;
    const figs = (await t.make({ name: "Figs", parent: paper })).made as string;
    await t.move({ to: figs, group: "g", items: ["c2"] });
    await t.move({ to: paper, group: "h", items: ["c3"] });
    type Got = Row & { nodes: { id: string; group?: string }[]; items: Record<string, string> };
    const plan = await t.setGroup({ node: paper, group: "h", move: true, plan: true });
    assert.deepEqual(plan, { plans: [{ from: "g", actors: ["c2"], to: "h" }] }, "c3 is h's already");
    assert.equal(places.kept.read().nodes.get(paper)?.grp, null, "a plan sets nothing");
    const got = (await t.setGroup({ node: paper, group: "k", move: true })) as Got;
    assert.deepEqual([got.set, got.moved], [{ node: paper, group: "k" }, ["c2", "c3"]]);
    assert.deepEqual(moved, [
      { agents: ["c2"], group: "k", source: "g" },
      { agents: ["c3"], group: "k", source: "h" },
    ]);
    assert.deepEqual(got.items, { c2: figs, c3: paper }, "each where it was filed");
    assert.equal(got.nodes.find((n) => n.id === paper)?.group, "k");
  });

  it("(2c-3, S2) tree.move only refiles: an item keeps its group, a plan asks nothing; the calls gone", async () => {
    const { places, moved } = moving(rows);
    const t = places.treeCalls;
    const work = (await t.make({ name: "Work" })).made as string;
    const paper = (await t.make({ name: "Paper" })).made as string;
    assert.deepEqual(await t.move({ to: work, group: "g", items: ["c1"], plan: true }), {}, "nothing to ask");
    let got = (await t.move({ to: work, group: "g", items: ["c1"], keep: true })) as Row & {
      items: Record<string, string>;
      nodes: { id: string; parent: string | null }[];
    };
    assert.deepEqual([got.items.c1, moved], [work, []]);
    got = (await t.move({ to: work, nodes: [paper] })) as typeof got;
    assert.equal(got.nodes.find((n) => n.id === paper)?.parent, work);
    await assert.rejects(t.move({ to: paper, nodes: [work] }), /in itself/);
    const calls = places.treeCalls.calls();
    assert.deepEqual(
      ["tree.merge", "tree.make_group", "tree.alone"].filter((c) => c in calls),
      [],
      "the calls that changed a group through the list are gone",
    );
  });

  it("tree.regroup keeps one at the top there", async () => {
    const { places } = moving(rows);
    const got = (await places.treeCalls.regroup({ items: ["c2"], to: "h" })) as Row & { items: Record<string, string> };
    assert.equal(got.items.c2, undefined, "no row: at the top, as it was, though in h now");
  });
});
