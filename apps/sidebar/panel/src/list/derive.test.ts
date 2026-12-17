// The list's derivations from the home: statuses and groups, messages between actors, folders (one tree: step 35),
// tasks, gatherers.
import { describe, expect, it } from "vitest";
import { appNoticesOf, noticeOf, sessionOf } from "../core/api/testing";
import { askedOf, crewLine, envelope } from "@lighthouse/ui/envelope";
import { crewAt, crewPlace, gathererCounts, groupCrew, titleOf, totals } from "./groups";
import { appStatusOf, closeHow, discardable, groupOf, savedAs, statusOf } from "./status";
import {
  taskActors,
  taskItems,
  taskLead,
  taskName,
  taskOf,
  taskStatus,
  taskWhat,
  withTasks,
  itemFolder,
  keptAs,
} from "./tasks";
import {
  boxGroups,
  closedSays,
  folderOf,
  folderPath,
  folderTally,
  hiddenAt,
  hiddenFolders,
  kidFolders,
  shownClosed,
  within,
} from "./tree";
import { actor, app, ctxOf, gatherer } from "./testing";
import { closeSays, closeWhat } from "./folder-edits";

describe("an agent's status and group", () => {
  const g = gatherer("g", []);
  it("says what the page started first, then a turn opened ahead, then what the server decided", () => {
    const ctx = ctxOf({ gatherers: [g] }, { opened: ["c2"], seenAt: { "g\u0000c1": 100, "g\u0000c2": 100 } });
    expect(statusOf(ctx, actor("g", "c1", { session: sessionOf({ status: "starting" }), status: "asking" }))).toEqual([
      "building",
      "Starting",
    ]);
    expect(statusOf(ctx, actor("g", "c1", { session: sessionOf({ status: "idle", queued: ["hi"] }) }))).toEqual([
      "running",
      "Running",
    ]);
    expect(statusOf(ctx, actor("g", "c1", { session: sessionOf({ status: "failed" }) }))).toEqual(["failed", "Failed"]);
    expect(statusOf(ctx, actor("g", "c2", { status: "idle" }))).toEqual(["running", "Running"]);
    expect(statusOf(ctx, actor("g", "c1", { status: "asking" }))).toEqual(["asking", "Waiting for you"]);
    expect(statusOf(ctx, actor("g", "c1", { status: "error" }))).toEqual(["error", "Error"]);
    expect(statusOf(ctx, actor("g", "c1", { status: "running" }))).toEqual(["running", "Running"]);
    expect(statusOf(ctx, actor("g", "c1", { status: undefined, running: true }))).toEqual(["running", "Running"]);
    expect(statusOf(ctx, actor("g", "c1", { status: "background" }))).toEqual(["background", "Background"]);
    expect(statusOf(ctx, actor("g", "c1", { status: "closed" }))).toEqual(["closed", "Closed"]);
    expect(statusOf(ctx, actor("g", "c1"))).toEqual(["idle", "Idle"]);
  });
  it("keeps the same status and group while context is building", () => {
    const ctx = ctxOf({ gatherers: [g] }, { seenAt: { "g\u0000c1": 100 } });
    for (const a of [
      actor("g", "c1"),
      actor("g", "c1", { status: "running" }),
      actor("g", "c1", { status: "background" }),
      actor("g", "c1", { status: "asking" }),
      actor("g", "c1", { status: "error" }),
      actor("g", "c1", { last: 300 }),
      actor("g", "c1", { status: "closed" }),
      actor("g", "c1", { session: sessionOf({ status: "starting" }) }),
    ]) {
      const building = { ...a, building: true };
      expect(statusOf(ctx, building)).toEqual(statusOf(ctx, a));
      expect(groupOf(ctx, g, building)).toBe(groupOf(ctx, g, a));
    }
  });
  it("is finished when it did something since the reader last looked", () => {
    const a = actor("g", "c1", { last: 300, status: "closed" });
    expect(statusOf(ctxOf({ gatherers: [g] }, { seenAt: { "g\u0000c1": 200 } }), a)).toEqual(["finished", "Finished"]);
    expect(statusOf(ctxOf({ gatherers: [gatherer("g", [a])] }), a)).toEqual(["closed", "Closed"]);
  });
  it("is finished only for a turn the reader opened: never for one answering another agent", () => {
    const ctx = ctxOf({ gatherers: [g] }, { seenAt: { "g\u0000c1": 200 } });
    const crew = actor("g", "c1", { last: 300, user_turn_last: 150, role: "coordinator" }); // the reader's answer
    expect(statusOf(ctx, crew)).toEqual(["idle", "Idle"]); // seen at 200; an actor's message answered at 300 since
    expect(statusOf(ctx, { ...crew, user_turn_last: 300 })).toEqual(["finished", "Finished"]); // the reader asked it
    expect(statusOf(ctx, actor("g", "c1", { last: 300 }))).toEqual(["finished", "Finished"]); // an agent layer of
    // before 10.11, which does not say it: by its `last`
  });
  it("never says a subagent the reader did not message is finished: its replies are its starter's (step 26)", () => {
    const ctx = ctxOf({ gatherers: [g] }, { seenAt: { "g\u0000c1": 200 } });
    const sub = actor("g", "c1", {
      last: 300,
      user_turn_last: null,
      status: "closed",
      started_by: "p",
      subagent: true,
    });
    expect(statusOf(ctx, sub)).toEqual(["closed", "Closed"]);
    expect(statusOf(ctx, { ...sub, status: "idle" })).toEqual(["idle", "Idle"]); // kept open (`stay`), its turn over
    expect(statusOf(ctx, { ...sub, touched: true })).toEqual(["closed", "Closed"]); // renamed, saved: still none
    expect(statusOf(ctx, { ...sub, touched: true, user_turn_last: 300 })).toEqual(["finished", "Finished"]); // the
    // reader messaged it
    expect(statusOf(ctx, { ...sub, subagent: undefined, user_turn_last: 300 })).toEqual(["finished", "Finished"]); // an
    // actor an agent started for the reader (a coordinator agent's), which the reader asked
  });
  it("puts a closed agent saved in Saved, by its channel or the one it was started as", () => {
    const a = actor("g", "c1", { status: "closed", session: sessionOf({ started_as: "old" }) });
    const ctx = ctxOf({ gatherers: [gatherer("g", [a])], saved: { g: { old: "2026-01-01" } } });
    expect(savedAs(ctx, "g", a)).toBe("old");
    expect(groupOf(ctx, ctx.home.gatherers[0], a)).toBe("Saved");
    expect(groupOf(ctx, ctx.home.gatherers[0], { ...a, status: "idle" })).toBe("Idle"); // open: by its status
    expect(groupOf(ctx, ctx.home.gatherers[0], { ...a, status: "error" })).toBe("Error");
  });
  it("closes a session the page runs, discards one that never started, and does neither in a snapshot", () => {
    const ctx = ctxOf({ gatherers: [g] });
    expect(closeHow(ctx, actor("g", "c", { session: sessionOf({ pid: 4 }) }))).toBe("close");
    expect(closeHow(ctx, actor("g", "c", { session: sessionOf({ status: "failed" }) }))).toBe("discard");
    expect(discardable(ctx, actor("g", "c", { session: sessionOf({ status: "failed" }), events: 3 }))).toBe(false);
    expect(closeHow(ctx, actor("g", "c"))).toBe(null);
    expect(
      closeHow(ctxOf({ gatherers: [g] }, { snapshot: true }), actor("g", "c", { session: sessionOf({ pid: 4 }) })),
    ).toBe(null);
  });
  it("marks an app with a notification the reader has not seen", () => {
    const ctx = ctxOf(
      {
        gatherers: [
          gatherer("g", [], { apps: { i1: appNoticesOf({ last: 50, notices: [noticeOf({ title: "a" })] }) } }),
        ],
      },
      { seenAt: { "g\u0000app:i1": 40 } },
    );
    expect(appStatusOf(ctx, "g", "i1")).toEqual(["notified", "Notification"]);
    expect(appStatusOf({ ...ctx, seenAt: { "g\u0000app:i1": 50 } }, "g", "i1")).toBe(null);
  });
});

describe("a message from another agent", () => {
  it("is read as who it is from and its words, in a line", () => {
    const env = envelope(
      'Message from actor 1a2b3c4d-0000, "Fix it" (answer it with: lighthouse actors send 1a2b3c4d-0000 "..."):\n\nhi',
    );
    expect(env).toEqual({ from: "actor", id: "1a2b3c4d-0000", name: "Fix it", text: "hi" });
    expect(crewLine(env!)).toBe("From Fix it: hi");
    const crew = envelope('Message from the coordinator agent over "g/Figures":\n\ngo');
    expect(crewLine(crew!)).toBe("From the Figures coordinator: go");
    const news = envelope(
      "Update (you asked with `lighthouse actors when`, watch 3): actor 1a2b3c4d-0000 is done: its turn is over.",
    );
    expect(crewLine(news!)).toBe("Agent 1a2b3c4d is done: its turn is over");
    expect(askedOf("just words")).toBe("just words");
    expect(askedOf("")).toBe(null);
  });

  it("(step 30) says who a message is from as the record says it: another agent's, a coordinator agent's, a watch's", () => {
    const words = 'Message from actor 1a2b3c4d-0000, "Old name":\n\nhi';
    expect(askedOf(words, { from: "actor", id: "1a2b3c4d-0000", name: "Fix it", text: "hi" })).toBe("From Fix it: hi");
    expect(askedOf("go", { from: "coordinator", id: null, name: null, over: "g/Figures", text: "go" })).toBe(
      "From the Figures coordinator: go",
    );
    expect(askedOf("x", { from: "update", id: "1a2b3c4d-0000", name: null, how: "its turn is over", watch: 3 })).toBe(
      "Agent 1a2b3c4d is done: its turn is over",
    );
    // the user's own, or an app's: as its words say
    expect(askedOf("just words", null)).toBe("just words");
    expect(askedOf("Executor: Finished", { from: "app", id: "executor", text: "x" })).toBe("Executor: Finished");
    expect(askedOf(words, null)).toBe("From Old name: hi"); // (none recorded, one from before: its envelope)
  });
});

describe("folders", () => {
  const a1 = actor("g", "a1", { created: 1 }),
    a2 = actor("g", "a2", { created: 2 }),
    a3 = actor("g", "a3", { status: "closed", last: 10 }),
    a4 = actor("g", "a4", { status: "closed", last: 20 }),
    h1 = actor("h", "h1", { created: 3 });
  const g = gatherer("g", [a1, a2, a3, a4]),
    h = gatherer("h", [h1]);
  const folders = [
    { id: 1, parent: null, name: "Top" },
    { id: 2, parent: 1, name: "Inner" },
    { id: 3, parent: 9, name: "Orphan" }, // its parent gone: at the top
    { id: 4, parent: null, name: "Away", hidden: "hidden" },
  ];
  const ctx = ctxOf({ gatherers: [g, h], tree: { folders, filed: { a1: 2, a3: 1, h1: 1, gone: 5 } } });
  it("files each agent in one folder, or at the list's top, whatever its group", () => {
    expect(folderOf(ctx, a1)).toBe(2);
    expect(folderOf(ctx, a2)).toBe(null);
    expect(folderOf(ctx, h1)).toBe(1);
    expect(kidFolders(ctx, null).map((f) => f.id)).toEqual([4, 3, 1]); // by name
    expect(within(ctx, 2, 1)).toBe(true);
    expect(within(ctx, 1, 2)).toBe(false);
    expect(folderPath(ctx, 2)).toBe("Top / Inner");
  });
  it("hides a folder marked so, and what is in it", () => {
    expect([hiddenAt(ctx, 4), hiddenAt(ctx, 1), hiddenAt(ctx, null)]).toEqual([true, false, false]);
    expect(hiddenFolders(ctx).map((f) => f.name)).toEqual(["Away"]);
  });
  it("counts what a folder holds, its folders' too, of every group", () => {
    expect(folderTally(ctx, 1)).toMatchObject({ open: 2, closed: 1, idle: 2, saved: 0 });
  });
  it("counts a folder's agents in every state the top bar counts, the coordinator agents over it and its folders too (one at rest not)", () => {
    const over = (ch: string, at: string, status: string) => actor("g", ch, { role: "coordinator", over: at, status });
    const crewed = gatherer("g", [
      a1,
      over("k1", "folder:1", "running"),
      over("k2", "folder:2", "asking"),
      over("k3", "folder:3", "running"), // over another folder
      actor("g", "k4", { role: "coordinator", status: "running" }), // over the group, filed at the top
    ]);
    const c = ctxOf({ ...ctx.home, gatherers: [crewed] });
    expect(folderTally(c, 1)).toMatchObject({ open: 3, running: 1, asking: 1, idle: 1 });
    expect(folderTally(c, 2)).toMatchObject({ open: 2, running: 0, asking: 1, idle: 1 });
    const busy = gatherer("g", [
      actor("g", "b1", { status: "background" }),
      actor("g", "b2", { status: "closed", last: 300 }), // done since the reader looked: finished
      a1,
    ]);
    const seen = ctxOf(
      { gatherers: [busy], tree: { folders, filed: { b1: 1, b2: 2, a1: 2 } } },
      { seenAt: { "g\u0000b2": 200 } },
    );
    expect(folderTally(seen, 1)).toMatchObject({ open: 3, background: 1, finished: 1, idle: 1, running: 0 });
    const resting = gatherer("g", [a1, over("k1", "folder:1", "idle")]);
    expect(folderTally(ctxOf({ ...ctx.home, gatherers: [resting] }), 1)).toMatchObject({ open: 1, idle: 1 });
  });
  it("counts an idle lead in the confirmation for closing the folder it coordinates", () => {
    const lead = actor("g", "lead", { role: "coordinator", lead: true, over: "folder:2" });
    const parent = actor("g", "parent", { role: "coordinator", over: "folder:1", status: "running" });
    const sub = actor("g", "sub", { status: "closed" });
    const c = ctxOf({
      ...ctx.home,
      gatherers: [gatherer("g", [lead, parent, sub])],
      tree: { folders, filed: { lead: 1, sub: 2 } },
      saved: { g: { sub: "2026-01-01" } },
    });
    expect(closeWhat(c, 2)).toEqual({ open: 1, busy: 0, marks: 1 });
    expect(closeSays(closeWhat(c, 2))).toBe("closes 1 agent and removes 1 bookmark");
    expect(closeWhat(c, 1)).toEqual({ open: 2, busy: 1, marks: 1 });
  });
  it("lists a box's open agents -- a coordinator agent over a group first -- newest first, then its saved and closed ones latest first", () => {
    const top = boxGroups(ctx, null);
    expect(top.map(([name, list]) => [name, list.map((x) => x.a.channel)])).toEqual([
      ["Open", ["a2"]],
      ["Closed", ["a4"]],
    ]);
    const kept = ctxOf({ ...ctx.home, saved: { g: { a4: "x" } } });
    expect(boxGroups(kept, null).map(([name]) => name)).toEqual(["Open", "Saved"]);
    const crewed = ctxOf({
      gatherers: [
        gatherer("g", [actor("g", "n", { created: 9 }), actor("g", "k", { role: "coordinator", created: 1 })]),
      ],
    });
    expect(boxGroups(crewed, null)[0][1].map((x) => x.a.channel)).toEqual(["k", "n"]);
  });
  it("shows a closed folder in its parent's closed line until something in it is used again", () => {
    const shut = [{ id: 1, parent: null, name: "Done", closed: "1970-01-01T00:16:40Z" }]; // at 1000
    const b1 = actor("g", "b1", { status: "closed", last: 900 });
    const c = ctxOf({ gatherers: [gatherer("g", [b1])], tree: { folders: shut, filed: { b1: 1 } } });
    expect(shownClosed(c, shut[0])).toBe(true);
    expect(closedSays(c, null, 0)).toBe("1 closed");
    expect(boxGroups(c, null).map(([name]) => name)).toEqual(["Closed"]); // its line, for the folder alone
    const used = { ...b1, status: "idle", last: 1100 };
    expect(shownClosed(ctxOf({ ...c.home, gatherers: [gatherer("g", [used])] }), shut[0])).toBe(false);
    const empty = ctxOf({ gatherers: [gatherer("g", [])], tree: { folders: shut, filed: {} } });
    expect(closedSays(empty, null, 0)).toBe("1 closed folder");
  });
});

describe("tasks", () => {
  const lead = actor("g", "l", { status: "asking", last: 5 }),
    other = actor("g", "o", { status: "running", last: 9 }),
    shut = actor("g", "s", { status: "closed", last: 99 });
  const g = gatherer("g", [lead, other, shut]);
  const tasks = {
    tasks: [
      { id: 7, name: null },
      { id: 8, name: "Named" },
    ],
    tasked: { l: 7, o: 7, s: 7, "app:i1": 7, "app:i2": 8 },
  };
  const ctx = ctxOf({ gatherers: [g], tasks }, { apps: { g: [app("g", "i1"), app("g", "i2", { title: "Shop" })] } });
  it("leads by the agent most pressing, the latest first among equals; closed ones never lead", () => {
    expect(taskOf(ctx, other)).toBe(7);
    expect(taskActors(ctx, g, 7).map((a) => a.channel)).toEqual(["l", "o"]);
    expect(taskLead(ctx, g, 7)?.channel).toBe("l");
    expect(taskStatus(ctx, g, 7)).toEqual(["asking", "Waiting for you"]);
    expect(taskItems(ctx, g, 7)).toEqual(["l", "o", "s", "app:i1"]);
    expect(taskWhat(ctx, g, 7)).toBe("3 agents, 1 app");
  });
  it("names a task by the reader's name, its lead's, else its first app's", () => {
    expect(taskName(ctx, g, { id: 8, name: "Named" })).toBe("Named");
    expect(taskName(ctx, g, { id: 8, name: null })).toBe("Notepad · Shop");
    expect(taskName(ctx, g, { id: 7, name: null })).toBe("No message yet");
  });
  it("says a notification of its apps over its lead's state, unless that is more pressing", () => {
    const told = ctxOf(
      {
        gatherers: [
          gatherer("g", [actor("g", "x", { status: "running" })], { apps: { i1: appNoticesOf({ last: 50 }) } }),
        ],
        tasks: { tasks: [{ id: 1, name: null }], tasked: { x: 1, "app:i1": 1 } },
      },
      { apps: { g: [app("g", "i1")] } },
    );
    expect(taskStatus(told, told.home.gatherers[0], 1)).toEqual(["notified", "Notification"]);
  });
  it("drags a task whole, and keeps an item as the server knows it", () => {
    expect(withTasks(ctx, g, ["o"])).toEqual(["l", "o", "s", "app:i1"]);
    // every app window in it, one with no panel (an agent's own executor) or not read yet too
    const more = ctxOf({ gatherers: [g], tasks: { ...tasks, tasked: { ...tasks.tasked, "app:x9": 7 } } });
    expect(withTasks(more, g, ["l"])).toEqual(["l", "o", "s", "app:i1", "app:x9"]);
    expect(itemFolder(ctx, g, "app:i1")).toBe(null);
    expect(keptAs(ctx, g, "o")).toBe("o");
  });
});

describe("gatherers", () => {
  it("are named by the reader's title, an agent on its own so", () => {
    expect(titleOf(gatherer("kept", [], { title: "Kept one" }))).toBe("Kept one");
    expect(titleOf(gatherer("plain", []))).toBe("plain");
    expect(titleOf(gatherer("self:z", [], { alone: true }))).toBe("On its own");
  });
  it("finds the coordinator agent over a node, and names the node", () => {
    const crew = actor("g", "k", { role: "coordinator", over: "folder:3" });
    const own = actor("g", "o", { role: "coordinator" });
    const g = gatherer("g", [crew, own], { title: "Lab" });
    const c = ctxOf({ gatherers: [g], tree: { folders: [{ id: 3, parent: null, name: "Figs" }], filed: {} } });
    expect(crewAt(c, "folder:3")[1]).toBe(crew);
    expect(crewAt(c, "group:g")[1]).toBe(own);
    expect(groupCrew(g)).toBe(own);
    expect(crewAt(c, "all")).toEqual([null, null]);
    expect(crewPlace(c, "folder:3")).toBe("Figs");
    expect(crewPlace(c, "group:g")).toBe("Lab");
    expect(crewPlace(c, "all")).toBe("the list root");
    expect(crewPlace(c, "folder:9")).toBe("a folder");
  });
  it("counts what each group's agents do, and every agent not in a hidden folder in the top bar (a coordinator at rest not)", () => {
    const g = gatherer("g", [
      actor("g", "1", { status: "asking" }),
      actor("g", "2", { status: "running" }),
      actor("g", "3", { status: "idle", role: "coordinator" }),
      actor("g", "4", { status: "idle" }),
      actor("g", "5", { status: "running" }),
    ]);
    const c = ctxOf({
      gatherers: [g],
      tree: { folders: [{ id: 1, parent: null, name: "Away", hidden: "hidden" }], filed: { "5": 1 } },
    });
    const said = { asking: 1, error: 0, notified: 0, running: 1, background: 0, finished: 0, idle: 1 };
    expect(gathererCounts(c, g)).toEqual({ of: 5, ...said, running: 2 }); // as the top bar counts them
    expect(totals(c)).toEqual(said); // (5, in a hidden folder: not)
  });
  it("counts a group's apps notified from its home, its apps read or not (the page reads only its tasks' shown)", () => {
    const g = gatherer("g", [], {
      apps: {
        i1: appNoticesOf({ last: 50, notices: [noticeOf({ title: "a" })] }),
        i2: appNoticesOf({ last: 30, notices: [noticeOf({ title: "b" })] }),
      },
    });
    const c = ctxOf({ gatherers: [g] }, { seenAt: { "g\u0000app:i2": 40 } }); // none of its apps read; i2 seen since
    expect(totals(c)).toMatchObject({ notified: 1 });
    expect(gathererCounts(c, g)).toMatchObject({ notified: 1 });
  });
});
