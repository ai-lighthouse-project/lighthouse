// What the list works out apart from the page for its presses and drags: what a drag may do and what its drop does, what
// a change of the folders does to the tree, the looks and tasks a home brings.
import { describe, expect, it } from "vitest";
import * as DR from "./drag-rules";
import * as FE from "./folder-edits";
import { everySeen } from "./seen-model";
import { actor, app, ctxOf, gatherer } from "./testing";
import type { ListTree, ListTree as Tree } from "@lighthouse/ui/home/list";

const drag = (more: Partial<DR.Drag>): DR.Drag => ({ g: "g", cs: null, folder: null, ...more });

describe("a drag of the list's rows (step 35: a drop only files)", () => {
  const a1 = actor("g", "a1"),
    a2 = actor("g", "a2"),
    crew = actor("g", "boss", { role: "coordinator" });
  const tree: ListTree = {
    folders: [
      { id: 1, parent: null, name: "Work" },
      { id: 2, parent: 1, name: "Inner" },
    ],
    filed: { a2: 1, b1: 2 },
  };
  const home = {
    gatherers: [gatherer("g", [a1, a2, crew]), gatherer("lab", [actor("lab", "b1")])],
    tree,
    tasks: { tasks: [{ id: 7, name: null }], tasked: { a1: 7, "app:n1": 7 } },
    merged: true,
  };
  const rules = (more = {}): DR.Rules => ({
    ctx: ctxOf({ ...home, ...more }, { apps: { g: [app("g", "n1"), app("g", "n2")] } }),
  });

  it("takes a task whole: every item in it, only that", () => {
    expect(DR.dropOf(rules(), drag({ cs: ["a1"] }), 1)).toMatchObject({ items: ["a1", "app:n1"] });
    expect(DR.dropOf(rules(), drag({ cs: ["app:n2"] }), 1)).toMatchObject({ items: ["app:n2"] }); // in no task: alone
  });
  it("puts items in a folder they are not all in, whatever its group's -- a folder not into itself nor where it is", () => {
    expect(DR.canDrop(rules(), drag({ cs: ["a2"] }), 1)).toBe(false); // there already
    expect(DR.canDrop(rules(), drag({ cs: ["a2"] }), null)).toBe(true);
    expect(DR.canDrop(rules(), drag({ cs: ["a2"] }), 2)).toBe(true); // where lab's b1 is
    expect(DR.canDrop(rules(), drag({ g: "lab", cs: ["b1"] }), null)).toBe(true);
    expect(DR.canDrop(rules(), drag({ g: "", folder: 1 }), 2)).toBe(false); // into one of its own
    expect(DR.canDrop(rules(), drag({ g: "", folder: 2 }), 1)).toBe(false); // where it is
    expect(DR.canDrop(rules(), drag({ g: "", folder: 2 }), null)).toBe(true);
    expect(DR.canDrop(rules(), null, null)).toBe(false);
  });
  it("says what a drop does: items filed with their tasks, keeping their group; a folder moved", () => {
    expect(DR.dropOf(rules(), drag({ cs: ["a1", "a2"] }), 1)).toEqual({
      do: "file",
      g: "g",
      items: ["a1", "app:n1"],
      id: 1,
      picks: "actors",
    });
    expect(DR.dropOf(rules(), drag({ g: "lab", cs: ["b1"] }), null)).toEqual({
      do: "file",
      g: "lab",
      items: ["b1"],
      id: null,
      picks: null,
    });
    expect(DR.dropOf(rules(), drag({ g: "", folder: 2 }), null)).toEqual({ do: "folder", folder: 2, id: null });
  });
});

describe("a change of the folders, made at once", () => {
  const tree = (): Tree => ({
    folders: [
      { id: 1, parent: null, name: "Work", closed: "t" },
      { id: 2, parent: 1, name: "Inner", closed: "t" },
    ],
    filed: { a: 2, b: 1 },
  });
  it("opens a closed folder something is put in, and those it is in", () => {
    const t = tree();
    FE.fileInto(t, ["c"], 2);
    FE.openUp(t, 2);
    expect(t.filed.c).toBe(2);
    expect(t.folders.map((f) => f.closed)).toEqual([null, null]);
    FE.fileInto(t, ["c"], null);
    expect("c" in t.filed).toBe(false);
  });
  it("moves what was in a folder deleted up a level", () => {
    const t = tree();
    FE.deleteFrom(t, 2);
    expect(t.folders.map((f) => f.id)).toEqual([1]);
    expect(t.filed).toEqual({ a: 1, b: 1 });
  });
  it("names a new folder apart from those beside it, and refuses a name one has or a /", () => {
    expect(FE.freeName(tree().folders, "Work")).toBe("Work 2");
    expect(FE.freeName(tree().folders, "Other")).toBe("Other");
    expect(FE.tidyName("  a   b ", 60)).toBe("a b");
    expect(FE.nameRefused("work", ["Work"])).toBe('A folder named "Work" is already there');
    expect(FE.nameRefused("a/b", [])).toBe('Folder names can\'t contain "/"');
    expect(FE.nameRefused("a/b", [], "group")).toBe('Group names can\'t contain "/"');
    expect(FE.nameRefused("New", ["Old"])).toBeNull();
  });
  it("says what closing a folder does", () => {
    expect(FE.closeSays({ open: 2, busy: 1, marks: 1 })).toBe(
      "closes 2 agents (stopping 1 mid-turn) and removes 1 bookmark",
    );
    expect(FE.closeSays({ open: 0, busy: 0, marks: 0 })).toBe("closes it");
  });
});

describe("the looks a home brings", () => {
  it("takes every agent as seen as of what was kept, else as of its last activity", () => {
    const home = { gatherers: [gatherer("g", [actor("g", "a", { last: 5 }), actor("g", "b", { last: 9 })])] };
    expect(everySeen(home, { "g\u0000a": 3 })).toEqual({ "g\u0000a": 3, "g\u0000b": 9 });
  });
});
