// `lighthouse actors` and `lighthouse groups` as the platform answers them (relationships/commands/: actors.ts, ls.ts,
// groups.ts), since S2 of step 35's untie: the list one tree of folders, whatever the groups of what is filed in it,
// folders named by their paths from the asker's root (a folder's coordinator agent's folder, else the list's top), and
// no change of groups moving anything in the list. On relationships_home.ts's fixture, over a fake agent service that
// moves, merges and makes groups as the agent layer does (its `rows` each one's group).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { FolderError } from "../src/relationships/errors.ts";
import { folderNode } from "../src/relationships/tree/nodes.ts";
import { fileIn, mk, view } from "./list_view.ts";
import { type Row, withAgents } from "./relationships_home.ts";

/** relationships/ over `rows`, the agent service moving, merging, splitting and making groups in them; `reach`, the
 * asker's reach where the fixture's (its own group's agents) is not wanted. */
function home(rows: Row[], o: { reach?: (asker: string) => Row | undefined; start?: string } = {}) {
  const p = withAgents(rows);
  const groups = ["g", "h"];
  const made: string[] = [];
  const was = p.agents.call;
  const set = (ids: unknown[], g: string) => {
    for (const r of rows) if (ids.map(String).includes(String(r.session_id))) r.gatherer = g;
  };
  p.agents.call = async (op: string, a: Row = {}) => {
    if (op === "actors_reach") {
      const got = o.reach?.(String(a.actor));
      if (got) return got;
    }
    if (op === "group_names")
      return [...groups, ...rows.map((r) => String(r.gatherer)).filter((g) => g.startsWith("self:"))];
    if (op === "start_options") return { start_group: o.start ?? "g" };
    if (op === "move_plan") return { actors: a.agents, from: a.source, to: a.group, before: {}, after: {}, apps: [] };
    if (op === "move") {
      set(a.agents as unknown[], String(a.group));
      return { actors: a.agents, apps: [], joined: {}, from: a.source, to: a.group };
    }
    if (op === "split_group") {
      const c = String((a.agents as unknown[])[0]);
      set([c], `self:${c}`);
      return { group: `self:${c}`, actors: [c], apps: [], from: a.group };
    }
    if (op === "make_group") {
      const g = String(a.name).replace(/[^A-Za-z0-9_]/g, "_");
      groups.push(g);
      made.push(g);
      return { group: g, title: a.name };
    }
    if (op === "merge_plan")
      return {
        from: a.source,
        to: a.into,
        actors: rows.filter((r) => r.gatherer === a.source).length,
        before: {},
        apps: [],
      };
    if (op === "merge_groups") {
      const moving = rows.filter((r) => r.gatherer === a.source).map((r) => r.session_id);
      set(moving, String(a.into));
      groups.splice(groups.indexOf(String(a.source)), 1);
      return { group: a.into, actors: moving, apps: [], from: a.source };
    }
    return was(op, a);
  };
  const groupOf = (id: string) => rows.find((r) => r.session_id === id)?.gatherer;
  return { ...p, groups, made, groupOf };
}

const rows = (): Row[] => [
  { session_id: "a1", gatherer: "g", cwd: "", name: "Fix the editor" },
  { session_id: "a2", gatherer: "g", cwd: "" },
  { session_id: "b1", gatherer: "h", cwd: "" },
];

/** The folder rows of a `folders` answer, in order: [path, its actors' ids]; "(top)" first. */
function walked(got: Row): [string, string[]][] {
  const out: [string, string[]][] = [];
  const at = (r: Row) => {
    for (const f of (r.folders ?? []) as Row[]) {
      out.push([String(f.path), ((f.actors ?? []) as Row[]).map((a) => String(a.id))]);
      at(f);
    }
  };
  out.push(["(top)", ((got.actors ?? []) as Row[]).map((a) => String(a.id))]);
  at(got);
  return out;
}

describe("lighthouse actors, on one tree (step 35's untie)", () => {
  it("lists from the list's top the folders holding what the asker reaches, and empty ones -- not other groups'", async () => {
    const p = home([...rows(), { session_id: "ca", gatherer: "self:ca", cwd: "", role: "coordinator" }], {
      reach: (asker) =>
        asker === "ca"
          ? {
              gatherer: "self:ca",
              you: "ca",
              coordinator: true,
              agents: [
                { channel: "ca", id: "ca", group: "self:ca", coordinator: true },
                { channel: "a1", id: "a1", group: "g" },
                { channel: "a2", id: "a2", group: "g" },
                { channel: "b1", id: "b1", group: "h" },
              ],
            }
          : undefined,
    });
    p.places.over.setOver("ca", "all");
    const paper = mk(p, "Paper");
    const figs = mk(p, "Figures", paper);
    const lab = mk(p, "Lab");
    mk(p, "Inner", lab);
    mk(p, "Spare");
    fileIn(p, ["a1"], figs);
    fileIn(p, ["b1"], lab);
    const got = await p.places.actors.answer("a2", "folders", {});
    assert.equal(got.gatherer, "g");
    assert.equal(got.node, undefined, "an agent's root is the list's top");
    assert.deepEqual(walked(got), [
      ["(top)", ["a2"]],
      ["Paper", []],
      ["Paper/Figures", ["a1"]],
      ["Spare", []],
    ]);
    const a1 = (((got.folders as Row[])[0].folders as Row[])[0].actors as Row[])[0];
    assert.equal(a1.group, "g");
    assert.equal(a1.folder, "Paper/Figures");
    // each folder's link, from the list's top, for the asker to point the user to it
    assert.equal((got.folders as Row[])[0].link, "ag://platform/folder/Paper");
    assert.equal(((got.folders as Row[])[0].folders as Row[])[0].link, "ag://platform/folder/Paper/Figures");
    assert.deepEqual(
      walked(await p.places.actors.answer("ca", "folders", {})),
      [
        ["(top)", ["a2"]],
        ["Lab", ["b1"]],
        ["Lab/Inner", []],
        ["Paper", []],
        ["Paper/Figures", ["a1"]],
        ["Spare", []],
      ],
      "over everything: every folder",
    );
    const listed = await p.places.treeText("a2", "/");
    assert.doesNotMatch(listed, /Lab\//, "platform_ls: the same");
    assert.match(listed, /Paper\/ -- folder/);
  });

  it("moves agents of several groups into a folder made on the way, and --group regroups them where they are", async () => {
    const p = home([...rows(), { session_id: "c", gatherer: "self:c", cwd: "", role: "coordinator" }], {
      reach: (asker) =>
        asker === "c"
          ? {
              gatherer: "self:c",
              you: "c",
              coordinator: true,
              agents: [
                { channel: "c", id: "c", group: "self:c", coordinator: true },
                { channel: "a1", id: "a1", group: "g" },
                { channel: "b1", id: "b1", group: "h" },
              ],
            }
          : undefined,
    });
    p.places.over.setOver("c", "all");
    let got = await p.places.actors.answer("c", "move", { refs: ["a1", "b1"], folder: "Work/Drafts" });
    const drafts = view(p).folders.find((f) => f.name === "Drafts")?.id as number;
    assert.deepEqual([view(p).filed.a1, view(p).filed.b1], [drafts, drafts]);
    assert.equal(got.folder, "Work/Drafts");
    assert.deepEqual(
      (got.actors as Row[]).map((a) => [a.id, a.group]),
      [
        ["a1", "g"],
        ["b1", "h"],
      ],
    );
    await assert.rejects(
      p.places.actors.answer("c", "move", { refs: ["a1"], folder: "Elsewhere", group: "nope" }),
      (err: Error) => err instanceof FolderError && /no group "nope"/.test(err.message),
    );
    assert.equal(view(p).filed.a1, drafts, "refused before anything moved");
    got = await p.places.actors.answer("c", "move", { refs: ["a1", "b1"], folder: "Work/Drafts", group: "h" });
    assert.deepEqual([p.groupOf("a1"), p.groupOf("b1")], ["h", "h"]);
    assert.equal(got.group, "h");
    assert.deepEqual(
      p.asked("move").length,
      0,
      "(the fake's own moves are not kept in `asked`: what matters is each one's group, and where it is filed)",
    );
    assert.equal(view(p).filed.a1, drafts, "it stays where it is filed");
  });

  it("puts an agent on its own where it is filed", async () => {
    const p = home(rows());
    const f = mk(p, "F");
    fileIn(p, ["a2"], f);
    const got = await p.places.actors.answer("a1", "alone", { ref: "a2" });
    assert.equal(got.group, "self:a2");
    assert.equal(p.groupOf("a2"), "self:a2");
    assert.equal(view(p).filed.a2, f);
  });

  it("makes, renames, moves and deletes folders by path; split gives one a group, everything in it put there", async () => {
    const p = home(rows());
    const paper = mk(p, "Paper");
    fileIn(p, ["a1"], mk(p, "Figures", paper));
    fileIn(p, ["b1"], paper);
    await p.places.actors.answer("a2", "folder", { do: "new", name: "X/Y" });
    let got = await p.places.actors.answer("a2", "folder", { do: "rename", name: "x/y", to: "Z" });
    assert.deepEqual([got.done, got.to], ["rename", "Z"]);
    got = await p.places.actors.answer("a2", "folder", { do: "move", name: "X/Z", to: "top" });
    assert.equal(got.to, null);
    assert.ok(view(p).folders.some((f) => f.name === "Z" && f.parent === null));
    await p.places.actors.answer("a2", "folder", { do: "delete", name: "Z" });
    assert.ok(!view(p).folders.some((f) => f.name === "Z"));
    got = await p.places.actors.answer("a2", "folder", { do: "split", name: "Paper" });
    assert.equal(got.group, "Paper");
    assert.deepEqual([p.groupOf("a1"), p.groupOf("b1")], ["Paper", "Paper"], "whatever group each was in");
    assert.equal(p.places.filing.read().nodes.get(folderNode(paper))?.grp, "Paper", "its group setting");
    assert.ok(
      view(p).folders.some((f) => f.id === paper),
      "it stays a folder",
    );
    await assert.rejects(
      p.places.actors.answer("a2", "folder", { do: "rename", name: "top", to: "x" }),
      /which folder\?/,
    );
    await assert.rejects(
      p.places.actors.answer("a2", "folder", { do: "delete", name: "Nowhere" }),
      /no folder "Nowhere"/,
    );
  });

  it("names folders from a folder's coordinator agent's folder down", async () => {
    const p = home([...rows(), { session_id: "cf", gatherer: "g", cwd: "", role: "coordinator" }]);
    const paper = mk(p, "Paper");
    const figs = mk(p, "Figures", paper);
    fileIn(p, ["a1"], figs);
    p.places.over.setOver("cf", `folder:${paper}`);
    const got = await p.places.actors.answer("cf", "folders", {});
    assert.equal(got.node, "Paper");
    assert.deepEqual(walked(got), [
      ["(top)", []],
      ["Figures", ["a1"]],
    ]);
    await p.places.actors.answer("cf", "move", { refs: ["a2"], folder: "top" });
    assert.equal(view(p).filed.a2, paper, "its top: its folder");
    const text = await p.places.treeText("cf", "/");
    assert.match(text, /^\/ \(from your folder "Paper"\)/);
    assert.match(text, /Figures\/ -- folder · 1 item\(s\) directly in it/);
  });

  it("places a new agent in the asker's group: in its folder, the one it names, and a coordinator's over everything by the folder's setting", async () => {
    const p = home(
      [
        ...rows(),
        { session_id: "ca", gatherer: "self:ca", cwd: "", role: "coordinator" },
        { session_id: "cg", gatherer: "g", cwd: "", role: "coordinator" },
      ],
      {
        reach: (asker) =>
          asker === "ca"
            ? {
                gatherer: "self:ca",
                you: "ca",
                coordinator: true,
                agents: [{ channel: "ca", id: "ca", coordinator: true }],
              }
            : undefined,
        start: "g",
      },
    );
    p.places.over.setOver("ca", "all");
    const work = mk(p, "Work");
    fileIn(p, ["a1"], work);
    assert.deepEqual(await p.places.actors.placeNew("a1", null, null), { group: "g", folder: work });
    const got = await p.places.actors.placeNew("a1", "New/Inner", null);
    assert.equal(got.group, "g");
    assert.equal(view(p).folders.find((f) => f.id === got.folder)?.name, "Inner");
    await assert.rejects(p.places.actors.placeNew("a1", "Other", "h"), /h is not your group/);
    assert.ok(!view(p).folders.some((f) => f.name === "Other"), "refused before any folder is made");
    const lab = mk(p, "Lab");
    p.places.filing.folders.make("Sub", folderNode(lab));
    await p.places.treeCalls.setGroup({ node: folderNode(lab), group: "h" });
    assert.deepEqual(await p.places.actors.placeNew("ca", null, null), { group: "g", folder: null }, "the start group");
    assert.equal((await p.places.actors.placeNew("ca", "Lab/Sub", null)).group, "h", "the folder's setting");
    assert.equal((await p.places.actors.placeNew("ca", "Lab/Sub/New", null)).group, "h", "a folder still to be made");
    assert.equal((await p.places.actors.placeNew("ca", null, "h")).group, "h");
    // a coordinator agent over a group, or over everything, starts its actors where it is filed itself: beside it
    assert.deepEqual(await p.places.actors.placeNew("cg", null, null), { group: "g", folder: null }, "filed nowhere");
    fileIn(p, ["cg"], work);
    assert.deepEqual(await p.places.actors.placeNew("cg", null, null), { group: "g", folder: work }, "its folder");
    fileIn(p, ["ca"], lab);
    assert.deepEqual(
      await p.places.actors.placeNew("ca", null, null),
      { group: "h", folder: lab },
      "its folder's setting",
    );
    assert.deepEqual(
      await p.places.actors.placeSubagent("cg", null, null),
      { group: "g", folder: work },
      "a subagent too",
    );
    // (step 35) the list waiting to be made plain folders: an agent's new actor and subagent start all the same, their
    // group as where the asker is, filed nowhere, no folder made or led
    p.places.filing.paused = () => true;
    const folders = view(p).folders.length;
    assert.deepEqual(await p.places.actors.placeNew("a1", "Waiting/Here", null), { group: "g", folder: null });
    assert.deepEqual(await p.places.actors.placeSubagent("a1", null, null), { group: "g", folder: null });
    assert.equal(view(p).folders.length, folders, "no folder made, none led");
  });

  it("walks the list for platform_ls from the top, its own folder first", async () => {
    const p = home(rows());
    const work = mk(p, "Work");
    mk(p, "Lab");
    fileIn(p, ["a1"], work);
    const own = await p.places.treeText("a1", "");
    assert.match(own.split("\n")[0], /^\/Work$/);
    assert.match(own, /agent a1 "Fix the editor" -- /);
    const top = await p.places.treeText("a1", "/");
    assert.match(top, /Lab\/ -- folder/, "an empty folder: no one's");
    assert.match(top, /Work\/ -- folder · 1 item\(s\) directly in it · link ag:\/\/platform\/folder\/Work$/m);
    assert.match(top, /Lab\/ -- folder · link ag:\/\/platform\/folder\/Lab$/m);
    assert.match(top, /agent a2 /);
    await assert.rejects(p.places.treeText("a1", "Nowhere"), /no folder "Nowhere"/);
  });
});

describe("lighthouse groups, groups no places in the list (step 35's untie)", () => {
  const manage = (p: ReturnType<typeof home>, body: Row) => p.places.manage.answer(body);

  it("lists the groups with their agents, and shows where each is filed", async () => {
    const p = home(rows());
    const f = mk(p, "Paper");
    fileIn(p, ["a1"], f);
    const got = await manage(p, { op: "list" });
    assert.deepEqual((got.said as string[]).slice(1), ["- g: 2 agents", "- h: 1 agent"]);
    const shown = (await manage(p, { op: "show", group: "g" })).said as string[];
    assert.ok(shown.includes("- a1 -- idle, in Paper"), shown.join("\n"));
    assert.ok(shown.includes("- a2 -- idle, at the list's top"), shown.join("\n"));
  });

  it("merges a group into another, nothing moved in the list; --folder, --keep and `folder ... parent` refused", async () => {
    const p = home(rows());
    const f = mk(p, "Lab");
    fileIn(p, ["b1"], f);
    const dry = await manage(p, { op: "merge", group: "h", into: "g", dry_run: true });
    assert.equal(dry.done, false);
    assert.equal(
      (dry.said as string[])[0],
      "h will be removed. Its 1 agent joins g and shares context with its 2 agents from its next call.",
    );
    assert.ok((dry.said as string[]).includes("Nothing moves in the list: each stays where it is filed."));
    assert.equal(p.groupOf("b1"), "h", "a dry run changes nothing");
    const done = await manage(p, { op: "merge", group: "h", into: "g" });
    assert.equal(done.done, true);
    assert.equal(p.groupOf("b1"), "g");
    assert.equal(view(p).filed.b1, f);
    await assert.rejects(manage(p, { op: "merge", group: "g", into: "g", folder: "Lab" }), /moves nothing in the list/);
    await assert.rejects(manage(p, { op: "folder", path: "Lab", to: "parent" }), /part of no group/);
  });

  it("merges a group a folder's setting names: says so, then the folder starts things in the other group", async () => {
    const p = home(rows());
    const f = mk(p, "Lab");
    await manage(p, { op: "group", path: "Lab", group: "h" });
    const dry = (await manage(p, { op: "merge", group: "h", into: "g", dry_run: true })).said as string[];
    assert.ok(dry.includes("What starts in the folder Lab joins g from now on (its group setting)."), dry.join("\n"));
    await manage(p, { op: "merge", group: "h", into: "g" });
    // the agent layer tells the platform the merge (callbacks.ts), as it does once it is made
    await p.places.application.groupsChanged({
      tag: "group_merged",
      source: "h",
      group: "g",
      agents: ["b1"],
      apps: [],
      replaced: {},
    });
    assert.equal(p.places.filing.read().nodes.get(folderNode(f))?.grp, "g", "the folder names the group merged into");
    const shown = (await manage(p, { op: "show", group: "g" })).said as string[];
    assert.ok(
      shown.includes("- what starts in the folder Lab joins it (the folder's group setting)"),
      shown.join("\n"),
    );
  });

  it("merges the home's start group: says the list's top starts in the other from now on", async () => {
    const p = home(rows(), { start: "h" });
    const said = (await manage(p, { op: "merge", group: "h", into: "g", dry_run: true })).said as string[];
    assert.ok(said.includes("New agents from the list's top start in g from now on."), said.join("\n"));
    const other = (await manage(home(rows()), { op: "merge", group: "h", into: "g", dry_run: true })).said as string[];
    assert.ok(!other.join("\n").includes("list's top"), "not the start group: nothing said of the top");
  });

  it("gives a folder a group of its own, everything in it put there; puts an agent in its folder's group", async () => {
    const p = home(rows());
    const paper = mk(p, "Paper");
    fileIn(p, ["a1"], mk(p, "Figures", paper));
    fileIn(p, ["b1"], paper);
    const dry = await manage(p, { op: "folder", path: "Paper", to: "own", dry_run: true });
    assert.deepEqual(dry.said, [
      "Paper gets a group of its own, named Paper: it becomes the folder's group setting, so what starts in it from " +
        "now on joins it.",
      "Its 2 agents leave g, h and join it, staying where they are filed, and share context with each other only. " +
        "They rebuild their context at the next call.",
    ]);
    assert.deepEqual(p.made, [], "said only");
    const done = await manage(p, { op: "folder", path: "Paper", to: "own" });
    assert.equal(done.done, true);
    assert.deepEqual([p.groupOf("a1"), p.groupOf("b1")], ["Paper", "Paper"]);
    // b1 back by its folder's setting (Paper's), after it was put in h
    await manage(p, { op: "actor", actor: "b1", to: "h" });
    assert.equal(p.groupOf("b1"), "h");
    const back = await manage(p, { op: "actor", actor: "b1", to: "folder" });
    assert.equal(back.done, true);
    assert.equal(p.groupOf("b1"), "Paper");
    await assert.rejects(manage(p, { op: "actor", actor: "b1", to: "folder" }), /already/);
    // at the top: the home's start group
    await manage(p, { op: "actor", actor: "a2", to: "h" });
    await manage(p, { op: "actor", actor: "a2", to: "folder" });
    assert.equal(p.groupOf("a2"), "g");
  });

  it("sets a folder's group by its path from the top, saying what an unset gives", async () => {
    const p = home(rows());
    const paper = mk(p, "Paper");
    fileIn(p, ["a1"], paper);
    const got = await manage(p, { op: "group", path: "Paper", group: "h", move: true, dry_run: true });
    assert.deepEqual(got.said, [
      "What starts in Paper from now on joins h.",
      "Its agent leaves g and joins h, staying where it is filed. It rebuilds its context at the next call.",
    ]);
    await manage(p, { op: "group", path: "Paper", group: "h", move: true });
    assert.equal(p.groupOf("a1"), "h");
    const unset = await manage(p, { op: "group", path: "Paper", group: "", dry_run: true });
    assert.equal(
      (unset.said as string[])[0],
      "What starts in Paper from now on gets what the folder it is in gives (g now).",
    );
    await assert.rejects(manage(p, { op: "group", path: "Nowhere", group: "h" }), /no folder "Nowhere"/);
  });
});
