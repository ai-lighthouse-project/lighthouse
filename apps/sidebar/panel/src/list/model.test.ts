// The list's view-model: what aside#agents draws, in its order, from a home and what is shown -- (DESIGN.md 44.8) its
// Apps part, every app open, over one tree from the list's top (step 35) of its agents, whatever group each row is in.
import { describe, expect, it } from "vitest";
import { buildList, type ActorRow, type FolderNode, type FoldNode, type Node } from "./model";
import type { ListView } from "./rows";
import { appListedOf } from "../core/api/testing";
import { actor, app, ctxOf, gatherer, viewOf } from "./testing";

/** A node, as its key, and what is in it, so a list reads as an outline. */
function outline(n: Node): unknown {
  switch (n.kind) {
    case "folder":
      return [n.key, n.kids ? n.kids.map(outline) : n.peek.map(outline)];
    case "fold":
      return [n.says, n.kids.map(outline)];
    default:
      return n.key;
  }
}
/** (44.8) The Apps part's rows with an app's several windows as their own rows (its line's kids). */
const folder = (id: number, name: string, more: Record<string, unknown> = {}) => ({
  id,
  parent: null,
  name,
  closed: null,
  hidden: null,
  ...more,
});

describe("the list", () => {
  const crew = actor("g", "crew", { role: "coordinator" });
  const newer = actor("g", "new", { created: 5 }),
    older = actor("g", "old", { created: 1, status: "running" });
  const inFolder = actor("g", "inf", { created: 3 }),
    closed = actor("g", "shut", { status: "closed", last: 50 }),
    saved = actor("g", "kept", { status: "closed", last: 60 });
  const t1 = actor("g", "t1", { created: 4, status: "asking" }),
    t2 = actor("g", "t2", { created: 2 });
  const g = gatherer("g", [crew, newer, older, inFolder, closed, saved, t1, t2]);
  const home = {
    start_group: "g",
    gatherers: [g],
    tree: { folders: [folder(1, "F")], filed: { inf: 1 } },
    saved: { g: { kept: "2026-01-01" } },
    tasks: { tasks: [{ id: 9, name: null }], tasked: { t1: 9, t2: 9, "app:i1": 9 } },
  };
  const apps = { g: [app("g", "i1"), app("g", "i2")] };

  it("keeps the app's agent task and its individual members accessible under Agents", () => {
    const m = buildList(ctxOf(home, { apps }), viewOf());
    expect(m.tasks).toHaveLength(1);
    expect(m.tasks[0]).toMatchObject({ status: ["asking", "Waiting for you"] });
  });

  it("draws a lead at its folder's top, as any coordinator agent over a folder, and folds it away as one (step 26)", () => {
    const lead = actor("g", "p", { role: "coordinator", over: "folder:1", lead: true, created: 2 });
    const sub = actor("g", "s1", { created: 3 });
    const crewOf2 = actor("g", "c2", { role: "coordinator", over: "folder:2" });
    const led = {
      start_group: "g",
      gatherers: [gatherer("g", [lead, sub, crewOf2])],
      tree: { folders: [folder(1, "Lead"), folder(2, "Team")], filed: { s1: 1 } },
    };
    const view = viewOf({ foldersOpen: new Set(["1", "2"]) });
    const top = buildList(ctxOf(led), view).top;
    expect(top.map(outline)).toEqual([
      ["folder:1", ["g/p", "g/s1"]], // the lead at its folder's top, then its subagents -- no longer where it is filed
      ["folder:2", ["g/c2"]], // (a coordinator agent the user started: the same)
    ]);
    expect((top[0] as FolderNode).kids![0]).toMatchObject({
      kind: "actor",
      group: "Coordinator agent",
      coordinator: true,
    });
    // folded, a folder's coordinator agent folds away with the rest -- never a face on its line -- unless it is open
    // in a pane, as its actors are: a lead's as any
    const peeks = (view: ListView) =>
      (buildList(ctxOf(led), view).top as FolderNode[]).map((f) => [f.kids, f.peek.map((r) => r.key)]);
    expect(peeks(viewOf())).toEqual([
      [null, []],
      [null, []],
    ]);
    expect(
      peeks(
        viewOf({
          open: [
            ["g", "c2"],
            ["g", "p"],
          ],
        }),
      ),
    ).toEqual([
      [null, ["g/p"]],
      [null, ["g/c2"]],
    ]);
    // ordinary again (its folder gone): back where it is filed, an actor among the others
    const after = {
      gatherers: [gatherer("g", [actor("g", "p", { created: 2 }), sub])],
      tree: { folders: [], filed: {} },
    };
    expect(buildList(ctxOf(after), viewOf()).top.map(outline)).toEqual(["g/s1", "g/p"]);
  });

  it("opens folds and folders as the reader left them; folded, keeps those open in a pane in view", () => {
    const view = viewOf({
      foldersOpen: new Set(["1"]),
      foldOpen: { Closed: new Set(["top"]), Saved: new Set() },
      open: [["g", "kept"]],
    });
    const top = buildList(ctxOf(home, { apps }), view).top;
    expect(top.map(outline)).toEqual([
      "g/crew",
      "g/new",
      "g/t1",
      "g/t2",
      "g/old",
      ["1 saved", ["g/kept"]], // folded, but open in a pane
      ["1 closed", ["g/shut"]],
      ["folder:1", ["g/inf"]],
    ]);
    expect((top[5] as FoldNode).kids[0]).toMatchObject({ group: "Saved", open: true, saved: true });
  });

  it("marks the row in focus, those open, the one being named, and the selection", () => {
    const view = viewOf({
      focused: ["g", "new"],
      selected: ["g", "new"],
      open: [
        ["g", "new"],
        ["g", "old"],
      ],
      renaming: { g: "g", c: "old" },
      picks: { g: "g", cs: new Set(["new", "old"]) },
      tab: (k) => (k === "g\u0000new" ? { n: 2, here: true } : null),
    });
    const m = buildList(ctxOf(home, { apps }), view);
    const by = Object.fromEntries(m.top.filter((n): n is ActorRow => n.kind === "actor").map((r) => [r.a.channel, r]));
    expect(by.new).toMatchObject({
      current: true,
      open: false,
      picked: true,
      checked: true,
      tab: { n: 2, here: true },
    });
    expect(by.old).toMatchObject({ current: false, open: true, naming: true });
    // this page's own pane out of sight: neither in focus nor open
    const away = buildList(ctxOf(home, { apps }), { ...view, away: true });
    expect(away.top.find((n) => n.kind === "actor" && n.a.channel === "new")).toMatchObject({
      current: false,
      open: false,
    });
  });

  it("says each row's line: its name, else what it was asked, else nothing yet", () => {
    const named = actor("h", "n", { name: { text: "Parser", by: "user" }, last_user_message: "fix it" });
    const asked = actor("h", "a", { last_user_message: "line one\nline two" });
    const m = buildList(
      ctxOf({ start_group: "h", gatherers: [gatherer("h", [named, asked, actor("h", "x")])] }),
      viewOf(),
    );
    expect(m.top.map((n) => (n as ActorRow).label)).toEqual([
      { text: "Parser", cls: "" },
      { text: "line one", cls: "unnamed" },
      { text: "No message yet", cls: "none" },
    ]);
  });

  it("(step 35) draws every group's rows where they are filed and retains the folder's starting group", () => {
    const d1 = actor("default", "d1", { created: 5 }),
      g1 = actor("g", "g1", { created: 4 }),
      g2 = actor("g", "g2", { created: 3 }),
      d2 = actor("default", "d2", { created: 2 });
    const ctx = ctxOf(
      {
        start_group: "default",
        gatherers: [gatherer("default", [d1, d2]), gatherer("g", [g1, g2], { title: "Lab" })],
        tree: { folders: [folder(1, "Paper", { group: "g" })], filed: { g2: 1, d2: 1, "app:a1": 1 } },
      },
      { apps: { g: [app("g", "a1")], default: [app("default", "a2")] } },
    );
    const list = buildList(ctx, viewOf({ foldersOpen: new Set(["1"]) }));
    expect(list.top.map(outline)).toEqual(["default/d1", "g/g1", ["folder:1", ["g/g2", "default/d2"]]]);
    const paper = list.top[2] as FolderNode;
    expect(paper.g?.name).toBe("g");
    expect(list.top.map((n) => n.key)).not.toContain("g"); // no group box
  });

  it("(step 34c) says the Lighthouse instance an agent runs on, or an app is placed on, where it is not this one", () => {
    const there = actor("g", "a", { created: 3, session: { ...actor("g", "a").session!, machine: "mac-client" } });
    const here = actor("g", "b", { created: 2 });
    const ctx = ctxOf(
      { start_group: "g", gatherers: [gatherer("g", [there, here])] },
      {
        apps: {
          g: [app("g", "p1", { inst: { machine: "mac-client" } }), app("g", "p2", { inst: { machine: "local" } })],
        },
      },
    );
    const m = buildList(ctx, viewOf());
    const rows = m.top as ActorRow[];
    expect(rows.map((r) => [r.key, r.onInstance ?? null])).toEqual([
      ["g/a", "mac-client"],
      ["g/b", null],
    ]);
  });

  it("(step 35) says, once the list has waited to be made plain folders, which group and where the log is", () => {
    const base = { start_group: "g", gatherers: [gatherer("g", [actor("g", "a")])] };
    expect(buildList(ctxOf(base), viewOf()).wait).toBeNull();
    const said = buildList(
      ctxOf({
        ...base,
        list_update: {
          state: "waiting",
          why: "Lighthouse could not read the group duckloop (database is locked)",
          log: "/h/logs/platform.log",
        },
      }),
      viewOf(),
    ).wait;
    expect(said).toContain("could not read the group duckloop");
    expect(said).toContain("moving and filing wait; agents start, work and open apps as ever");
    expect(said).toContain("/h/logs/platform.log");
  });

  it("leaves hidden folders out, each in the line of hidden folders, their agents not counted", () => {
    const ctx = ctxOf({
      start_group: "g",
      gatherers: [gatherer("g", [actor("g", "a", { status: "running" }), actor("g", "b", { status: "running" })])],
      tree: { folders: [folder(1, "Old", { hidden: "hidden" }), folder(2, "In", { parent: 1 })], filed: { a: 2 } },
    });
    const m = buildList(ctx, viewOf({ foldersOpen: new Set(["1", "2"]) }));
    expect(m.top.map(outline)).toEqual(["g/b"]);
    expect(m.hidden.map((h) => [h.f.id, h.title])).toEqual([[1, "Old"]]);
    expect(m.totals.running).toBe(1);
  });

  it("lists an agent on its own where it is filed, closed in its box's closed line, and the coordinator over everything first", () => {
    const shut = gatherer("self:a", [actor("self:a", "a", { status: "closed" })], { alone: true });
    const live = gatherer("self:b", [actor("self:b", "b", { created: 9 })], { alone: true });
    const top = gatherer("self:c", [actor("self:c", "c", { role: "coordinator", over: "all", created: 1 })], {
      alone: true,
    });
    const m = buildList(ctxOf({ start_group: "g", gatherers: [gatherer("g", []), shut, live, top] }), viewOf());
    expect(m.top.map(outline)).toEqual(["self:c/c", "self:b/b", ["1 closed", []]]);
    expect(m.top[0]).toMatchObject({ coordinator: true, label: { text: "Coordinates the list root", cls: "none" } });
    expect(buildList(ctxOf({ gatherers: [] }), viewOf()).empty).toBe("No agents yet.");
  });

  it("lists a coordinator agent closed or saved in its box's line, as any agent -- open, at its node's top", () => {
    const crew = actor("g", "crew", { role: "coordinator", status: "closed", last: 300 });
    const team = actor("g", "team", { role: "coordinator", over: "folder:1", status: "closed" });
    const shut = actor("g", "shut", { status: "closed", last: 200 });
    const ctx = ctxOf({
      start_group: "g",
      gatherers: [gatherer("g", [crew, team, shut])],
      tree: { folders: [folder(1, "Team")], filed: {} },
    });
    const opened = viewOf({
      foldersOpen: new Set(["1"]),
      foldOpen: { Closed: new Set(["top", "f1"]), Saved: new Set() },
    });
    const top = buildList(ctx, opened).top;
    expect(top.map(outline)).toEqual([
      ["2 closed", ["g/crew", "g/shut"]], // the group's, filed at the top: the latest first
      ["folder:1", [["1 closed", ["g/team"]]]], // its folder's coordinator agent, closed: in the folder's closed line
    ]);
    expect((top[0] as FoldNode).kids[0]).toMatchObject({ coordinator: true, group: "Closed" });
    // saved, in the saved line; open again, first at the top
    const saved = ctxOf({
      start_group: "g",
      gatherers: [gatherer("g", [crew, shut])],
      saved: { g: { crew: "2026-01-01" } },
    });
    expect(buildList(saved, viewOf()).top.map(outline)).toEqual([
      ["1 saved", []],
      ["1 closed", []],
    ]);
    const back = ctxOf({ start_group: "g", gatherers: [gatherer("g", [{ ...crew, status: "idle" }, shut])] });
    expect(buildList(back, viewOf()).top.map(outline)).toEqual(["g/crew", ["1 closed", []]]);
  });

  it("(44.8) draws a coordinator agent sharing a task with apps as its own row, first; with the task marked under Agents", () => {
    const crew = actor("g", "crew", { role: "coordinator" });
    const ctx = ctxOf(
      {
        start_group: "g",
        gatherers: [gatherer("g", [actor("g", "a1"), crew])],
        tasks: { tasks: [{ id: 7, name: null }], tasked: { crew: 7, "app:i1": 7 } },
      },
      { apps: { g: [app("g", "i1"), app("g", "i2")] } },
    );
    const m = buildList(ctx, viewOf());
    expect(m.top.map(outline)).toEqual(["g/crew", "g/a1"]);
    expect(m.tasks[0]).toMatchObject({ kind: "task", coordinator: true, what: "1 agent" });
  });

  it("shows a closed folder in its parent's closed line, all it holds under it once opened", () => {
    const b1 = actor("g", "b1", { status: "closed", last: 900 });
    const ctx = ctxOf({
      gatherers: [gatherer("g", [b1])],
      tree: { folders: [folder(1, "Done", { closed: "1970-01-01T00:16:40Z" })], filed: { b1: 1 } },
    });
    const view = viewOf({ foldOpen: { Closed: new Set(["top"]), Saved: new Set() } });
    const [fold] = buildList(ctx, view).top as FoldNode[];
    expect(fold.says).toBe("1 closed");
    expect(fold.title).toBe("Hide the closed folders and agents");
    expect(fold.kids[0]).toMatchObject({ closed: true, held: 1, kids: null });
    const opened = buildList(ctx, { ...view, foldersOpen: new Set(["1"]) });
    const inside = (opened.top[0] as FoldNode).kids[0] as FolderNode;
    expect(inside.kids!.map(outline)).toEqual(["g/b1"]);
  });

  it("draws an agent in a task with its own executor alone, as its own row: an app with no panel is no item (25.3)", () => {
    const solo = actor("g", "solo", { created: 6 }),
      duo1 = actor("g", "d1", { created: 4 }),
      duo2 = actor("g", "d2", { created: 3 }),
      paired = actor("g", "pd", { created: 2 });
    const executor = (id: string) => app("g", id, { app: appListedOf("executor", { label: "Executor", panel: null }) });
    const pad = app("g", "p1", { app: appListedOf("notepad", { label: "Notepad", panel: "panel/index.html" }) });
    const ctx = ctxOf(
      {
        start_group: "g",
        gatherers: [gatherer("g", [solo, duo1, duo2, paired])],
        tasks: {
          tasks: [
            { id: 1, name: null },
            { id: 2, name: null },
            { id: 3, name: null },
          ],
          tasked: { solo: 1, "app:x1": 1, d1: 2, d2: 2, "app:x2": 2, pd: 3, "app:x3": 3, "app:p1": 3 },
        },
      },
      { apps: { g: [executor("x1"), executor("x2"), executor("x3"), pad] } },
    );
    const m = buildList(ctx, viewOf());
    // Each agent keeps its own row. Both shared tasks display agent counts, regardless of their apps.
    expect(m.top.map(outline)).toEqual(["g/solo", "g/d1", "g/d2", "g/pd"]);
    expect(m.top[0]).toMatchObject({
      kind: "actor",
      task: "g\u0000t1",
      ofApp: false,
      label: { text: "No message yet" },
    });
    expect(m.top[1]).toMatchObject({ kind: "actor", task: "g\u0000t2", ofApp: false });
    expect(m.top[3]).toMatchObject({ kind: "actor", task: "g\u0000t3", ofApp: true });
    expect(m.tasks.map(outline)).toEqual(["g/task:3", "g/task:2"]);
    expect(m.tasks[0]).toMatchObject({ kind: "task", what: "1 agent" });
    expect(m.tasks[1]).toMatchObject({ kind: "task", what: "2 agents", apps: [] });
  });

  it("puts the form for a new agent under the line of the folder it starts in, or at the top", () => {
    const at = (folderId: number | null) => {
      const m = buildList(ctxOf(home, { apps }), viewOf({ adding: { folder: folderId } }));
      return [m.adding, (m.top.find((n) => n.kind === "folder") as FolderNode).adding];
    };
    expect(at(null)).toEqual([true, false]);
    expect(at(1)).toEqual([false, true]);
  });

  it("(step 35) draws a group's coordinator agent filed in a folder at its top, above its folders", () => {
    const crew = actor("g", "crew", { role: "coordinator" }),
      a1 = actor("g", "a1", { created: 5 });
    const ctx = ctxOf({
      start_group: "default",
      gatherers: [gatherer("default", []), gatherer("g", [crew, a1], { title: "Lab" })],
      tree: {
        folders: [
          folder(1, "lab", { group: "g" }),
          folder(2, "Sub", { parent: 1 }),
          folder(3, "Other", { group: "g" }),
        ],
        filed: { crew: 1, a1: 1 },
      },
    });
    const top = buildList(ctx, viewOf({ foldersOpen: new Set(["1"]) })).top as FolderNode[];
    expect(top.map(outline)).toEqual([
      ["folder:1", ["g/crew", ["folder:2", []], "g/a1"]],
      ["folder:3", []],
    ]);
  });

  it("(step 35) orders folders by their kept place, then by name; at the top under its rows, a new one's name typed first", () => {
    const loose = actor("default", "loose", { created: 5 }),
      inA = actor("default", "ina", { created: 4 });
    const ctx = ctxOf({
      start_group: "default",
      gatherers: [gatherer("default", [loose, inA])],
      tree: {
        folders: [
          folder(1, "zeta", { pos: 1 }),
          folder(2, "Alpha"),
          folder(3, "personal", { pos: 0 }),
          folder(4, "beta"),
          folder(5, "b2", { parent: 3 }),
          folder(6, "a2", { parent: 3, pos: 0 }),
        ],
        filed: { ina: 2 },
      },
    });
    const top = buildList(ctx, viewOf({ foldersOpen: new Set(["3"]) })).top;
    // a kept place first, by it (personal, zeta), then by name (Alpha, beta); in a folder, the same
    expect(top.map(outline)).toEqual([
      "default/loose",
      [
        "folder:3",
        [
          ["folder:6", []],
          ["folder:5", []],
        ],
      ],
      ["folder:1", []],
      ["folder:2", []],
      ["folder:4", []],
    ]);
    const naming = buildList(ctx, viewOf({ folderEdit: { id: null, parent: null } })).top.map((n) => n.key);
    expect(naming.slice(0, 3)).toEqual(["default/loose", "folder:new:", "folder:3"]);
    const inside = buildList(ctx, viewOf({ foldersOpen: new Set(["3"]), folderEdit: { id: null, parent: 3 } })).top;
    expect((inside[1] as FolderNode).kids!.map((n) => n.key)).toEqual(["folder:new:3", "folder:6", "folder:5"]);
  });
});

describe("a closed line of many", () => {
  // the latest active first: c0 the newest
  const many = Array.from({ length: 45 }, (_, i) => actor("g", `c${i}`, { status: "closed", last: 1000 - i }));
  const ctx = ctxOf({ gatherers: [gatherer("g", many)] });
  const open = { foldOpen: { Closed: new Set(["top"]), Saved: new Set<string>() } };
  const keys = (f: FoldNode) => f.kids.map((k) => k.key);
  const first = (n: number) => many.slice(0, n).map((a) => `g/${a.channel}`);
  const fold = (view: ListView) => buildList(ctx, view).top[0] as FoldNode;

  it("lists its newest 20 open, and 20 more for each press of its Show more", () => {
    const f = fold(viewOf(open));
    expect(f.says).toBe("45 closed"); // (its count: all of them)
    expect(keys(f)).toEqual(first(20));
    expect(f.more).toBe(25);
    const once = fold(viewOf({ ...open, closedPages: new Map([["top", 1]]) }));
    expect(keys(once)).toEqual(first(40));
    expect(once.more).toBe(5);
    const all = fold(viewOf({ ...open, closedPages: new Map([["top", 2]]) }));
    expect(keys(all)).toEqual(first(45));
    expect(all.more).toBe(0);
  });

  it("keeps one further down open in a pane listed; folded, it lists only those, with no Show more", () => {
    const f = fold(viewOf({ ...open, open: [["g", "c44"]] }));
    expect(keys(f)).toEqual([...first(20), "g/c44"]);
    expect(f.more).toBe(24);
    const folded = fold(viewOf({ open: [["g", "c44"]] }));
    expect(keys(folded)).toEqual(["g/c44"]);
    expect(folded.more).toBe(0);
  });

  it("lists every saved agent: only a closed line is cut short", () => {
    const kept = Array.from({ length: 25 }, (_, i) => actor("g", `s${i}`, { status: "closed", last: 500 - i }));
    const saved = { g: Object.fromEntries(kept.map((a) => [a.channel, "2026-01-01"])) };
    const view = viewOf({ foldOpen: { Closed: new Set(), Saved: new Set(["top"]) } });
    const [f] = buildList(ctxOf({ gatherers: [gatherer("g", kept)], saved }), view).top as FoldNode[];
    expect(f.says).toBe("25 saved");
    expect(f.kids).toHaveLength(25);
    expect(f.more).toBe(0);
  });
});
