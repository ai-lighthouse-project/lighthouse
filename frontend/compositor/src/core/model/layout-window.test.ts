import { describe, expect, it } from "vitest";
import { load } from "./layout";
import type { Layout } from "./layout";
import {
  handOf,
  handSaid,
  isAppItem,
  keptLayout,
  MAX_LAYOUT,
  openedOnStands,
  queryOf,
  specIn,
  specOf,
  tabSpec,
  tabTaken,
  windowLayout,
  type WindowSpec,
} from "./layout-window";

const actor: WindowSpec = {
  kind: "item",
  group: "demo",
  item: "ch1",
  task: "demo\u0000ch1",
  view: "terminal",
  name: "Fixes",
};
const app: WindowSpec = {
  kind: "item",
  group: "demo",
  item: "app:i7",
  task: "demo\u0000t3",
  app: "notepad",
  shut: "ch1",
};

describe("a window's spec", () => {
  it("goes over its address and back whole", () => {
    expect(specIn(`?${queryOf(actor)}`)).toEqual(actor);
    expect(specIn(`?${queryOf(app)}`)).toEqual(app);
    expect(specIn("")).toBeNull();
    expect(specIn("?window=not-json")).toBeNull();
  });

  it("is checked field by field: a kind, a group, an item and its task; an app's item names its app", () => {
    expect(specOf(null)).toBeNull();
    expect(specOf({ ...actor, kind: "tab" })).toBeNull();
    expect(specOf({ ...actor, group: "" })).toBeNull();
    expect(specOf({ ...actor, task: 3 })).toBeNull();
    expect(specOf({ ...app, app: undefined })).toBeNull();
    expect(specOf({ ...app, item: "app:" })).toBeNull();
    expect(specOf({ ...actor, item: "x".repeat(3000) })).toBeNull();
  });

  it("keeps only what its kind of item has: an agent's view, an app's app and the agent it keeps out of sight", () => {
    expect(specOf({ ...actor, app: "notepad", shut: "ch2" })).toEqual(actor);
    expect(specOf({ ...app, view: "files" })).toEqual(app);
    const unshut: WindowSpec = { ...app };
    delete unshut.shut;
    expect(specOf({ ...app, shut: "app:i8" })).toEqual(unshut); // (an actor, never an app's item)
    expect(isAppItem(app)).toBe(true);
    expect(isAppItem(actor)).toBe(false);
  });

  it("(29.4) an app's carries what its panel is handed: an intent and its data, read whole; none for an agent", () => {
    const hand = handSaid({ intent: "link", data: { href: "ag://notepad/note/3", path: "note/3" } })!;
    const handing: WindowSpec = { ...app, hand };
    expect(specIn(`?${queryOf(handing)}`)).toEqual(handing);
    expect(handOf(hand)).toEqual({ intent: "link", data: { href: "ag://notepad/note/3", path: "note/3" } });
    expect(specOf({ ...actor, hand })).toEqual(actor); // (an actor's pane: nothing to hand)
    expect(specOf({ ...app, hand: '{"intent":"link"}' })).toEqual(app); // (no data)
    expect(specOf({ ...app, hand: "not json" })).toEqual(app);
    expect(handSaid({ intent: "link", data: { href: "x".repeat(3000) } })).toBeNull(); // (more than a field holds)
    expect(windowLayout(handing, 5)).toEqual(windowLayout(app, 5)); // (the layout the same)
  });

  it("(29.4) what the page opens on by itself stands for its tab in the main window and an agent's, never an app's", () => {
    expect(openedOnStands(null)).toBe(true); // (the app's main window)
    expect(openedOnStands(actor)).toBe(true); // (it opens on that actor)
    expect(openedOnStands(app)).toBe(false); // (its task entered as kept: its actor out of sight)
    const l = windowLayout(actor, 5);
    expect(openedOnStands(tabSpec(l, l.tabs[0]))).toBe(false); // (a tab's window: its tasks as they were left)
  });
});

describe("a window's layout", () => {
  it("is one tab showing the agent's task, its pane alone, in the view it showed", () => {
    const l = windowLayout(actor, 5);
    expect(l.tabs).toEqual([{ id: "w", name: "", tasks: [actor.task], screen: null, focus: actor.task }]);
    expect(l.current).toBe("w");
    expect(l.tasks[actor.task].left).toMatchObject({
      actors: ["ch1"],
      apps: [],
      focus: "ch1",
      views: { ch1: "terminal" },
    });
    expect(l.panes).toEqual({ here: ["demo", "ch1"], others: [] });
    expect(l.apps).toEqual([]);
  });

  it("is one tab showing the app's task, its panel alone: its task's agent out of sight", () => {
    const l = windowLayout(app, 5);
    expect(l.tasks[app.task].left).toMatchObject({
      actors: [],
      apps: [{ app: "notepad", id: "i7" }],
      focusApp: "i7",
      shut: "ch1",
    });
    expect(l.panes).toEqual({ here: null, others: [] });
    expect(l.apps).toEqual([{ app: "notepad", instance: "i7", g: "demo" }]);
  });

  it("reads as a layout kept: what the page starts from", () => {
    const l = windowLayout(actor, 5);
    const read = load((k) => (k === "ag-platform-layout" ? JSON.stringify(l) : null));
    expect(read.tabs).toEqual(l.tabs);
    expect(read.tasks).toEqual(l.tasks);
    expect(read.panes).toEqual(l.panes);
  });
});

describe("a screen tab's window (29.2)", () => {
  const screen = { kind: "split", dir: "row", kids: [] } as unknown as Layout["tabs"][number]["screen"];
  const l: Layout = {
    tabs: [
      {
        id: "t1",
        name: "",
        tasks: ["demo\u0000t3", "demo\u0000ch2"],
        screen,
        focus: "demo\u0000t3",
        draft: "half typed",
      },
      { id: "t2", name: "", tasks: ["demo\u0000ch9"], screen: null, focus: null },
    ],
    current: "t1",
    tasks: {
      "demo\u0000t3": {
        left: { actors: ["ch1"], apps: [], focus: "ch1", focusApp: null, views: {}, shut: null },
        at: 5,
      },
      "demo\u0000ch9": { at: 6 },
    },
  };

  it("carries the tab and its own tasks' records, nothing else of the layout's nor what was typed on its page", () => {
    const spec = tabSpec(l, l.tabs[0], "Fixes");
    expect(spec).toMatchObject({ kind: "tab", tab: "t1", name: "Fixes" });
    const taken = tabTaken(spec.layout)!;
    expect(taken.tab).toEqual({ id: "t1", name: "", tasks: l.tabs[0].tasks, screen, focus: "demo\u0000t3" });
    expect(Object.keys(taken.tasks)).toEqual(["demo\u0000t3"]); // (ch2 had none; ch9 is another tab's)
    expect(specIn(`?${queryOf(spec)}`)).toEqual(spec);
  });

  it("is that tab alone, shown, its tasks as they were left: the page shows them as a tab shown again", () => {
    const got = windowLayout(tabSpec(l, l.tabs[0]), 9);
    expect(got.tabs.map((t) => t.id)).toEqual(["t1"]);
    expect(got.current).toBe("t1");
    expect(got.tasks).toEqual({ "demo\u0000t3": l.tasks["demo\u0000t3"] });
    expect(isAppItem(tabSpec(l, l.tabs[0]))).toBe(false);
  });

  it("is checked: a tab's id and a layout holding a tab with an id and its tasks' keys, not too long", () => {
    const ok = tabSpec(l, l.tabs[1]);
    expect(specOf(ok)).toEqual(ok);
    expect(specOf({ ...ok, tab: "" })).toBeNull();
    expect(specOf({ ...ok, layout: "not json" })).toBeNull();
    expect(specOf({ ...ok, layout: JSON.stringify({ tab: { id: "t2", tasks: [3] }, tasks: {} }) })).toBeNull();
    expect(specOf({ ...ok, layout: JSON.stringify({ tab: { tasks: [] }, tasks: {} }) })).toBeNull();
    expect(tabTaken("x".repeat(MAX_LAYOUT + 1))).toBeNull();
  });
});

describe("a window's layout kept (29.3: the app relaunched opens its windows again so)", () => {
  const l = {
    tabs: [
      { id: "t1", name: "Fixes", tasks: ["demo\u0000t3"], screen: null, focus: "demo\u0000t3" },
      { id: "t2", name: "", tasks: ["demo\u0000ch9"], screen: null, focus: null },
    ],
    current: "t2",
    tasks: { "demo\u0000t3": { at: 5 } },
  };
  const spec: WindowSpec = { kind: "kept", layout: JSON.stringify(l), name: "Fixes" };

  it("is its tabs, the one shown and its tasks' records, as the layout's store reads them", () => {
    const got = windowLayout(spec, 9);
    expect(got.tabs.map((t) => t.id)).toEqual(["t1", "t2"]);
    expect(got.current).toBe("t2");
    expect(got.tasks).toEqual(l.tasks);
    expect(got).toEqual(load((k) => (k === "ag-platform-layout" ? spec.layout : null)));
    expect(specIn(`?${queryOf(spec)}`)).toEqual(spec);
  });

  it("is checked: a layout holding tabs, not too long; none else, and a layout with none read as one new tab", () => {
    for (const bad of [
      { kind: "kept" },
      { kind: "kept", layout: "nonsense" },
      { kind: "kept", layout: JSON.stringify({ tabs: [] }) },
      { kind: "kept", layout: JSON.stringify({ ...l, filler: "x".repeat(MAX_LAYOUT) }) },
    ])
      expect(specOf(bad)).toBeNull();
    expect(keptLayout(JSON.stringify({ tabs: "no" }))).toBeNull();
    const none = windowLayout({ kind: "kept", layout: "{}" }, 9);
    expect(none.tabs).toHaveLength(1);
    expect(none.tabs[0].tasks).toEqual([]);
  });
});
