// The History view: its tree and rows (tree.ts), and the view drawn by its mount (mount.tsx) -- rows selected by click,
// shift and ⌘, Esc clearing them, the panel at the right, a message opened to its whole text, the outline loaded a page
// at a time (data.ts).
import { act, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { queryClient } from "../core/api/query";
import { fakeLighthouse, outlineTaskOf } from "../core/api/testing";
import { key } from "../core/model/keys";
import { sizesForTests } from "@lighthouse/ui/lists";
import { loadOutline, outlineKey, outlineOf, useAsked } from "./data";
import { setHistHost } from "./host";
import { drawHistory } from "./mount";
import type { Rec } from "./host";
import { histOf } from "./store";
import {
  buildTree,
  marked,
  rangeOf,
  ranges,
  selState,
  visibleRows,
  withRows,
  type Outline,
  type OutlineEvent,
} from "./tree";

// jsdom lays nothing out: the list (react-virtuoso) takes its box as tall as a few hundred rows, each 40px
sizesForTests.now = { viewportHeight: 20_000, itemHeight: 40 };

const ev = (row_id: number, type: string, text = type, channel = "c1"): OutlineEvent => ({
  row_id,
  channel,
  type,
  text,
  tokens: 10,
  at: 100 + row_id,
});

const EVENTS = [
  ev(1, "system", "setup"),
  ev(2, "user_message", "first ask"),
  ev(3, "tool_call", "ls"),
  ev(4, "agent_message", "done one"),
  ev(5, "user_message", "second ask"),
  ev(6, "agent_message", "done two"),
];

const outline = (over: Partial<Outline> = {}): Outline => ({
  key: key("demo", "c1"),
  gatherer: "demo",
  channel: "c1",
  events: EVENTS,
  tasks: [],
  builds: { c1: { status: "done", since: 2 } },
  last: 6,
  more: false,
  error: "",
  loaded: true,
  ...over,
});

const ALL = () => true;

describe("the history as a tree", () => {
  it("is turns under one task of their own, without tasks; each turn its messages", () => {
    const { tree, byId } = buildTree(outline());
    const task = tree[0].children[0];
    expect(task.whole).toBe(true);
    expect(task.children.map((t) => [t.n, t.ask, t.rows])).toEqual([
      [0, "", [1]],
      [1, "first ask", [2, 3, 4]],
      [2, "second ask", [5, 6]],
    ]);
    expect(byId.get("t:c1:-2:1")!.reply).toBe("done one");
  });

  it("splits by tasks from their first rows, the last one current", () => {
    const tasks = [outlineTaskOf("c1", 1, { name: "Setup" }), outlineTaskOf("c1", 5, { name: "Work", index: 1 })];
    const { tree } = buildTree(outline({ tasks }));
    expect(tree[0].children.map((k) => [k.task?.name, k.current, k.rows])).toEqual([
      ["Setup", false, [1, 2, 3, 4]],
      ["Work", true, [5, 6]],
    ]);
  });

  it("lists the turns holding a type shown, opened to their messages; grouped, each task's row first", () => {
    const { tree } = buildTree(outline({ tasks: [outlineTaskOf("c1", 1, { name: "All" })] }));
    const users = (r: number) => [2, 5].includes(r);
    const flat = visibleRows(tree, false, new Set(["t:c1:0:1"]), users, null);
    expect(flat.rows.map((r) => [r.key, r.depth])).toEqual([
      ["t:c1:0:1", 1],
      ["m:2", 2],
      ["t:c1:0:2", 1],
    ]);
    expect(flat.tops.map((n) => n.id)).toEqual(["t:c1:0:1", "t:c1:0:2"]);
    const grouped = visibleRows(tree, true, new Set(), ALL, null);
    expect(grouped.rows.map((r) => r.key)).toEqual(["k:c1:0"]);
    // searching: only what matches
    expect(visibleRows(tree, false, new Set(), ALL, new Map([[6, "two"]])).rows.map((r) => r.key)).toEqual([
      "t:c1:0:2",
    ]);
  });

  it("selects as text is selected: a row's all, a range of rows, runs for the server", () => {
    const { tree, byId } = buildTree(outline());
    const { rows } = visibleRows(tree, false, new Set(), ALL, null);
    const flat = rows.map((r) => r.key);
    const sel = withRows(rangeOf(flat, flat[1], flat[2], byId), new Map(), byId);
    expect([...sel.keys()]).toEqual([2, 3, 4, 5, 6]);
    expect(sel.get(3)).toEqual(["c1", 10]);
    expect(selState(byId.get(flat[1])!, sel)).toBe("all");
    expect(selState(byId.get(flat[0])!, sel)).toBe("none");
    expect(selState(byId.get(flat[1])!, new Map([[2, ["c1", 1] as const]]))).toBe("some");
    expect(ranges([6, 2, 3, 4, 9])).toEqual([
      [2, 4],
      [6, 6],
      [9, 9],
    ]);
    expect(marked("Probe probe", "PRO")).toEqual([
      { text: "", hit: false },
      { text: "Pro", hit: true },
      { text: "be ", hit: false },
      { text: "pro", hit: true },
      { text: "be", hit: false },
    ]);
  });
});

const ACTOR = key("demo", "c1");
const page = { actor: ACTOR, home: null, cwd: "/w", harness: null, icons: { x: "M0 0" }, now: 1000 };

function drawn(h: Outline = outline()) {
  queryClient.setQueryData(outlineKey(ACTOR), h);
  const node = drawHistory(page, "History");
  document.body.append(node);
  return node;
}
const rows = (node: HTMLElement) => [...node.querySelectorAll<HTMLElement>(".h-row")];
const press = (row: Element, opts: MouseEventInit = {}) => {
  fireEvent.mouseDown(row.querySelector(".h-main")!, { button: 0, ...opts });
  fireEvent.mouseUp(document);
};

afterEach(() => {
  document.body.replaceChildren();
  queryClient.clear();
  histOf(ACTOR).setState({
    sel: new Map(),
    open: new Set(),
    last: null,
    panel: false,
    q: "",
    query: "",
    gatherer: null,
    actor: null,
  });
  vi.unstubAllGlobals();
});

describe("the view, drawn by its mount", () => {
  it("says it loads until the agent's outline is in, then lists its turns of the types shown", () => {
    queryClient.setQueryData(outlineKey(ACTOR), outline({ loaded: false }));
    const node = drawHistory(page, "History");
    expect(node.matches("div.chat-frame.hist#chat-list")).toBe(true);
    expect(node.textContent).toBe("Loading…");
    drawn();
    expect(rows(node).map((r) => r.dataset.key)).toEqual(["t:c1:-2:1", "t:c1:-2:2"]);
    expect(node.querySelector(".h-group")!.textContent).toBe("Group by tasks");
    expect(node.querySelector(".h-types-btn")!.textContent).toBe("ShowUser, Assistant▾");
    expect(node.querySelector(".h-build")!.textContent).toBe("No tasks yet · 2 user messages");
  });

  it("selects rows by click, shift-click and ⌘-click, the panel showing what; Esc clears them", () => {
    const node = drawn();
    const [one, two] = rows(node);
    act(() => press(one));
    expect(one.classList.contains("on")).toBe(true);
    expect(node.querySelector(".h-side.open .h-picked")!.textContent).toBe("3 messages · about 30 tokens");
    act(() => press(two, { shiftKey: true }));
    expect(rows(node).every((r) => r.classList.contains("on"))).toBe(true);
    act(() => press(one, { metaKey: true }));
    expect([one.classList.contains("on"), two.classList.contains("on")]).toEqual([false, true]);
    act(() => {
      fireEvent.keyDown(document.body, { key: "Escape" });
    });
    expect(rows(node).some((r) => r.classList.contains("on"))).toBe(false);
    expect(node.querySelector(".h-side.closed")).not.toBeNull();
    act(() => {
      fireEvent.keyDown(document.body, { key: "a", metaKey: true });
    });
    expect(histOf(ACTOR).getState().sel.size).toBe(5);
  });

  it("keeps each agent's selection apart: two panes' History, each its own rows picked and its own panel", () => {
    const OTHER = key("demo", "c2");
    queryClient.setQueryData(outlineKey(OTHER), outline({ key: OTHER, channel: "c2" }));
    const node = drawn(),
      other = drawHistory({ ...page, actor: OTHER }, "History");
    const panes = [node, other].map((n) => {
      const pane = Object.assign(document.createElement("section"), { className: "pane" });
      pane.append(n);
      return pane;
    });
    panes[0].id = "pane-here";
    document.body.append(...panes);
    expect(other).not.toBe(node); // a frame each
    act(() => press(rows(node)[0]));
    expect(histOf(ACTOR).getState().sel.size).toBe(3);
    expect(histOf(OTHER).getState().sel.size).toBe(0); // not picked in the other's
    expect(node.querySelector(".h-side.open")).not.toBeNull();
    expect(other.querySelector(".h-side.closed")).not.toBeNull();
    act(() => press(rows(other)[1]));
    expect([histOf(ACTOR).getState().sel.size, histOf(OTHER).getState().sel.size]).toEqual([3, 2]);
    // ⌘A in the pane in focus: its own rows alone
    panes[1].classList.add("focused");
    act(() => {
      fireEvent.keyDown(document.body, { key: "a", metaKey: true });
    });
    expect([histOf(ACTOR).getState().sel.size, histOf(OTHER).getState().sel.size]).toEqual([3, 5]);
    histOf(OTHER).setState({ sel: new Map(), panel: false, last: null });
  });

  it("opens a turn to its messages, and a message to its whole text, fetched once", async () => {
    const fake = fakeLighthouse({
      answers: { "agents.history": { items: [{ name: "user_message", text: "first ask, in full", clipped: 3 }] } },
    });
    const node = drawn();
    act(() => fireEvent.click(rows(node)[0].querySelector(".h-tw")!));
    expect(rows(node).map((r) => r.dataset.key)).toEqual(["t:c1:-2:1", "m:2", "m:4", "t:c1:-2:2"]);
    act(() => fireEvent.click(rows(node)[1].querySelector(".h-tw")!));
    await waitFor(() =>
      expect(node.querySelector(".h-full")!.textContent).toBe("first ask, in full\n… 3 more characters not shown"),
    );
    expect(fake.made("agents.history")).toEqual([{ channel: "c1", first: 2, last: 2, group: "demo" }]);
  });
});

describe("a long history", () => {
  const long = (turns: number) =>
    Array.from({ length: turns * 2 }, (_, i) =>
      ev(i + 1, i % 2 ? "agent_message" : "user_message", i % 2 ? `answer ${i >> 1}` : `ask ${i >> 1}`),
    );

  it("lists every row, puts only those around the view on the page, and marks where the timeline begins", () => {
    const tall = sizesForTests.now;
    sizesForTests.now = { viewportHeight: 400, itemHeight: 40 }; // the list 10 rows tall
    try {
      const node = drawn(outline({ events: long(3000), more: true }));
      const shown = rows(node);
      expect(node.querySelector(".h-list")!.hasAttribute("tabindex")).toBe(false); // no tab stop of its own
      expect(shown.length).toBeGreaterThan(10);
      expect(shown.length).toBeLessThan(200);
      expect(shown[0].className).toBe("h-row turn nested first");
      expect(shown[1].className).toBe("h-row turn nested");
      expect(node.querySelector(".h-row.last")).toBeNull(); // the last of 3,000: not on the page
      // ⌘A selects every row listed, not those on the page
      act(() => {
        fireEvent.keyDown(document.body, { key: "a", metaKey: true });
      });
      expect(histOf(ACTOR).getState().sel.size).toBe(6000);
    } finally {
      sizesForTests.now = tall;
    }
  });

  it("draws Load more under the last row while the outline is not all loaded", () => {
    const node = drawn(outline({ more: true }));
    const [first, last] = rows(node);
    expect([first.classList.contains("first"), last.classList.contains("last")]).toEqual([true, true]);
    expect(node.querySelector(".h-foot > .h-more")!.textContent).toBe("Load more");
  });
});

describe("the outline", () => {
  afterEach(() => setHistHost(null));

  it("loads all at first, a page at a time, then only what came after", async () => {
    const pages: Record<string, unknown> = {
      "0": { events: EVENTS.slice(0, 3), tasks: [], builds: {}, more: true },
      "3": { events: EVENTS.slice(3), tasks: [], builds: {}, more: false },
      "6": { events: [ev(7, "user_message", "third")], tasks: [], builds: {}, more: false },
    };
    const fake = fakeLighthouse({ answers: { "history.outline": ({ after }: { after: number }) => pages[after] } });
    const listed: string[] = [];
    setHistHost({ records: { ...recordsOf([]), list: async (g) => (listed.push(g), []) } });
    await loadOutline(ACTOR);
    expect(outlineOf(ACTOR)).toMatchObject({ last: 6, loaded: true, more: false });
    await loadOutline(ACTOR);
    expect(outlineOf(ACTOR)!.events.map((e) => e.row_id)).toEqual([1, 2, 3, 4, 5, 6, 7]);
    expect(fake.made("history.outline")).toEqual([0, 3, 6].map((after) => ({ group: "demo", channel: "c1", after })));
    expect(listed).toEqual(["demo"]); // the group's records, kept 10 s
  });

  it("says why it was not loaded", async () => {
    fakeLighthouse({
      answers: {
        "history.outline": () => {
          throw new Error("demo: no database yet");
        },
      },
    });
    await loadOutline(ACTOR);
    expect(outlineOf(ACTOR)).toMatchObject({ loaded: true, error: "Not loaded: demo: no database yet" });
  });

  it("asks for a build once the view opens on an agent due one, and loads its tasks as it starts", async () => {
    let built = false;
    const fake = fakeLighthouse({
      answers: {
        "history.build": () => ({ started: (built = true) }),
        "history.outline": () => ({
          events: [],
          tasks: [],
          builds: { c1: { status: built ? "running" : "done", since: 12 } },
          more: false,
        }),
      },
    });
    setHistHost({ shown: () => true, paused: () => true });
    await loadOutline(ACTOR);
    await waitFor(() => expect(outlineOf(ACTOR)!.builds.c1.status).toBe("running"));
    await loadOutline(ACTOR); // not held by the ask's own load
    expect(fake.calls.map((c) => c.call).filter((c) => c !== "request")).toEqual([
      "history.outline",
      "history.build",
      "history.outline",
      "history.outline",
    ]);
    expect(fake.made("history.build")).toEqual([{ channel: "c1", group: "demo" }]);
    expect(useAsked.getState().asked.has(ACTOR)).toBe(true);
    expect(useAsked.getState().built[ACTOR]).toEqual({ started: true });
  });
});

/** Records kept in memory, as a host keeps them: `kept`, by id. */
function recordsOf(list: Rec[]) {
  const kept = new Map(list.map((r) => [r.id, r]));
  return {
    kept,
    list: async (g: string) => [...kept.values()].filter((r) => r.gatherer === g).reverse(),
    get: async (id: string) => kept.get(id) ?? null,
    delete: async (id: string) => void kept.delete(id),
    save: async (rec: Rec) => (kept.set(rec.id, rec), rec),
  };
}

const JOB = {
  id: "0123456789ab",
  rows: [[2, 4]],
  messages: 3,
  turns: 1,
  channels: ["c1"],
  dirs: ["/w"],
  tokens: 30,
  prompt_tokens: 40,
  running: true,
};

describe("what the Gatherer's model makes", () => {
  afterEach(() => setHistHost(null));

  /** The rows of the first turn picked in the actor's History, its records kept by `records`. */
  function picked(records: ReturnType<typeof recordsOf>) {
    setHistHost({ records, home: () => null });
    const node = drawn();
    act(() => press(rows(node)[0]));
    return node;
  }

  it("is asked of the group's model, kept running, waited for, and kept with the memories it made", async () => {
    const records = recordsOf([]);
    let over: (job: unknown) => void = () => {};
    const fake = fakeLighthouse({
      answers: {
        "history.complete": JOB,
        "history.job": () => new Promise((r) => (over = r)),
      },
    });
    const node = picked(records);
    act(() => histOf(ACTOR).setState({ ask: "only the commands" }));
    await act(async () => fireEvent.click(screenButton(node, "Generate memory")));
    const [asked] = fake.made("history.complete");
    expect(asked.rows).toEqual([[2, 4]]);
    expect(asked.instruction).toContain("MEMORIES"); // the memory's system message
    expect(asked.request).toContain("only the commands");
    expect([asked.purpose, asked.group]).toEqual(["platform-memory", "demo"]);
    const running = records.kept.get(JOB.id)!;
    expect(running).toMatchObject({
      gatherer: "demo",
      kind: "memory",
      status: "running",
      messages: 3,
      ask: "only the commands",
    });
    expect(fake.made("history.job")).toEqual([{ job: JOB.id, wait: 60 }]);
    expect(node.querySelector(".h-rec .status")!.textContent).toBe("Working");
    const mems = [{ name: "Use Make!", title: "Deploy", description: "how", type: "feedback", body: "make deploy" }];
    await act(async () => over({ ...JOB, running: false, model: "m/x", output: JSON.stringify(mems), error: "" }));
    await waitFor(() => expect(records.kept.get(JOB.id)!.status).toBe("done"));
    expect(records.kept.get(JOB.id)).toMatchObject({
      model: "m/x",
      memories: [{ name: "use-make", type: "feedback" }],
    });
    await waitFor(() => expect(node.querySelector(".h-mem .t")!.textContent).toBe("Deployfeedback"));
  });

  it("fails one whose answer is not a list of memories, or whose job is no longer known; one deleted is not kept", async () => {
    const records = recordsOf([]);
    const jobs: Record<string, unknown> = {
      a00000000001: { ...JOB, running: false, output: "Here are your memories: ...", error: "" },
    };
    fakeLighthouse({
      answers: {
        "history.job": ({ job }: { job: string }) => {
          if (!jobs[job]) throw Object.assign(new Error(`no job ${job}`), { kind: "not_found" });
          return jobs[job];
        },
      },
    });
    const rec = (id: string, kind = "memory") =>
      ({
        ...JOB,
        id,
        gatherer: "demo",
        kind,
        status: "running",
        created: 1,
        finished: null,
        ask: "",
        model: "",
        output: "",
        error: "",
      }) as unknown as Rec;
    for (const r of [rec("a00000000001"), rec("a00000000002", "summary")]) await records.save(r);
    setHistHost({ records });
    const { loadExtracts } = await import("./data");
    await loadExtracts("demo");
    await waitFor(() => expect(records.kept.get("a00000000001")!.status).toBe("failed"));
    expect(records.kept.get("a00000000001")!.error).toBe("the model didn't return a list of memories. Try again.");
    await waitFor(() =>
      expect(records.kept.get("a00000000002")).toMatchObject({ status: "failed", error: "no job a00000000002" }),
    );
    // one deleted while its job runs: stopped, and not kept again once it is over
    let over: (job: unknown) => void = () => {};
    jobs.a00000000003 = new Promise((r) => (over = r));
    await records.save(rec("a00000000003", "summary"));
    await loadExtracts("demo");
    await records.delete("a00000000003");
    await act(async () => over({ ...JOB, running: false, output: "## Done", error: "" }));
    await new Promise((r) => setTimeout(r, 0));
    expect(records.kept.has("a00000000003")).toBe(false);
  });

  it("is stopped and removed; exported; saved where a harness reads it -- planned, written, and kept in the record", async () => {
    const done = {
      ...JOB,
      id: "b00000000001",
      gatherer: "demo",
      kind: "agents",
      status: "done",
      created: 1,
      finished: 2,
      ask: "",
      model: "m",
      output: "## Commands",
      error: "",
      channels: ["c1"],
    } as unknown as Rec;
    const records = recordsOf([done]);
    const plan = {
      version: "v1",
      where: "Claude Code",
      harness: "claude",
      files: [{ path: "/w/AGENTS.md", action: "create", text: "## Commands" }],
    };
    const fake = fakeLighthouse({
      answers: {
        "history.export": { name: "history.md", text: "# The history" },
        "history.save": ({ version }: { version?: string }) =>
          version ? { saved: ["/w/AGENTS.md"], where: "Claude Code" } : plan,
      },
    });
    const files: string[] = [];
    const { exportRows, planSave, writeSave, deleteRec, setSaving } = await import("./store");
    setHistHost({ records });
    const st = histOf(ACTOR);
    st.setState({ sel: new Map([[2, ["c1", 10] as [string, number]]]) });
    await exportRows(st, "demo", "md", (name, text) => files.push(`${name}: ${text}`));
    expect(files).toEqual(["history.md: # The history"]);
    expect(fake.made("history.export")).toEqual([{ rows: [[2, 2]], format: "md", group: "demo" }]);
    setSaving(st, { id: done.id, harness: "claude", target: "dir", dir: "/w", plan: null, err: "", done: null });
    await planSave(st, done);
    expect(st.getState().saving!.plan).toEqual(plan);
    await writeSave(st, done);
    expect(fake.made("history.save")).toEqual([
      {
        kind: "agents",
        made: { output: "## Commands", memories: [] },
        target: "dir",
        directory: "/w",
        harness: "claude",
      },
      {
        kind: "agents",
        made: { output: "## Commands", memories: [] },
        target: "dir",
        directory: "/w",
        harness: "claude",
        version: "v1",
      },
    ]);
    expect(st.getState().saving!.done).toEqual(["/w/AGENTS.md"]);
    await waitFor(() =>
      expect(records.kept.get(done.id)!.saved).toMatchObject([{ where: "Claude Code", paths: ["/w/AGENTS.md"] }]),
    );
    await deleteRec(done);
    expect(fake.made("history.stop")).toEqual([{ job: done.id }]);
    expect(records.kept.has(done.id)).toBe(false);
    st.setState({ saving: null });
  });
});

const screenButton = (node: HTMLElement, name: string) =>
  [...node.querySelectorAll("button")].find((b) => b.textContent === name)!;
