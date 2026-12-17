// Chat's data: the views the stream sends, kept by actor; a turn's files fetched once (Chat's backend's
// `chat/<agent>/files`, through the page's `lighthouse`, played by a fake), and the latest turn's again only when a view says the turns moved on -- one fetch at a
// time, one more after it for all that asked meanwhile.
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import { failure } from "@lighthouse/protocol";
import { beforeEach, describe, expect, it } from "vitest";
import { backendAnswers, currentOf, fakeLighthouse, turnOf } from "../core/api/testing";
import { KEPT_ACTORS, stampOf, turnsOf, useChatData, viewOf, viewOrNone, viewSeq } from "./data";
import { fetchFileList, filesClient, filesSeq, keptFiles, loadFiles, wantLine, wantWhole, type FilesOf } from "./files";
import type { ChatView, FilesData, Turn } from "./types";

const turn = (n: number, over: Partial<Turn> = {}): Turn =>
  turnOf(n, { text: `t${n}`, row_id: 10 * n, end: n, ...over });
const view = (turns: Turn[]): ChatView => ({
  turns,
  opening: null,
  current: currentOf({ state: "done", turn: turns.length - 1 }),
  waiting: [],
  taken_back: null,
  version: [],
});
const files = (turns: Turn[]): FilesData => ({ turns, turn: turns.length - 1, files: [], commands: [], home: "/h" });

let served: Turn[], fetched: Record<string, unknown>[], hold: (() => void)[], fake: FakeLighthouse;

beforeEach(() => {
  filesClient.clear();
  served = [turn(0)];
  fetched = [];
  hold = [];
  fake = fakeLighthouse();
  answerFiles(async (args: Record<string, unknown>) => {
    fetched.push(args);
    const now = files(served);
    await new Promise<void>((done) => hold.push(done));
    return now;
  });
});

/** Chat's backend's `chat/<agent>/files` answered by `fn` of {channel, ...its query}, or with `value`. */
function answerFiles(fn: unknown): void {
  backendAnswers(fake, {
    files: (channel, query) => (typeof fn === "function" ? (fn as (a: unknown) => unknown)({ channel, ...query }) : fn),
  });
}

/** Every fetch under way answered, and what followed them. */
async function answer() {
  for (let i = 0; i < 5; i++) {
    for (const done of hold.splice(0)) done();
    await new Promise((r) => setTimeout(r, 0));
  }
}

let actors = 0;
const latest = (): FilesOf => ({ gatherer: "g", channel: `c${++actors}`, turn: null, cwd: "/w" });

describe("the views", () => {
  it("keeps each agent's latest view, and which it is", () => {
    const take = useChatData.getState().take;
    take("g\0a", view([turn(0)]));
    const first = viewSeq("g\0a");
    take("g\0a", view([turn(0), turn(1)]));
    expect(viewOf("g\0a")?.turns).toHaveLength(2);
    expect(viewSeq("g\0a")).toBeGreaterThan(first);
    expect(viewSeq("g\0none")).toBe(0);
  });

  it("keeps the agents shown lately, the one shown last last", () => {
    const take = useChatData.getState().take;
    for (let i = 0; i <= KEPT_ACTORS; i++) take(`g\0k${i}`, view([]));
    expect(viewOf("g\0k0")).toBeNull();
    expect(useChatData.getState().views.size).toBe(KEPT_ACTORS);
    expect([...useChatData.getState().views.keys()].pop()).toBe(`g\0k${KEPT_ACTORS}`);
  });

  it("takes a view the server could not make as none", () => {
    expect(viewOrNone({ error: "locked" })).toBeNull();
    expect(viewOrNone(view([]))).not.toBeNull();
  });

  it("has the turns from the view, or before one came from the files", () => {
    expect(turnsOf("g\0nobody", files([turn(0), turn(1)]))).toHaveLength(2);
    useChatData.getState().take("g\0v", view([turn(0)]));
    expect(turnsOf("g\0v", files([turn(0), turn(1)]))).toHaveLength(1);
  });

  it("stamps turns by how far the latest has got", () => {
    expect(stampOf([])).toBe("0");
    expect(stampOf([turn(0)])).toBe(stampOf([turn(0)]));
    expect(stampOf([turn(0)])).not.toBe(stampOf([turn(0, { end: 7 })]));
    expect(stampOf([turn(0)])).not.toBe(stampOf([turn(0, { calls: 1 })]));
    expect(stampOf([turn(0)])).not.toBe(stampOf([turn(0), turn(1)]));
  });
});

describe("a turn's files", () => {
  it("fetches them once, then has them as kept", async () => {
    const f = latest();
    const got = loadFiles(f);
    await answer();
    expect((await got).turns).toHaveLength(1);
    expect(fetched).toHaveLength(1);
    expect(fetched[0]).toEqual({ channel: f.channel, group: "g", cwd: "/w", part: "head" });
    await loadFiles(f);
    await loadFiles(f, { stamp: stampOf([turn(0)]) }); // the view as the files: nothing moved on
    expect(fetched).toHaveLength(1);
    expect(keptFiles(f)?.turns).toHaveLength(1);
  });

  it("asks for the turns too only where the agent's view has not come: its view has them (step 36's 2b)", async () => {
    answerFiles(async (args: Record<string, unknown>) => {
      fetched.push(args);
      const d = files(served);
      return args.turns === "0" || args.turns === 0
        ? { turn: d.turn, files: [], commands: [], home: "/h", turns_count: served.length }
        : d;
    });
    const f = latest();
    expect((await loadFiles(f)).turns).toHaveLength(1); // (no view yet: with them)
    expect(fetched[0]).toEqual({ channel: f.channel, group: "g", cwd: "/w", part: "head" });
    const g = latest();
    useChatData.getState().take(`g\0${g.channel}`, view([turn(0)]));
    const got = await loadFiles(g, { stamp: stampOf([turn(0)]) });
    expect(fetched[1]).toEqual({ channel: g.channel, group: "g", cwd: "/w", part: "head", turns: 0 });
    expect([got.turns, got.turns_count, got.turn]).toEqual([[], 1, 0]);
    // current as of the view's turns they were fetched with: not fetched again till the view moves on
    await loadFiles(g, { stamp: stampOf([turn(0)]) });
    expect(fetched).toHaveLength(2);
    served = [turn(0), turn(1)];
    await loadFiles(g, { stamp: stampOf(served) });
    expect(fetched).toHaveLength(3);
  });

  it("fetches the latest turn's again once a view says the turns moved on, and only then", async () => {
    const f = latest();
    loadFiles(f);
    await answer();
    served = [turn(0), turn(1)];
    const moved = stampOf(served);
    const again = loadFiles(f, { stamp: moved });
    await answer();
    expect((await again).turns).toHaveLength(2);
    await loadFiles(f, { stamp: moved });
    expect(fetched).toHaveLength(2);
  });

  it("fetches the latest turn's again for a view come while they were fetched only if they are not of its turns", async () => {
    const f = latest();
    const first = loadFiles(f); // (no view yet: the turns fetched with them)
    const asView = loadFiles(f, { stamp: stampOf(served) }); // its view come meanwhile: the same turns
    await answer();
    expect(await asView).toBe(await first);
    expect(fetched).toHaveLength(1);
    const g = latest();
    loadFiles(g);
    await new Promise((r) => setTimeout(r, 0)); // (the call made, of turn 0 alone: the fake answers it a moment later)
    served = [turn(0), turn(1)]; // a view of turns on from those being fetched: fetched again, once they come
    const moved = loadFiles(g, { stamp: stampOf(served) });
    await answer();
    expect((await moved).turns).toHaveLength(2);
    expect(fetched).toHaveLength(3);
  });

  it("fetches an earlier turn's once, by its row", async () => {
    const f: FilesOf = { ...latest(), turn: 0, row: 0 };
    loadFiles(f);
    await answer();
    await loadFiles(f, { stamp: "anything" });
    expect(fetched).toEqual([{ channel: f.channel, group: "g", turn: 0, cwd: "/w", part: "head" }]);
    loadFiles({ ...f, row: 99 }); // another turn at that index now
    await answer();
    expect(fetched).toHaveLength(2);
  });

  it("fetches each time when asked fresh (the page not streaming)", async () => {
    const f = latest();
    loadFiles(f);
    await answer();
    loadFiles(f, { fresh: true });
    await answer();
    expect(fetched).toHaveLength(2);
  });

  it("fetches one at a time, and once more after it for all that asked meanwhile", async () => {
    const f = latest();
    const first = loadFiles(f, { fresh: true });
    const a = loadFiles(f, { fresh: true }),
      b = loadFiles(f, { fresh: true });
    await new Promise((r) => setTimeout(r, 0)); // (the call made: the fake answers it a moment later)
    expect(fetched).toHaveLength(1);
    served = [turn(0), turn(1)];
    await answer();
    expect((await first).turns).toHaveLength(1);
    expect((await a).turns).toHaveLength(2);
    expect(await b).toBe(await a);
    expect(fetched).toHaveLength(2);
  });

  it("numbers the data, the same for the same data fetched again", async () => {
    const f = latest();
    const one = loadFiles(f);
    await answer();
    const two = loadFiles(f, { fresh: true });
    await answer();
    expect(filesSeq(await two)).toBe(filesSeq(await one)); // unchanged: the object kept
    served = [turn(0, { calls: 2 })];
    const three = loadFiles(f, { fresh: true });
    await answer();
    expect(filesSeq(await three)).not.toBe(filesSeq(await one));
    expect(filesSeq(null)).toBe(0);
  });

  it("says no database as no turns, and fails on another error", async () => {
    answerFiles({ error: "no database for gatherer 'g'" });
    expect((await loadFiles(latest())).turns).toEqual([]);
    answerFiles({ error: "database is locked" });
    await expect(loadFiles(latest())).rejects.toThrow("database is locked");
    answerFiles(() => {
      throw failure("refused", "no such agent");
    });
    await expect(loadFiles(latest())).rejects.toThrow("no such agent");
  });
});

describe("a turn's commands, as Chat draws them", () => {
  /** A command as the agent layer's head, lines and one give it: its kind alone, its line, or whole. */
  const kind = (i: number) => ({ have: "kind", shape: i % 2 ? "read" : "shell" });
  const line = (i: number) => ({
    have: "line",
    text: `c${i}`,
    error: false,
    running: false,
    call: { name: "Bash", view: { shape: "shell" } },
  });
  const whole = (i: number) => ({
    text: `c${i}`,
    error: false,
    running: false,
    call: { name: "Bash", view: { shape: "shell", command: `c${i}` }, input: {} },
    output: `out ${i}`,
    files: [],
  });
  let asked: Record<string, unknown>[];
  beforeEach(() => {
    asked = [];
    answerFiles((a: Record<string, unknown>) => {
      asked.push(a);
      if (a.part === "head")
        return {
          ...files(served),
          files: undefined,
          commands: [kind(0), kind(1), kind(2), whole(3), whole(4)],
          count: 5,
        };
      if (a.part === "lines") {
        const first = Number(a.first),
          last = Number(a.last);
        return { turn: 0, first, count: 5, commands: [...Array(last - first).keys()].map((k) => line(first + k)) };
      }
      if (a.part === "one") return { turn: 0, index: Number(a.index), count: 5, command: whole(Number(a.index)) };
      if (a.part === "files")
        return {
          turn: 0,
          count: 5,
          files: [{ path: "/w/a.py", kinds: ["read"], git: [], created: false, changed: null, sources: [] }],
        };
      return null;
    });
  });

  it("has the latest whole and those before by their kind, its kind its call's shape", async () => {
    const d = await loadFiles(latest());
    expect(d.commands.map((c) => c.have ?? "whole")).toEqual(["kind", "kind", "kind", "whole", "whole"]);
    expect((d.commands[1].call as { view: { shape: string } }).view.shape).toBe("read");
    expect(d.files).toBeUndefined(); // (the files: fetched as the panel wants them)
    expect(asked.map((a) => a.part)).toEqual(["head"]);
  });

  it("fetches the lines of those drawn at the same moment as one run, and keeps them as the head comes again", async () => {
    const f = latest();
    await loadFiles(f);
    wantLine(f, 1);
    wantLine(f, 0);
    wantLine(f, 1); // (asked for already)
    await new Promise((r) => setTimeout(r, 10));
    expect(asked.filter((a) => a.part === "lines").map((a) => [a.first, a.last])).toEqual([[0, 2]]);
    expect(keptFiles(f)!.commands.map((c) => c.have ?? "whole")).toEqual(["line", "line", "kind", "whole", "whole"]);
    await loadFiles(f, { fresh: true }); // the head again: what was fetched of the same turn kept
    expect(keptFiles(f)!.commands.map((c) => c.have ?? "whole")).toEqual(["line", "line", "kind", "whole", "whole"]);
  });

  it("updates a program's status and call count even when it has cached child details", async () => {
    const f = latest();
    const program = { id: "run-1", n: 0, text: "Check the terminal", error: false };
    let progress: { running?: boolean; of: number } = { running: true, of: 1 };
    let stamp = 1;
    answerFiles((a: Record<string, unknown>) => {
      const first = { ...line(0), program: { ...program, ...progress } };
      if (a.part === "lines") return { turn: 0, first: 0, commands: [first] };
      return {
        ...files([turn(0, { program_at: stamp })]),
        commands: [
          ...Array.from({ length: progress.of }, (_, n) => ({ ...kind(n), program: { ...first.program, n } })),
          line(progress.of),
          line(progress.of + 1),
        ],
      };
    });

    await loadFiles(f);
    wantLine(f, 0);
    await answer();
    expect(keptFiles(f)!.commands[0]).toMatchObject({ text: "c0", running: false, program: { running: true, of: 1 } });

    progress = { of: 3 };
    stamp++;
    const updated = await loadFiles(f, { stamp: stampOf([turn(0, { program_at: stamp })]) });
    expect(updated.commands[0]).toMatchObject({ text: "c0", running: false, program: { of: 3 } });
    expect(updated.commands[0].program?.running).toBeUndefined();
  });

  it("keeps a late whole response from restoring a finished program's running status", async () => {
    const f = latest();
    const program = { id: "run-1", n: 0, of: 1, text: "Check the terminal", error: false };
    let running = true;
    let wholeRequests = 0;
    answerFiles(async (a: Record<string, unknown>) => {
      const state = running ? { ...program, running: true } : program;
      if (a.part === "one") {
        const command = { ...whole(0), program: { ...state, output: running ? null : "Finished" } };
        if (++wholeRequests === 1) await new Promise<void>((done) => hold.push(done));
        return { turn: 0, index: 0, command };
      }
      return { ...files(served), commands: [{ ...line(0), program: state }] };
    });

    await loadFiles(f);
    const older = wantWhole(f, 0);
    await new Promise((r) => setTimeout(r, 0));
    expect(wholeRequests).toBe(1);

    running = false;
    await loadFiles(f, { fresh: true });
    await answer();
    await older;

    expect(wholeRequests).toBe(2);
    expect(keptFiles(f)!.commands[0].program).toMatchObject({ output: "Finished" });
    expect(keptFiles(f)!.commands[0].program?.running).toBeUndefined();
  });

  it("fetches a command whole as it is opened, once at a time", async () => {
    const f = latest();
    await loadFiles(f);
    await Promise.all([wantWhole(f, 2), wantWhole(f, 2)]);
    expect(asked.filter((a) => a.part === "one")).toHaveLength(1);
    expect(keptFiles(f)!.commands[2]).toMatchObject({ text: "c2", output: "out 2" });
    expect(keptFiles(f)!.commands[2].have).toBeUndefined();
  });

  it("fetches the files alone", async () => {
    expect((await fetchFileList(latest())).map((x) => x.path)).toEqual(["/w/a.py"]);
    expect(asked.map((a) => a.part)).toEqual(["files"]);
  });
});
