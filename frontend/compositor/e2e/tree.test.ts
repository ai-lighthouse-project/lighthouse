// The shipped helpers' tree builders (lighthouse/testing/e2e/tree.ts), which apps' own browser tests fake the list's tree
// with: what each makes, read back as the page reads it (@lighthouse/ui/home/list's listViews) -- one tree from the
// list's top (step 35). A unit test, vitest's (vite.config.ts), not Playwright's (its specs are e2e/*.spec.ts).
import { describe, expect, it } from "vitest";
import { listViews } from "@lighthouse/ui/home/list";
import { appItem, inFolder, inTask, withNodes, type Tree } from "../../../lighthouse/testing/e2e/tree";

const CH = "chan-a";
const KEY = "0123456789abcdef";
/** A tree with nothing in it yet. */
const none = (): Tree => ({});

describe("withNodes", () => {
  it("puts each node in place of its id's, keeping what it leaves out, and files the items", () => {
    const tree: Tree = {
      nodes: [{ id: "folder:1", kind: "folder", parent: null, name: "Old", hidden: null, closed: null }],
      items: { [CH]: "folder:1", other: "folder:1" },
    };
    const got = withNodes(tree, [{ id: "folder:1", name: "New" }, { id: "task:4" }], { [CH]: "task:4", other: null });
    expect(got).toBe(tree);
    expect(got.nodes).toEqual([
      { id: "folder:1", kind: "folder", parent: null, name: "New", hidden: null, closed: null },
      { id: "task:4", kind: "task", parent: null, name: "", hidden: null, closed: null },
    ]);
    expect(got.items).toEqual({ [CH]: "task:4" });
  });

  it("knows each node's kind by its id, and refuses one that is no node's (a group is none)", () => {
    const got = withNodes(none(), [{ id: "all", hidden: "shown" }, { id: "task:2" }]);
    expect(got.nodes?.map((n) => n.kind)).toEqual(["all", "task"]);
    expect(() => withNodes(none(), [{ id: "folder:x" }])).toThrow(/not a node/);
    expect(() => withNodes(none(), [{ id: "group:demo" }])).toThrow(/not a node/);
  });
});

describe("inTask", () => {
  it("makes an agent and its app window one task at the list's top", () => {
    const tree = inTask({ nodes: [], items: {} } as Tree, 99, [CH, appItem(KEY)]);
    expect(tree.nodes).toEqual([{ id: "task:99", kind: "task", parent: null, name: "", hidden: null, closed: null }]);
    expect(tree.items).toEqual({ [CH]: "task:99", "app:0123456789abcdef": "task:99" });
    expect(listViews(tree).tasks).toEqual({
      tasks: [{ id: 99, name: "" }],
      tasked: { [CH]: 99, [`app:${KEY}`]: 99 },
    });
  });

  it("makes a task where its first item is, and adds to one there without moving it", () => {
    let tree = inFolder(none(), 3, [CH], { name: "Parsing" });
    tree = inTask(tree, 7, [CH], { name: "Parser work" });
    expect(tree.nodes?.find((n) => n.id === "task:7")?.parent).toBe("folder:3");
    tree = inTask(tree, 7, [appItem(KEY)]);
    expect(tree.nodes?.find((n) => n.id === "task:7")).toMatchObject({ parent: "folder:3", name: "Parser work" });
    const v = listViews(tree);
    expect(v.tasks.tasked).toEqual({ [CH]: 7, [`app:${KEY}`]: 7 });
    // (a task's items filed where the task is)
    expect(v.tree.filed).toEqual({ [CH]: 3, [`app:${KEY}`]: 3 });
  });

  it("makes a task of an item already in one where that task is", () => {
    let tree = inFolder(none(), 2, [CH]);
    tree = inTask(tree, 1, [CH]);
    tree = inTask(tree, 5, [CH]);
    expect(tree.nodes?.find((n) => n.id === "task:5")?.parent).toBe("folder:2");
  });
});

describe("inFolder", () => {
  it("files items in a folder at the list's top, a folder in another, what starts in one its group", () => {
    let tree = inFolder(none(), 1, [CH], { name: "Papers", group: "lab" });
    tree = inFolder(tree, 2, ["chan-b"], { parent: "folder:1", name: "Drafts", closed: "2026-12-03T10:00:00Z" });
    const v = listViews(tree);
    expect(v.tree.folders).toEqual([
      { id: 1, parent: null, name: "Papers", closed: null, hidden: null, group: "lab" },
      { id: 2, parent: 1, name: "Drafts", closed: "2026-12-03T10:00:00Z", hidden: null },
    ]);
    expect(v.tree.filed).toEqual({ [CH]: 1, "chan-b": 2 });
  });
});
