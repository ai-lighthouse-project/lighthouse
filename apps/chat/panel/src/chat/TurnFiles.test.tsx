// A turn's files and commands, as the conversation shows them: the files under its message as a tree of their folders,
// the kinds switched in its legend, git's and the temporary folders' files left out until asked for; a command among
// its messages with how it went and the files it touched; what runs in the background under the conversation; a file
// opened call by call.
import { act, fireEvent, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { backendAnswers, commandOf, fakeLighthouse, sourceOf, turnFileOf } from "../core/api/testing";
import { filesClient } from "./files";
import { Below } from "./Below";
import { ChatContext, type Chat } from "./context";
import { Paths } from "./side/CallView";
import { FileView } from "./side/FileView";
import { cmdCounts } from "./side/Side";
import { useSide } from "./side/store";
import { foldsOf } from "./store";
import { testHost } from "./testing";
import { CommandStep, ProgramStep, stepsOf, TurnFiles, type Step } from "./TurnFiles";
import type { ChatFeed, Command, FilesData, Reply, TurnFile } from "./types";

const ICONS = { x: "M5 5" };
const KEY = "g\0a";
const file = (path: string, kinds: string[], over: Partial<TurnFile> = {}): TurnFile =>
  turnFileOf(path, { kinds, ...over });
const cmd = (text: string, over: Partial<Command> = {}): Command => commandOf(text, over);

const data = (files: TurnFile[], commands: Command[] = []): FilesData => ({
  turns: [],
  turn: 0,
  files,
  commands,
  home: "/home/u",
});

/** What the turn list's parts read: a feed of an actor working in /home/u/app, the test page's host, its folds. */
function chat(): Chat {
  const feed = {
    key: KEY,
    gatherer: "g",
    info: { cwd: "/home/u/app" },
    home: { harness_info: {} },
    cwd: "/home/u/app",
    picked: null,
    data: null,
  } as unknown as ChatFeed;
  return { feed, host: testHost(), folds: foldsOf(KEY).getState() };
}

const inChat = (node: React.ReactNode) => render(<ChatContext value={chat()}>{node}</ChatContext>);

function files(d: FilesData | null, over: { failed?: boolean; live?: boolean } = {}) {
  return inChat(
    <TurnFiles n={0} d={d} list={d ? (d.files ?? null) : null} failed={!!over.failed} live={!!over.live} />,
  );
}

beforeEach(() => {
  localStorage.clear();
  useSide.setState({
    hiddenKinds: new Set(["hit"]),
    showTmp: false,
    showGit: false,
    bgOpen: false,
    leftOpen: false,
    artOpen: false,
  });
  foldsOf(KEY).setState({ sel: null, dirs: new Set(), filesAt: 0 });
});

describe("a turn's files, in the panel at the left", () => {
  it("lists them as a tree, a chain of single folders as one row, the session's directory marked", () => {
    const { container } = files(
      data([file("/home/u/app/src/a.ts", ["edit"]), file("/home/u/app/src/b.ts", ["read"]), file("/etc/x", ["read"])]),
    );
    const rows = [...container.querySelectorAll(".fl-dir, .fl-file")].map((n) => n.querySelector(".name")!.textContent);
    expect(rows).toEqual(["/", "etc/", "x", "~/app/", "src/", "a.ts", "b.ts"]);
    expect(container.querySelector(".fl-dir .wd")!.textContent).toBe("cwd");
    expect(container.querySelector(".fl-side .fl-h > span")!.textContent).toBe("3 files");
    expect(container.querySelector(".fl-wd .p")!.textContent).toBe("~/app");
  });

  it("says they are loading, or could not be", () => {
    expect(files(null).container.querySelector(".fv-note")!.textContent).toBe("Loading files…");
    expect(files(null, { failed: true }).container.querySelector(".fv-note")!.textContent).toBe(
      "Couldn't load this turn's files.",
    );
  });

  it("leaves out the kinds switched off, and says why none is left", () => {
    const { container } = files(data([file("/a/hit.ts", ["hit"])]));
    expect(container.querySelector(".fl-file")).toBeNull();
    expect(container.querySelector(".fl-scroll > .fv-note")!.textContent).toBe(
      "Only 1 file of the kinds turned off below.",
    );
    const hits = [...container.querySelectorAll(".fl-kinds .kind")].find((b) => b.textContent === "search hit")!;
    expect(hits.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(hits);
    expect(useSide.getState().hiddenKinds.has("hit")).toBe(false);
    expect(JSON.parse(localStorage.getItem("ag-platform-files-hidden-kinds")!)).toEqual([]);
  });

  it("leaves out the temporary folders' and git's files until asked for", () => {
    const both = data([file("/tmp/t.txt", ["write"], { temporary: true }), file("/a/g.ts", [], { git: ["edit"] })]);
    const { container, unmount } = files(both);
    expect(container.querySelector(".fl-scroll > .fv-note")!.textContent).toBe("Only 1 file git changed.");
    expect(container.querySelector("label.tmp")!.textContent).toBe("tmp (1)");
    expect(container.querySelector(".fl-kinds .kind:last-of-type")!.textContent).toBe("by git (1)");
    act(() => useSide.getState().setGit(true));
    unmount();
    const again = files(both);
    expect([...again.container.querySelectorAll(".fl-file .name")].map((n) => n.textContent)).toEqual(["g.ts"]);
  });

  it("picks a file by a click, by its turn; folds a folder; and closes by its button", () => {
    const f = file("/home/u/app/a.ts", ["edit"], { changed: [3, 1] });
    const { container } = files(data([f]));
    expect(container.querySelector(".fl-file .chg")!.textContent).toBe("+3−1");
    fireEvent.click(container.querySelector(".fl-file")!);
    expect(foldsOf(KEY).getState().sel).toEqual({ n: 0, path: "/home/u/app/a.ts" });
    fireEvent.click(container.querySelector(".fl-dir")!);
    expect(foldsOf(KEY).getState().dirs.has("/home/u/app")).toBe(true);
    fireEvent.click(container.querySelector(".fl-h .fold")!);
    expect(foldsOf(KEY).getState().filesAt).toBeNull();
    expect(foldsOf(KEY).getState().sel).toBeNull(); // the file picked among them closed with them
  });
});

describe("a command among a turn's messages", () => {
  it("says how it went and what it was; opened, the files it touched, one picked by a click", () => {
    const touched = cmd("edit a", {
      files: ["/home/u/app/a.ts"],
      did: { "/home/u/app/a.ts": ["edit"] },
      changed: [2, 0],
    });
    const { container } = inChat(
      <>
        <CommandStep c={cmd("ls", { error: true })} ci={0} n={3} running />
        <CommandStep c={cmd("sleep 9", { running: true })} ci={1} n={3} running />
        <CommandStep c={cmd("sleep 9", { running: true })} ci={2} n={3} running={false} />
        <CommandStep c={touched} ci={3} n={3} running={false} />
      </>,
    );
    expect([...container.querySelectorAll(".fl-step .lbl")].map((n) => n.textContent)).toEqual([
      "Failed:",
      "Running:",
      "Ran:",
      "Ran:",
    ]);
    expect(container.querySelector("#fl-cmd-3-3 .chg")!.textContent).toBe("+2");
    fireEvent.click(container.querySelector("#fl-cmd-3-3 .fl-cmd-files button")!);
    expect(foldsOf(KEY).getState().sel).toEqual({ n: 3, path: "/home/u/app/a.ts" });
    expect(cmdCounts([cmd("a", { error: true }), cmd("b")], false)).toEqual({ ok: 1, err: 1, run: 0 });
  });

  it("drawn by its kind alone, has its line fetched; opened with its line alone, has the rest of it fetched", async () => {
    const asked: Record<string, unknown>[] = [];
    backendAnswers(fakeLighthouse(), {
      files: (_channel, q) => {
        asked.push(q);
        return q.part === "one"
          ? { turn: 3, index: q.index, command: null }
          : { turn: 3, first: q.first, commands: [] };
      },
    });
    const which = { gatherer: "g", channel: "a", turn: 3, row: 30, cwd: "/home/u/app" };
    const line = cmd("make", { have: "line", output: "" });
    const { container } = inChat(
      <>
        <CommandStep
          c={cmd("", { have: "kind", call: { view: { shape: "shell" } } })}
          ci={4}
          n={3}
          running={false}
          which={which}
        />
        <CommandStep c={line} ci={5} n={3} running={false} which={which} />
      </>,
    );
    expect(container.querySelector("#fl-cmd-3-4 summary")!.textContent).toBe("●…"); // (no line yet: a dot and an ellipsis)
    await waitFor(() => expect(asked.filter((q) => q.part === "lines")).toHaveLength(1));
    expect(asked[0]).toMatchObject({ part: "lines", first: 4, last: 5, turn: 3 });
    expect(container.querySelector("#fl-cmd-3-5 .fv-note")!.textContent).toBe("Loading…"); // (its call, its output)
    fireEvent.click(container.querySelector("#fl-cmd-3-5 summary")!); // (opened: its toggle)
    await waitFor(() => expect(asked.filter((q) => q.part === "one")).toHaveLength(1));
    expect(asked.find((q) => q.part === "one")).toMatchObject({ index: 5, turn: 3 });
    fireEvent.click(container.querySelector("#fl-cmd-3-4 summary")!); // its line not come yet: opened all the same
    await waitFor(() => expect(asked.filter((q) => q.part === "one")).toHaveLength(2));
    expect(asked.filter((q) => q.part === "one")[1]).toMatchObject({ index: 4 });
  });

  it("comes among the messages after as many commands as each message's `after` says", () => {
    const r = (text: string, after: number) => ({ kind: "text", text, after }) as Reply;
    const steps = stepsOf(
      [
        [r("one", 0), 0],
        [r("two", 2), 1],
      ],
      [cmd("a"), cmd("b"), cmd("c")],
    );
    expect(steps.map((x) => ("c" in x ? x.c.text : "r" in x ? x.r.text : ""))).toEqual(["one", "a", "b", "two", "c"]);
    expect(stepsOf([[r("one", 1), 0]], null).length).toBe(1); // no commands: the messages alone
  });
});

describe("a lighthouse_exec program among a turn's messages", () => {
  const r = (text: string, after: number) => ({ kind: "text", text, after }) as Reply;
  const prog = (n: number, over: Partial<NonNullable<Command["program"]>> = {}) => ({
    id: "x1",
    n,
    of: 3,
    text: "Count the TODOs",
    error: false,
    ...over,
  });
  const cmds = () => [
    cmd("ls"),
    cmd("chat_say: Counting.", { program: prog(0, { code: "print(n)", output: "2\n" }) }),
    cmd("grep -c TODO a.py", { program: prog(1) }),
    cmd("notes_add", { program: prog(2) }),
    cmd("git status"),
  ];
  const said = (x: Step) =>
    "c" in x ? x.c.text : "g" in x ? `${x.g.text}: ${x.cs.map((y) => y.c.text).join(", ")}` : x.r.text;

  it("is a step of its own, its commands under it -- its lighthouse.say among them -- its messages after them all", () => {
    const steps = stepsOf(
      [
        [r("Counting.", 4), 0],
        [r("Done.", 5), 1],
      ],
      cmds(),
    );
    expect(steps.map(said)).toEqual([
      "ls",
      "Count the TODOs: chat_say: Counting., grep -c TODO a.py, notes_add",
      "Counting.",
      "git status",
      "Done.",
    ]);
    const g = steps[1] as Extract<Step, { g: unknown }>;
    expect([g.first, g.cs.map((y) => y.ci), g.head!.text]).toEqual([1, [1, 2, 3], "chat_say: Counting."]);
    expect(stepsOf([[r("Counting.", 2), 0]], cmds()).map(said)).toEqual([
      "ls",
      "Count the TODOs: chat_say: Counting., grep -c TODO a.py, notes_add",
      "Counting.",
      "git status",
    ]);
    // a kind of command switched off: the rest of the program's still under its row, its first still its head
    const some = stepsOf([], cmds(), (c) => !c.text.startsWith("chat_say"));
    expect(some.map(said)).toEqual(["ls", "Count the TODOs: grep -c TODO a.py, notes_add", "git status"]);
    expect((some[1] as Extract<Step, { g: unknown }>).first).toBe(1);
    // two programs one after the other: a row each
    const two = [
      cmd("a", { program: prog(0, { of: 1 }) }),
      cmd("b", { program: prog(0, { id: "x2", of: 2 }) }),
      cmd("c", { program: prog(1, { id: "x2", of: 2 }) }),
    ];
    expect(stepsOf([], two).map(said)).toEqual(["Count the TODOs: a", "Count the TODOs: b, c"]);
  });

  it("shows an empty live program, then its first completed command while the program is still running", () => {
    const pending = cmd("Count the TODOs", { running: true, program: prog(0, { of: 0, running: true }) });
    const ran = cmd("grep -c TODO a.py", { program: prog(0, { of: 1, running: true }) });
    const { container } = inChat(
      <>
        <ProgramStep g={pending.program!} first={0} head={pending} cs={[{ c: pending, ci: 0 }]} n={0} running />
        <ProgramStep g={ran.program!} first={0} head={ran} cs={[{ c: ran, ci: 0 }]} n={1} running />
      </>,
    );
    const [empty, withCommand] = container.querySelectorAll(".fl-prog");
    expect(empty.querySelector(".lbl")!.textContent).toBe("Running:");
    expect(empty.querySelector(".fl-prog-n")!.textContent).toBe("0 calls");
    expect(empty.querySelectorAll(".fl-prog-calls > .fl-step")).toHaveLength(0);
    expect(withCommand.querySelector(".lbl")!.textContent).toBe("Running:");
    expect(withCommand.querySelector(".fl-prog-calls")!.textContent).toContain("grep -c TODO a.py");
  });

  it("says how it went, its line and how many calls it made; opened, its code and what it printed", () => {
    const g = stepsOf([], cmds())[1] as Extract<Step, { g: unknown }>;
    const { container } = inChat(
      <>
        <ProgramStep g={g.g} first={g.first} head={g.head} cs={g.cs} n={3} running={false} />
        <ProgramStep g={{ ...g.g, error: true }} first={7} head={undefined} cs={[]} n={3} running={false} />
      </>,
    );
    const row = container.querySelector("#fl-prog-3-1")!;
    expect(row.querySelector(":scope > details .lbl")!.textContent).toBe("Ran:");
    expect(row.querySelector(":scope > details .first")!.textContent).toBe("Count the TODOs");
    expect(row.querySelector(".fl-prog-n")!.textContent).toBe("3 calls");
    expect([...row.querySelectorAll(".fl-prog-calls > .fl-step")].map((n) => n.id)).toEqual([
      "fl-cmd-3-1",
      "fl-cmd-3-2",
      "fl-cmd-3-3",
    ]);
    expect(row.querySelector(":scope > details .cv-src")!.textContent).toContain("print(n)");
    expect(row.querySelector(":scope > details .out")!.textContent).toBe("2");
    expect(container.querySelector("#fl-prog-3-7 > details .lbl")!.textContent).toBe("Failed:");
  });

  it("opened before its first command is whole, has that command fetched whole", async () => {
    const asked: Record<string, unknown>[] = [];
    backendAnswers(fakeLighthouse(), {
      files: (_channel, q) => {
        asked.push(q);
        return q.part === "one"
          ? { turn: 3, index: q.index, command: null }
          : { turn: 3, first: q.first, commands: [] };
      },
    });
    const which = { gatherer: "g", channel: "a", turn: 3, row: 30, cwd: "/home/u/app" };
    const lines = cmds().map((c) => ({ ...c, have: "line" as const }));
    const g = stepsOf([], lines)[1] as Extract<Step, { g: unknown }>;
    const { container } = inChat(
      <ProgramStep g={g.g} first={g.first} head={g.head} cs={g.cs} n={3} running={false} which={which} />,
    );
    const row = container.querySelector(".fl-prog")!; // (by its place: an earlier test's row has its id too)
    expect(row.querySelector(":scope > details .fv-note")!.textContent).toBe("Loading…");
    fireEvent.click(row.querySelector(":scope > details > summary")!);
    await waitFor(() => expect(asked.filter((q) => q.part === "one")).toHaveLength(1));
    expect(asked.find((q) => q.part === "one")).toMatchObject({ index: 1, turn: 3 });
  });
});

describe("what runs in the background, under the conversation", () => {
  it("is nothing while nothing runs; else a heading, opened by a click to the tasks", () => {
    expect(render(<Below tasks={[]} />).container.innerHTML).toBe("");
    const bg = [{ id: "b1", kind: "monitor", label: "watch the logs", started: 100, output: "/tmp/out" }];
    const { container } = render(<Below tasks={bg} />);
    const head = container.querySelector<HTMLElement>(".fl-below .bg-sec > .fl-h")!;
    expect(head.textContent).toBe("▶1 background task running");
    expect(container.querySelector(".fl-cmd")).toBeNull();
    fireEvent.click(head);
    expect(useSide.getState().bgOpen).toBe(true);
    expect(container.querySelector("#fl-bg-b1 summary")!.textContent).toBe("Monitorwatch the logs");
  });

  it("puts what it left running once its work was done in a section of its own, folded the same way", () => {
    const bg = [
      { id: "b1", kind: "command", label: "Run the tests", started: 100, waited_on: true },
      { id: "b2", kind: "command", label: "Serve the docs preview", started: 100, waited_on: false },
      { id: "b3", kind: "command", label: "Build", started: 100 }, // (its call did not say: waited on)
    ];
    const { container } = render(<Below tasks={bg} />);
    const heads = [...container.querySelectorAll<HTMLElement>(".fl-below .bg-sec > .fl-h")];
    expect(heads.map((h) => h.textContent)).toEqual(["▶2 background tasks running", "▶1 left running"]);
    expect(heads[1]!.closest("section")!.classList.contains("left-sec")).toBe(true);
    fireEvent.click(heads[1]!);
    expect(useSide.getState().leftOpen).toBe(true);
    expect(useSide.getState().bgOpen).toBe(false);
    expect(container.querySelector(".left-sec #fl-bg-b2 summary")!.textContent).toBe("CommandServe the docs preview");
    expect(container.querySelector(".left-sec #fl-bg-b1")).toBeNull();
    const only = render(<Below tasks={[bg[1]!]} />).container;
    expect([...only.querySelectorAll(".fl-h")].map((h) => h.textContent)).toEqual(["▼1 left running"]);
  });

  it("shows passive notifications separately and removes rows when they end", () => {
    const tasks = [
      { id: "timer", kind: "notification-timer", label: "Status update every 5 min", event_at: 100 },
      { id: "watch", kind: "notification-actor-watch", label: "Waiting for Alex to finish", waited_on: false },
      { id: "browser", kind: "notification-browser-wait", label: "Wait for export", waited_on: false },
    ];
    const { container, rerender } = render(<Below tasks={tasks} />);
    const heads = container.querySelectorAll(".bg-sec > .fl-h");
    expect(heads).toHaveLength(1);
    expect(heads[0]!.textContent).toBe("▶3 pending notifications");
    fireEvent.click(heads[0]!);
    expect(container.textContent).toContain("Next update at ");
    expect(container.textContent).toContain("Waiting for Alex to finish");
    expect(container.textContent).toContain("Wait for export");
    rerender(<Below tasks={tasks.slice(0, 1)} />);
    expect(container.textContent).toContain("1 pending notification");
    expect(container.textContent).not.toContain("Waiting for Alex to finish");
    rerender(<Below tasks={[]} />);
    expect(container.innerHTML).toBe("");
  });

  it("puts the artifacts under them, folded to their count, their list shown once opened", () => {
    const { container } = render(<Below tasks={[]} count={2} artifacts={<ul className="list" />} />);
    const head = container.querySelector<HTMLElement>(".fl-below .art-sec > .fl-h")!;
    expect(head.textContent).toBe("▶2 artifacts");
    expect(container.querySelector(".list")).toBeNull();
    fireEvent.click(head);
    expect(useSide.getState().artOpen).toBe(true);
    expect(container.querySelector(".art-sec .list")).not.toBeNull();
    expect(localStorage.getItem("ag-platform-chat-artifacts-open")).not.toBeNull();
  });
});

describe("a file opened", () => {
  it("lists the calls that touched it, the last opened, each with what it did", () => {
    const f = file("/home/u/app/a.ts", ["read", "edit"], {
      sources: [
        sourceOf({ via: "Read a.ts", kinds: ["read"], blocks: [{ t: "lines", start: 1, lines: ["one", "two"] }] }),
        sourceOf({
          via: "Edit a.ts",
          kind: "edit",
          kinds: ["edit"],
          blocks: [{ t: "diff", at: 2, old: ["two"], new: ["2"] }],
          checked: true,
        }),
      ],
    });
    const { container } = render(
      <Paths value={{ cwd: "/home/u/app", home: "/home/u" }}>
        <FileView f={f} path="a.ts" id="fl-0-0" gatherer="g" showGit={false} close={() => {}} icons={ICONS} />
      </Paths>,
    );
    const calls = container.querySelectorAll<HTMLDetailsElement>("details.fv-call");
    expect([...calls].map((c) => c.open)).toEqual([false, true]);
    expect(calls[1].querySelector(".what")!.textContent).toBe("edited · checked");
    expect([...calls[0].querySelectorAll(".ln .no")].map((n) => n.textContent)).toEqual(["1", "2"]);
    expect([...calls[1].querySelectorAll(".ln .mk")].map((n) => n.textContent)).toEqual(["−", "+"]);
  });

  it("fetches its calls' lines as it opens, the turn's list having left them out", async () => {
    const fake = fakeLighthouse();
    const asked: unknown[] = [];
    fake.answers.request = (args: Record<string, unknown>) => {
      asked.push([args.path, (args.options as { query?: unknown } | undefined)?.query]);
      return {
        path: "/home/u/app/a.ts",
        turn: 0,
        sources: [
          { blocks: [{ t: "lines", start: 1, lines: ["one", "two"] }] },
          { blocks: [{ t: "write", created: true }] },
        ],
      };
    };
    const read = sourceOf({ via: "Read a.ts", kinds: ["read"] }),
      wrote = sourceOf({ via: "Write a.ts", kind: "write", kinds: ["write"] });
    delete read.blocks; // (the list's: its lines left out)
    delete wrote.blocks;
    const f = file("/home/u/app/a.ts", ["read", "write"], { sources: [read, { ...wrote, created: true }] });
    const which = { gatherer: "g", channel: "a", turn: null, cwd: "/home/u/app" };
    const { container } = render(
      <Paths value={{ cwd: "/home/u/app", home: "/home/u" }}>
        <FileView
          f={f}
          path="a.ts"
          id="fl-0-0"
          gatherer="g"
          showGit={false}
          close={() => {}}
          icons={ICONS}
          which={which}
        />
      </Paths>,
    );
    const calls = () => container.querySelectorAll<HTMLDetailsElement>("details.fv-call");
    expect(calls()[1].querySelector(".what")!.textContent).toBe("created"); // (as the list says, before its lines)
    expect(container.querySelector(".fv-call .fv-note")!.textContent).toBe("Loading…");
    await waitFor(() =>
      expect([...calls()[0].querySelectorAll(".ln .no")].map((n) => n.textContent)).toEqual(["1", "2"]),
    );
    expect(asked).toEqual([["chat/a/file", { group: "g", cwd: "/home/u/app", path: "/home/u/app/a.ts" }]]);
    filesClient.clear();
  });
});
