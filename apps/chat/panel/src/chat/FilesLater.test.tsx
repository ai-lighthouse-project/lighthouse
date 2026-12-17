// (step 36) The conversation drawn as soon as its view comes -- not waiting for the latest turn's files, whose first
// fetch took 1-1.7 s more -- what is drawn of them filling in as they come, never moving the turns' own drawing: the
// home its paths are shown from the one known before (files.ts's knownHome); a turn whose commands show among its
// replies held, "Loading commands…", until they come, then drawn with them -- never its replies first and its commands
// put in between them after.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { loadVendored } from "@lighthouse/ui/testing";
import { backendAnswers, commandOf, fakeLighthouse, replyOf } from "../core/api/testing";
import { filesClient, knownHome } from "./files";
import { useShown } from "./shown";
import { AT, chatView, now, testPage, turn } from "./testing";
import type { FilesData, Turn } from "./types";

const NOW = AT + 3600;
const EVERY = { messages: true, thoughts: true, commands: false, agents: true, notices: true };

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW * 1000);
  localStorage.clear();
  filesClient.clear();
  useShown.setState({ on: EVERY, hiddenCmds: new Set(), hiddenMsgs: new Set() });
  // the latest turn's files asked of Chat's backend: never answered here -- they come as the page hands them on (`data`)
  backendAnswers(fakeLighthouse(), { files: () => new Promise(() => {}) });
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

/** A session whose latest turn ran two commands among its replies, the last still running -- a path under the home. */
function session(): Turn[] {
  const ts = [0, 1, 2].map((n) => turn(n));
  ts.push(
    turn(3, {
      calls: 2,
      replies: [
        replyOf({ kind: "thinking", texts: ["Which file?"], after: 0 }),
        replyOf({ kind: "text", text: "Reading the notes.", message_type: "progress_update", after: 1 }),
        replyOf({ kind: "text", text: "**Done**: the notes are read.", after: 2 }),
      ],
      last: {
        id: "c2",
        text: "cat /home/u/notes.txt",
        call: {
          input: { command: "cat /home/u/notes.txt" },
          view: { shape: "shell", command: "cat /home/u/notes.txt" },
        },
        running: true,
        error: false,
        output: "",
      },
    }),
  );
  return ts;
}
/** The latest turn's files and commands, as their head comes. */
const head = (ts: Turn[]): FilesData => ({
  turns: [],
  turn: ts.length - 1,
  files: [],
  commands: [commandOf("ls /home/u", { running: false }), commandOf("cat /home/u/notes.txt", { running: true })],
  home: "/home/u",
});
/** Each turn as drawn, but its files button: the part of it its files fill in (what it says of them). */
const turnsDrawn = (node: HTMLElement | null) =>
  [...(node?.querySelectorAll(".fl-turn") ?? [])].map((t) => {
    const c = t.cloneNode(true) as HTMLElement;
    c.querySelectorAll(".fl-btns").forEach((b) => b.remove());
    return c.outerHTML;
  });
/** What the latest turn's files button says of its files. */
const filesSay = (node: HTMLElement | null) => node!.querySelector("#fl-turn-3 .fl-files-btn")!.getAttribute("title");

describe("the conversation drawn before its files come", () => {
  it("draws the turns as soon as the view comes, then their files with no turn drawn otherwise", () => {
    localStorage.setItem("ag-platform-chat-home", "/home/u"); // (as an earlier fetch of files kept it)
    const ts = session();
    const view = chatView(ts, { current: now(ts, "working") });
    const { page } = testPage(ts, { data: null, streaming: true, view, running: true });
    const before = page.draw();
    expect(before).not.toBeNull(); // not "Loading…": the view is there
    expect(page.frame!.textContent).not.toContain("Loading…");
    const drawn = turnsDrawn(before);
    expect(drawn).toHaveLength(4);
    // (its running call: said on the lines under it as it works)
    expect(before!.querySelector("#fl-turn-3 .fl-working .now")!.textContent).toBe("Running:cat /home/u/notes.txt");
    expect(filesSay(before)).toBe("This turn's files. Show them at the left"); // (not yet known: never "none")
    // its files come: the turns as they were, its files button saying what they are
    const after = page.draw({ data: head(ts) });
    expect(turnsDrawn(after)).toEqual(drawn);
    expect(filesSay(after)).toBe("No files in this turn. Show them at the left");
  });

  it("says Loading… only until the view comes; the page paused, until its files", () => {
    const ts = session();
    const { page } = testPage(ts, { data: null, streaming: true, view: null });
    expect(page.draw()).toBeNull();
    expect(page.frame!.textContent).toContain("Loading…");
    const paused = testPage(ts, { data: null, streaming: false, view: chatView(ts) }).page;
    expect(paused.draw()).toBeNull();
    expect(paused.draw({ data: { ...head(ts), turns: ts } })).not.toBeNull();
  });

  it("holds a turn's steps while its commands, shown among them, have not come -- then draws them with them", () => {
    useShown.setState({ on: { ...EVERY, commands: true } });
    const ts = session();
    const { page } = testPage(ts, { data: null, streaming: true, view: chatView(ts, { current: now(ts, "working") }) });
    const before = page.draw()!;
    const latest = () => page.frame!.querySelector("#fl-turn-3")!;
    expect(latest().querySelector(".fl-loading")!.textContent).toBe("Loading commands…");
    expect(latest().querySelectorAll(".fl-reply:not(.call)")).toHaveLength(0); // none of its replies yet
    const earlier = turnsDrawn(before).slice(0, 3);
    page.draw({ data: head(ts) });
    expect(latest().querySelector(".fl-loading")).toBeNull();
    // its steps with its commands among them, as they came -- but the call it runs, said under the turn as it works
    // (its row among them once it has run): three, all shown (none folded behind a + for one step alone)
    const steps = [...latest().querySelectorAll("[id^=fl-r-3-], [id^=fl-cmd-3-]")].map((n) => n.id);
    expect(steps).toEqual(["fl-r-3-0", "fl-cmd-3-0", "fl-r-3-1"]);
    expect(latest().querySelector(".fl-more")).toBeNull();
    expect(latest().querySelector(".fl-working .now")!.textContent).toBe("Running:cat /home/u/notes.txt");
    expect(latest().textContent).toContain("the notes are read.");
    expect(turnsDrawn(page.frame!.querySelector(".fl-talk")).slice(0, 3)).toEqual(earlier);
  });

  it("keeps visible replies when a live turn's first command is still loading", () => {
    useShown.setState({ on: { ...EVERY, commands: true } });
    const ts = session();
    const called = ts[3];
    const before = [...ts.slice(0, 3), { ...called, calls: 0, last: null }];
    const { page } = testPage(before, {
      data: null,
      streaming: true,
      view: chatView(before, { current: now(before, "working") }),
    });
    const node = page.draw()!;
    const reply = node.querySelector("#fl-turn-3 details.main");
    expect(reply).not.toBeNull();

    page.draw({ view: chatView(ts, { current: now(ts, "working") }) });
    expect(node.querySelector("#fl-turn-3 details.main")).toBe(reply);
    expect(node.textContent).not.toContain("Loading commands…");
    page.draw({ data: head(ts) });
    expect(node.querySelector("#fl-turn-3 details.main")).toBe(reply);
  });

  it("keeps the completed turn's commands while the next turn becomes latest", () => {
    useShown.setState({ on: { ...EVERY, commands: true } });
    const ts = session();
    const { page } = testPage(ts, { data: head(ts), streaming: true, view: chatView(ts) });
    const node = page.draw()!;
    const reply = node.querySelector("#fl-turn-3 details.main");
    const command = node.querySelector("#fl-cmd-3-1");
    expect(reply).not.toBeNull();
    expect(command).not.toBeNull();

    const next = [...ts, turn(4, { replies: [] })];
    page.draw({ data: { ...head(next), commands: [] }, view: chatView(next, { current: now(next, "working") }) });
    expect(node.querySelector("#fl-turn-3 details.main")).toBe(reply);
    expect(node.querySelector("#fl-cmd-3-1")).toBe(command);
    expect(node.textContent).not.toContain("Loading commands…");
  });

  it("keeps the home of the files fetched, for the next conversation drawn before its own", async () => {
    expect(knownHome()).toBe("");
    const fake = fakeLighthouse();
    backendAnswers(fake, { files: () => ({ turns: [], turn: 0, files: [], commands: [], home: "/home/v" }) });
    const { loadFiles } = await import("./files");
    await loadFiles({ gatherer: "g", channel: "c", turn: null, row: null, cwd: "" });
    expect(knownHome()).toBe("/home/v");
  });
});
