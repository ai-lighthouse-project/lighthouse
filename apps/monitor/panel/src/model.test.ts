// The Monitor's view-model and the list's rules it reads: a column for each group of the list with actors, in the
// Monitor's order, Saved's cards under their folders, the actor shown and those open marked, a card's signature.
import { listFrom } from "@lighthouse/ui/home/list";
import { describe, expect, it } from "vitest";
import { buildMonitor } from "./model";
import { seenOf, statusOf } from "./rules";
import { sessionOf } from "@lighthouse/ui/home/testing";
import { actor, ctxOf, gatherer, homeOf } from "./testing";

const mv = { folded: new Set<string>(), got: new Map(), avatarMode: "acting" };
const none = { focused: null, open: [] };

describe("the rules", () => {
  it("say an agent's status as the list does: what its session says first, finished till seen", () => {
    const a = actor("g", "a", { last: 300 });
    const home = homeOf([gatherer("g", [a])]);
    expect(statusOf(ctxOf(home), a)).toEqual(["idle", "Idle"]);
    expect(statusOf(ctxOf(home, { [a.key!]: 200 }), a)).toEqual(["finished", "Finished"]);
    expect(statusOf(ctxOf(home), { ...a, status: "closed", session: sessionOf({ status: "starting" }) })).toEqual([
      "building",
      "Starting",
    ]);
    expect(statusOf(ctxOf(home), { ...a, status: "asking" })).toEqual(["asking", "Waiting for you"]);
    const sub = { ...a, subagent: true, user_turn_last: null }; // (step 26) a subagent the reader never messaged
    expect(statusOf(ctxOf(home, { [a.key!]: 200 }), sub)).toEqual(["idle", "Idle"]);
    expect(statusOf(ctxOf(home, { [a.key!]: 200 }), { ...sub, user_turn_last: 300 })).toEqual(["finished", "Finished"]);
    const crew = { ...a, role: "coordinator", user_turn_last: 150 }; // answered another agent since the reader looked
    expect(statusOf(ctxOf(home, { [a.key!]: 200 }), crew)).toEqual(["idle", "Idle"]);
  });

  it("take what the reader saw from the home's `seen`; every agent seen, before any platform kept a look", () => {
    const a = actor("g", "a", { last: 300 });
    expect(seenOf(homeOf([gatherer("g", [a])], { seen: { g: { a: 250 } } }))).toEqual({ "g\u0000a": 250 });
    expect(seenOf(homeOf([gatherer("g", [a])], { seen: null }))).toEqual({ "g\u0000a": 300 });
  });
});

describe("the view-model", () => {
  it("has a column for each group of the list with agents, in the Monitor's order, its head counting the agents", () => {
    const home = homeOf([
      gatherer("g", [
        actor("g", "run", { status: "running" }),
        actor("g", "ask", { status: "asking" }),
        actor("g", "shut", { status: "closed" }),
      ]),
    ]);
    const m = buildMonitor(ctxOf(home), none, { ...mv, folded: new Set(["Closed"]) });
    expect(m.head).toBe("3 agents");
    expect(m.columns.map((c) => [c.name, c.open, c.count])).toEqual([
      ["Waiting for you", true, "1"],
      ["Running", true, "1"],
      ["Closed", false, "1"],
    ]);
    expect(m.columns[2].rows).toEqual([]); // (folded: none drawn)
  });

  it("leaves the agents in a hidden folder out (step 35), names each card's group where there are several", () => {
    const home = homeOf(
      [
        gatherer("g", [actor("g", "a")]),
        gatherer("h", [actor("h", "b")], { title: "Home" }),
        gatherer("x", [actor("x", "c")]),
      ],
      listFrom({ tree: { folders: [{ id: 1, parent: null, name: "Old", hidden: "hidden" }], filed: { c: 1 } } }),
    );
    const m = buildMonitor(ctxOf(home), none, mv);
    expect(m.head).toBe("2 agents in 2 groups");
    const cards = m.columns[0].rows.filter((r) => r.kind === "card");
    expect(cards.map((r) => [r.key, r.many])).toEqual([
      ["g\u0000a", true],
      ["h\u0000b", true],
    ]);
  });

  it("puts Saved's cards under a heading for each folder, those in none last", () => {
    const a = actor("g", "a", { status: "closed" }),
      b = actor("g", "b", { status: "closed" });
    const home = homeOf([gatherer("g", [a, b])], {
      saved: { g: { a: "t", b: "t" } },
      ...listFrom({ tree: { folders: [{ id: 1, name: "Parser", parent: null }], filed: { a: 1 } } }),
    });
    const col = buildMonitor(ctxOf(home), none, mv).columns.find((c) => c.name === "Saved")!;
    expect(col.count).toBe("2 of 2");
    expect(col.rows.map((r) => (r.kind === "folder" ? `[${r.text}]` : r.a.channel))).toEqual([
      "[Parser]",
      "a",
      "[In no folder]",
      "b",
    ]);
  });

  it("puts every group's saved agents filed in a folder under that folder's heading, by its path (step 35)", () => {
    const a = actor("g", "a", { status: "closed" }),
      b = actor("h", "b", { status: "closed" });
    const home = homeOf([gatherer("h", [b]), gatherer("g", [a])], {
      saved: { g: { a: "t" }, h: { b: "t" } },
      ...listFrom({
        tree: {
          folders: [
            { id: 1, parent: null, name: "Work" },
            { id: 2, parent: 1, name: "Drafts", group: "g" },
          ],
          filed: { a: 2, b: 2 },
        },
      }),
    });
    const col = buildMonitor(ctxOf(home), none, mv).columns.find((c) => c.name === "Saved")!;
    expect(col.rows.map((r) => (r.kind === "folder" ? `[${r.text}]` : `${r.g.name}/${r.a.channel}`))).toEqual([
      "[Work / Drafts]",
      "h/b", // each card its own group's
      "g/a",
    ]);
  });

  it("marks the agent shown and those open in a pane, and signs each card with all it shows", () => {
    const home = homeOf([gatherer("g", [actor("g", "a"), actor("g", "b"), actor("g", "c")])]);
    const rows = buildMonitor(
      ctxOf(home),
      {
        focused: ["g", "a"],
        open: [
          ["g", "a"],
          ["g", "b"],
        ],
      },
      mv,
    ).columns[0].rows.filter((r) => r.kind === "card");
    expect(rows.map((r) => [r.a.channel, r.current, r.open])).toEqual([
      ["a", true, false],
      ["b", false, true],
      ["c", false, false],
    ]);
    const again = buildMonitor(ctxOf(home), { focused: ["g", "a"], open: [] }, mv).columns[0].rows;
    expect(again[1].kind === "card" && again[1].sig).not.toBe(rows[1].sig);
    expect(again[0].kind === "card" && again[0].sig).toBe(rows[0].sig);
  });
});
