import { describe, expect, it } from "vitest";
import {
  close,
  closeShown,
  empty,
  forgetActor,
  fresh,
  open,
  remember,
  type Cell,
  type Layout,
  type Tab,
} from "./layout";
import { keepActor, putBack } from "./layout-back";
import type { Node } from "./tree";

const tab = (l: Layout, id: string): Tab => l.tabs.find((t) => t.id === id)!;
const left = { actors: ["a", "b"], apps: [], focus: "a", focusApp: null, views: {}, shut: null };
const B = "g\u0000b",
  C = "g\u0000c";
const screen: Node = {
  key: "s",
  dir: "row",
  kids: [{ id: B }, { id: C }],
  sizes: [{ share: 2 }, { share: 1 }],
  bar: 6,
};
const map: Cell[] = [
  { item: "b", key: B, x: 0, y: 0, w: 0.66, h: 1 },
  { item: "c", key: C, x: 0.66, y: 0, w: 0.34, h: 1 },
];

// tab one: a; tab two, shown: b and c side by side, arranged and mapped
function twoTabs(): Layout {
  let l = open(empty("one"), "g\u0000a");
  l = open(open(fresh(l, "two"), B, false), C, true);
  return { ...l, tabs: l.tabs.map((t) => (t.id === "two" ? { ...t, screen, map, focus: C } : t)) };
}

describe("putBack", () => {
  it("puts a closed tab back whole at its place, not shown: its arrangement and map as they were", () => {
    const l = twoTabs(),
      was = tab(l, "two"),
      closed = close(l, "two");
    expect(closed.current).toBe("one");
    const back = putBack(closed, was, [B, C], 1);
    expect(back.tabs.map((t) => t.id)).toEqual(["one", "two"]);
    expect(back.current).toBe("one");
    expect(tab(back, "two")).toEqual(was);
  });

  it("arranges a tab put back in part as its tasks come, its map drawn again", () => {
    const l = twoTabs(),
      was = tab(l, "two"),
      back = putBack(close(l, "two"), was, [B], 1);
    expect(tab(back, "two")).toMatchObject({ tasks: [B], screen: null, focus: B });
    expect(tab(back, "two")).not.toHaveProperty("map");
  });

  it("keeps no arrangement where every task is back but a panel of it closed, or a task is back by another key", () => {
    const l = twoTabs(),
      was = tab(l, "two"),
      closed = close(l, "two");
    const lost = tab(putBack(closed, was, [B, C], 1, ["x"]), "two"); // (an app of b's task closed)
    expect(lost).toMatchObject({ tasks: [B, C], screen: null });
    expect(lost).not.toHaveProperty("map");
    const rekeyed = tab(putBack(closed, was, [B, "g\u0000c2"], 1), "two"); // (c's task gone with its app: c on its own)
    expect(rekeyed).toMatchObject({ tasks: [B, "g\u0000c2"], screen: null, focus: B });
  });

  it("puts back only the tasks open nowhere since; all open again, nothing", () => {
    const l = twoTabs(),
      was = tab(l, "two"),
      reopened = open(close(l, "two"), C, true);
    expect(tab(putBack(reopened, was, [B, C], 1), "two")).toMatchObject({ tasks: [B], screen: null });
    expect(putBack(open(reopened, B, true), was, [B, C], 1).tabs).toHaveLength(1);
  });

  it("refills the only tab its close emptied, as it was", () => {
    const l0 = open(empty("one"), "g\u0000a"),
      l = { ...l0, tabs: [{ ...tab(l0, "one"), name: "Mine", screen: { id: "g\u0000a" } }] };
    const was = tab(l, "one"),
      emptied = closeShown(l);
    expect(tab(emptied, "one").tasks).toEqual([]);
    const back = putBack(emptied, was, ["g\u0000a"], 0);
    expect(back.tabs).toHaveLength(1);
    expect(tab(back, "one")).toEqual(was);
  });

  it("gives a tab of its own, a new id, where the emptied tab holds something new", () => {
    const l = open(empty("one"), "g\u0000a"),
      was = tab(l, "one"),
      used = open(closeShown(l), "g\u0000z");
    const back = putBack(used, was, ["g\u0000a"], 0, [], false, "new");
    expect(back.tabs.map((t) => [t.id, t.tasks])).toEqual([
      ["new", ["g\u0000a"]],
      ["one", ["g\u0000z"]],
    ]);
    expect(back.current).toBe("one");
  });

  it("puts a task back beside what its tab holds now (`into`), that tab's arrangement its own", () => {
    const l = twoTabs(),
      out = { ...l, tabs: l.tabs.map((t) => (t.id === "two" ? { ...t, tasks: [B], screen: null } : t)) };
    const back = putBack(out, tab(l, "two"), [C], 1, [], true);
    expect(tab(back, "two")).toMatchObject({ tasks: [B, C], screen: null });
    expect(back.tabs).toHaveLength(2);
  });
});

describe("keepActor", () => {
  it("undoes forgetActor, once", () => {
    const l = remember(empty("one"), "k", left, 1),
      forgot = forgetActor(l, "k", "b");
    expect(forgot.tasks.k.left!.actors).toEqual(["a"]);
    const kept = keepActor(forgot, "k", "b");
    expect(kept.tasks.k.left!.actors).toEqual(["a", "b"]);
    expect(keepActor(kept, "k", "b")).toBe(kept);
    expect(keepActor(kept, "none", "b")).toBe(kept);
  });
});
