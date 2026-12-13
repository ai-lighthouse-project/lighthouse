import { describe, expect, it } from "vitest";
import { buildList } from "./model";
import { buildRail, type RailView } from "./rail-model";
import { appNoticesOf, noticeOf } from "../core/api/testing";
import { actor, app, ctxOf, gatherer, viewOf } from "./testing";

const railOf = (over: Partial<RailView> = {}): RailView => ({
  show: { folders: true, saved: false, closed: false },
  busyFolded: new Set(),
  at: null,
  dragging: false,
  ...over,
});

describe("app tasks in Agents", () => {
  const agent = actor("g", "own", {
    status: "idle",
    role: JSON.stringify({ app: "notepad", key: "i1" }),
  });
  const group = gatherer("g", [agent], {
    apps: { i1: appNoticesOf({ last: 50, notices: [noticeOf({ title: "New message" })] }) },
  });
  const filed = ctxOf(
    {
      gatherers: [group],
      tree: { folders: [{ id: 1, parent: null, name: "App agents" }], filed: { own: 1, "app:i1": 1 } },
      tasks: { tasks: [{ id: 9, name: null }], tasked: { own: 9, "app:i1": 9 } },
    },
    { apps: { g: [app("g", "i1")] } },
  );

  it("keeps an app notification off its agent task, agent, and folder", () => {
    const model = buildList(filed, viewOf({ foldersOpen: new Set(["1"]) }));
    expect(model.top[0]).toMatchObject({
      kind: "folder",
      tally: { notified: 0, idle: 1 },
      kids: [{ kind: "task", status: ["idle", "Idle"], what: "1 agent" }],
    });
  });

  it("(44.8) draws an app's task in the folder its agents are filed in -- App agents -- not over the tree", () => {
    const model = buildList(filed, viewOf({ foldersOpen: new Set(["1"]) }));
    expect(model.tasks).toEqual([]);
    expect(model.top).toHaveLength(1);
    expect((model.top[0] as { kids: { key: string }[] }).kids.map((k) => k.key)).toEqual(["g/task:9"]);
    // folded: in neither place, its folder's line counting its agent
    const folded = buildList(filed, viewOf());
    expect(folded.tasks).toEqual([]);
    expect(folded.top[0]).toMatchObject({ kind: "folder", open: false, kids: null });
  });

  it("keeps an open or shown task in view under its folder's line while the folder is folded, in the list and the rail", () => {
    const shown = viewOf({ selectedTask: "g\u0000t9", open: [["g", "own"]] });
    const folded = buildList(filed, shown);
    expect(folded.top[0]).toMatchObject({
      kind: "folder",
      open: false,
      peek: [{ kind: "task", key: "g/task:9", current: true }],
    });
    const rail = buildRail(filed, shown, railOf({ busyFolded: new Set(["1"]) }));
    expect(rail.nodes.map((n) => n.key)).toEqual(["f:1", "t:g/9"]);
    // not shown: only its folder's line
    expect(buildRail(filed, viewOf(), railOf({ busyFolded: new Set(["1"]) })).nodes.map((n) => n.key)).toEqual(["f:1"]);
  });

  it("shows the stopped agent once while its app is open and restores its Closed entry when the app closes", () => {
    const home = { ...filed.home, gatherers: [gatherer("g", [{ ...agent, status: "closed" }])] };
    const shown = viewOf({ foldersOpen: new Set(["1"]), open: [["g", "own"]] });
    const withApp = ctxOf(home, { apps: { g: [app("g", "i1")] } });
    expect(buildList(withApp, shown).top[0]).toMatchObject({
      kind: "folder",
      kids: [{ kind: "task", key: "g/task:9", status: ["closed", "Closed"], faces: [{ a: { channel: "own" } }] }],
    });
    expect(buildRail(withApp, shown, railOf()).nodes[0]).toMatchObject({
      kind: "folder",
      kids: [{ kind: "task", key: "t:g/9", status: ["closed", "Closed"] }],
    });
    expect(buildList(ctxOf(home), shown).top[0]).toMatchObject({
      kind: "folder",
      kids: [{ kind: "fold", name: "Closed", kids: [{ kind: "actor", key: "g/own" }] }],
    });
  });

  it("keeps the direct row for a regular agent that joins an app", () => {
    const joined = ctxOf(
      { ...filed.home, gatherers: [gatherer("g", [{ ...agent, role: undefined }])] },
      { apps: { g: [app("g", "i1")] } },
    );
    expect(buildList(joined, viewOf({ foldersOpen: new Set(["1"]) })).top[0]).toMatchObject({
      kind: "folder",
      kids: [
        { kind: "task", key: "g/task:9" },
        { kind: "actor", key: "g/own" },
      ],
    });
  });

  it("keeps a task the reader moved to the list's top there, over the tree", () => {
    const moved = ctxOf(
      {
        gatherers: [group],
        tree: { folders: [{ id: 1, parent: null, name: "App agents" }], filed: {} },
        tasks: { tasks: [{ id: 9, name: null }], tasked: { own: 9, "app:i1": 9 } },
      },
      { apps: { g: [app("g", "i1")] } },
    );
    const model = buildList(moved, viewOf({ foldersOpen: new Set(["1"]) }));
    expect(model.tasks.map((t) => t.key)).toEqual(["g/task:9"]);
  });

  it("draws the rail's task tile in its folder too, and in the folder drilled into", () => {
    const rail = buildRail(filed, viewOf(), railOf());
    expect(rail.tasks).toEqual([]);
    expect(rail.nodes[0]).toMatchObject({ kind: "folder", key: "f:1" });
    const kids = (rail.nodes[0] as { kids: { key: string }[] }).kids.map((k) => k.key);
    expect(kids).toEqual(["t:g/9"]);
    const drilled = buildRail(filed, viewOf(), railOf({ at: { f: 1 } }));
    expect(JSON.stringify(drilled.nodes)).toContain('"key":"t:g/9"');
  });
});
