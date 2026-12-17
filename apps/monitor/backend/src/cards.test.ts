// The Monitor's cards (cards.ts; the platform's monitor.py until step 15): an actor's latest turn made small -- what it
// was asked, what it is doing now, its newest calls, what it said last, how many files it worked on of each kind, cut
// in code points as Python cut them -- read for several actors at once, each in its place; and the route, its panel's
// request, through @lighthouse/app's fake Lighthouse with the system tier's agents answered from a log of the test's own.
// (The same cards of recorded turns, through @lighthouse/turns' driver: tests/test_app_monitor.py.)
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { FakeLighthouse } from "@lighthouse/app/testing";
import { kept, setup } from "./backend.ts";
import { AT_ONCE, card, cards, MAX_ACTORS, SAID_CHARS, wanted, type Turns } from "./cards.ts";

type Obj = Record<string, unknown>;
const FOLDER = path.resolve(import.meta.dirname, "..", ".."); // apps/monitor: its app.toml
process.env.LIGHTHOUSE_FIRST_PARTY_APPS = path.dirname(FOLDER); // (the system tier's: an app that comes with Lighthouse)

/** A turn's files and commands as Chats.files answers them: the latest turn `last`, of `count`. */
function files(last: Obj, o: { count?: number; files?: Obj[]; commands?: Obj[] } = {}): Obj {
  return {
    turns: [{ n: 0, at: 1, text: "first", replies: [], more: [] }, last],
    turn: 1,
    files: o.files || [],
    commands: o.commands || [],
    home: "/home/u",
    turns_from: 0,
    turns_count: o.count ?? 2,
  };
}

describe("an agent's card", () => {
  it("is its latest turn made small", () => {
    const got = card(
      files(
        {
          n: 1,
          at: 1800000123.5,
          text: "make g return 3",
          more: [],
          now: { kind: "call", text: "Run the tests again" },
          work: { doing: "test" },
          replies: [
            { kind: "text", text: "Read it, then edit." },
            { kind: "call", text: "Read a.py" },
            { kind: "text", text: "A test fails; fixing it." },
            { kind: "call", text: "Grep def g" },
          ],
        },
        {
          files: [
            { path: "/w/a.py", kinds: ["read", "edit"] },
            { path: "/tmp/x/scratch.txt", kinds: ["write"], temporary: true }, // (not counted)
            { path: "/w/b.py", kinds: ["search"] }, // (a search's hit: not counted)
          ],
          commands: [
            { text: "Read a.py" },
            { text: "Edit a.py" },
            { text: "Note it" },
            { text: "Run the tests", error: "exit 1" },
            { text: "Grep def g", running: false },
            { text: "Run the tests again", running: true },
          ],
        },
      ),
    );
    assert.deepEqual(got, {
      turns: 2,
      at: 1800000123.5,
      asked: "make g return 3",
      more: 0,
      said: "A test fails; fixing it.", // the last it said in this turn
      now: { kind: "call", text: "Run the tests again" },
      work: { doing: "test" },
      steps: [
        // its newest, oldest first
        { text: "Note it", running: false, error: false },
        { text: "Run the tests", running: false, error: true },
        { text: "Grep def g", running: false, error: false },
        { text: "Run the tests again", running: true, error: false },
      ],
      calls: 6,
      files: { read: 1, edit: 1 },
    });
    assert.deepEqual(Object.keys(got), [
      "turns",
      "at",
      "asked",
      "more",
      "said",
      "now",
      "work",
      "steps",
      "calls",
      "files",
    ]);
  });

  it("cuts what it said and was asked in code points, its spaces at the cut left out", () => {
    const long = "Hi! " + "😀 word ".repeat(200);
    const got = card(files({ n: 1, at: 2, text: long, replies: [{ kind: "text", text: long }], now: null }));
    const cut = [...long].slice(0, SAID_CHARS).join("").trimEnd() + "…";
    assert.equal(got.said, cut);
    assert.equal(got.asked, cut);
    assert.equal(got.now, null);
    assert.equal(got.work, null); // (none: null, as monitor.py's t.get("work"))
    assert.deepEqual([got.steps, got.calls, got.files], [[], 0, {}]);
  });

  it("says nothing yet before its first message, what it is thinking, and how many more it was told", () => {
    assert.deepEqual(card({ turns: [], files: [], commands: [] }), { turns: 0 });
    assert.deepEqual(card({ error: "gone" }), { error: "gone" });
    const got = card(
      files({ n: 1, at: 3, text: "go", replies: [], now: { kind: "thinking" }, more: [{ text: "and this" }] }, {}),
    );
    assert.deepEqual([got.now, got.more, got.said], [{ kind: "thinking" }, 1, null]);
    const none = files({ n: 1, at: 3, text: "go", replies: [] });
    delete none.turns_count;
    assert.equal(card(none).turns, 2); // (no count named: the turns given)
  });
});

describe("several agents' cards", () => {
  const turns = (fn: (agent: string) => Obj | Promise<Obj>): Turns & { asked: string[]; most: number } => {
    let reading = 0;
    const t = {
      asked: [] as string[],
      most: 0,
      async files(agent: string, group: string, turn: number | null, cwd: string) {
        t.asked.push(`${group}/${agent}@${cwd}:${turn}`);
        t.most = Math.max(t.most, ++reading);
        await new Promise((r) => setTimeout(r, 2));
        reading--;
        return fn(agent);
      },
    };
    return t;
  };

  it("reads each, in their order, each named; one that fails is its own card's error", async () => {
    const t = turns((agent) => {
      if (agent === "bad") throw new TypeError("no such page");
      return agent === "nobody"
        ? { turns: [], files: [], commands: [] }
        : files({ n: 1, at: 1, text: agent, replies: [] });
    });
    const got = await cards(t, [
      ["g", "c1", "/w"],
      ["g", "bad", ""],
      ["h", "nobody", ""],
    ]);
    assert.deepEqual(
      got.map((c) => [c.gatherer, c.channel, c.asked ?? c.turns ?? c.error]),
      [
        ["g", "c1", "c1"],
        ["g", "bad", "TypeError: no such page"],
        ["h", "nobody", 0],
      ],
    );
    assert.deepEqual(Object.keys(got[0]).slice(0, 3), ["gatherer", "channel", "turns"]);
    assert.deepEqual(t.asked, ["g/c1@/w:null", "g/bad@:null", "h/nobody@:null"]);
  });

  it("reads MAX_ACTORS at most, AT_ONCE at a time", async () => {
    const t = turns(() => ({ turns: [], files: [], commands: [] }));
    const many = Array.from({ length: MAX_ACTORS + 5 }, (_, i) => ["g", `c${i}`, ""] as [string, string, string]);
    const got = await cards(t, many);
    assert.equal(got.length, MAX_ACTORS);
    assert.deepEqual(
      got.map((c) => c.channel),
      many.slice(0, MAX_ACTORS).map((m) => m[1]),
    );
    assert.equal(t.most, AT_ONCE);
  });

  it("names its agents as [[group, channel, cwd?], ...], or is refused", () => {
    assert.deepEqual(
      wanted([
        ["g", "c1"],
        ["g", "c2", null],
        ["g", "c3", "/w"],
      ]),
      [
        ["g", "c1", ""],
        ["g", "c2", ""],
        ["g", "c3", "/w"],
      ],
    );
    for (const bad of [null, [["g"]], [["", "c"]], [["g", 3]], [["g", "c", 4]], [["g", "c", "/w", "x"]], ["g"]])
      assert.throws(
        () => wanted(bad),
        (e: Error & { kind?: string }) => e.kind === "invalid" && e.message === "actors: [[group, channel, cwd?], ...]",
      );
  });
});

describe("the Monitor's backend", () => {
  let tmp: string, home: string, data: string;
  const started: FakeLighthouse[] = [];
  const NOW = { agent: "c1", group: "g", status: "idle", code: "idle", turn_over: true, running: false };
  const page = { events: [], first: 1, next: 0, more: false, newest: 0, remade: false, withdrawn: [], reads: [] };
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "monitor-cards-"));
    home = path.join(tmp, "home");
    data = path.join(home, "lighthouse", "apps", "monitor", "data");
    fs.mkdirSync(home);
  });
  afterEach(async () => {
    await kept?.close();
    for (const fake of started.splice(0)) await fake.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  const start = async () => {
    const fake = await FakeLighthouse.start((g) => setup(g, { warm: false }), { folder: FOLDER, home, data });
    started.push(fake);
    const answers = fake.platform.answers;
    answers["agents.events"] = () => ({ ...page, reads_next: 0, reads_more: false });
    answers["agents.event_body"] = () => ({ value: null });
    answers["agents.watch_events"] = () => ({ page: { ...page, reads_next: 0, reads_more: false } });
    answers["agents.now"] = () => ({ now: NOW });
    return fake;
  };

  it("answers its panel's request for cards, an agent with nothing yet its {turns: 0}", async () => {
    const fake = await start();
    const [status, got] = await fake.json(null, "POST", "cards", {
      actors: [
        ["g", "c1"],
        ["g", "c2", "/w"],
      ],
    });
    assert.equal(status, 200, JSON.stringify(got));
    assert.deepEqual(got, {
      actors: [
        { gatherer: "g", channel: "c1", turns: 0 },
        { gatherer: "g", channel: "c2", turns: 0 },
      ],
    });
    const [bad, said] = await fake.json(null, "POST", "cards", { actors: [["g"]] });
    assert.equal(bad, 400);
    assert.deepEqual(said, { error: "invalid", message: "actors: [[group, channel, cwd?], ...]" });
  });
});
