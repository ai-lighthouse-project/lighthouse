// Chat's backend's files of an agent's turn (chat/<agent>/files: keep.ts's `files`) and one file's lines (chat/<agent>/file:
// `fileLines`), as the agent layer reads them (AgentAPI's turn_files and turn_file, DESIGN.md "Step 36"): asked by the
// turn's rows -- the latest's, or one before it -- and sent as given; the turn's events never read here for them.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { FakeLighthouse } from "@lighthouse/app/testing";
import { chats, setup } from "./backend.ts";
import type { PageAsk } from "@lighthouse/turns/types";
import { AGENT, Log, NOW } from "./views.fixture.ts";

type Ask = Record<string, unknown>;
const FOLDER = path.resolve(import.meta.dirname, "..", ".."); // apps/chat: its app.toml
process.env.LIGHTHOUSE_FIRST_PARTY_APPS = path.dirname(FOLDER);
const CWD = "/w";
const LISTED = {
  files: [
    {
      path: `${CWD}/a.ts`,
      kinds: ["read"],
      git: [],
      created: false,
      changed: null,
      temporary: false,
      sources: [{ via: "Read", kinds: ["read"], kind: "read", error: false, changed: null }],
    },
  ],
  commands: [{ text: "Read a.ts", error: false, running: false, output: "one", files: [`${CWD}/a.ts`] }],
};
const WHOLE = [
  {
    via: "Read",
    kinds: ["read"],
    blocks: [{ t: "lines", start: 1, lines: ["one"], cut: 0 }],
    call: { name: "Read", input: { file_path: `${CWD}/a.ts` } },
  },
];

describe("Chat's backend's files of a turn, as the agent layer reads them", () => {
  let tmp: string, log: Log, asked: { op: string; a: Ask }[];
  const started: FakeLighthouse[] = [];
  /** A backend of its own data folder, its agent's events paged from `log`; the agent layer's reads of files noted. */
  const start = async (name: string) => {
    const home = path.join(tmp, name);
    fs.mkdirSync(home);
    const data = path.join(home, "lighthouse", "apps", "chat", "data");
    const fake = await FakeLighthouse.start((g) => setup(g, { chats: { saveMs: 10 } }), { folder: FOLDER, home, data });
    started.push(fake);
    const answers = fake.platform.answers;
    answers["agents.events"] = (a: PageAsk) => {
      asked.push({ op: "events", a: a as unknown as Ask });
      return log.page(a);
    };
    answers["agents.event_body"] = () => ({ value: null });
    answers["agents.watch_events"] = (a: PageAsk) => ({ page: log.page(a) });
    answers["agents.now"] = () => ({ now: NOW });
    answers["agents.turn_files"] = (a: Ask) => {
      asked.push({ op: "turn_files", a });
      if (a.part === "lines") return { commands: [{ have: "line", text: "Read a.ts" }], first: a.first, count: 1 };
      return { ...LISTED, count: 1 };
    };
    answers["agents.turn_file"] = (a: Ask) => {
      asked.push({ op: "turn_file", a });
      return { path: a.path, sources: a.path === `${CWD}/a.ts` ? WHOLE : null };
    };
    return fake;
  };
  const get = async (fake: FakeLighthouse, route: string, query: Record<string, string>) => {
    const [status, got] = await fake.json(null, "GET", `chat/${AGENT}/${route}`, undefined, {
      query: { group: "g", cwd: CWD, ...query },
    });
    assert.equal(status, 200, JSON.stringify(got));
    return got as Ask;
  };
  const of = (op: string) => asked.filter((x) => x.op === op).map((x) => x.a);
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "chat-files-"));
    log = new Log();
    asked = [];
  });
  afterEach(async () => {
    await chats?.close();
    for (const fake of started.splice(0)) await fake.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("asks for the latest turn's files by its rows, and sends them as the agent layer gives them", async () => {
    const first = log.user("Read a.").row;
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Read." }]);
    const latest = log.user("Read a again.").row;
    log.add("tool_call", [{ kind: "call", id: "t1", name: "Read", input: {} }]);
    log.add("tool_output", [{ kind: "result", id: "t1", error: false, text: "one" }]);
    const fake = await start("latest");
    const got = await get(fake, "files", {});
    assert.deepEqual([got.files, got.commands, got.turn], [LISTED.files, LISTED.commands, 1]);
    const [a] = of("turn_files");
    assert.equal(of("turn_files").length, 1);
    assert.deepEqual([a.start, a.next, a.floor, a.cwd, a.group], [latest, undefined, first, CWD, "g"]); // the turn so far
    assert.ok(of("events").every((e) => !("cwd" in e))); // (its events never read here for its files)
    const earlier = await get(fake, "files", { turn: "0" });
    assert.equal(earlier.turn, 0);
    const b = of("turn_files")[1];
    assert.deepEqual([b.start, b.next], [first, latest]); // an earlier turn: up to the next one's message
  });

  it("fetches one file's lines as it is asked for: the same turn, by its path", async () => {
    log.user("Read a.");
    const latest = log.user("Read a again.").row;
    log.add("tool_call", [{ kind: "call", id: "t1", name: "Read", input: {} }]);
    const fake = await start("lines");
    const got = await get(fake, "file", { path: `${CWD}/a.ts` });
    assert.deepEqual([got.path, got.turn, got.sources], [`${CWD}/a.ts`, 1, WHOLE]);
    const [a] = of("turn_file");
    assert.deepEqual([a.start, a.path, a.cwd], [latest, `${CWD}/a.ts`, CWD]);
    assert.equal((await get(fake, "file", { path: `${CWD}/none.ts` })).sources, null); // the turn touched no such file
  });
  it("asks for the part of them the panel draws or opens: the head with the turns, a part alone without them", async () => {
    log.user("Read a.");
    const fake = await start("parts");
    const head = await get(fake, "files", { part: "head" });
    assert.ok(Array.isArray(head.turns) && head.turn === 0 && head.count === 1);
    assert.equal(of("turn_files")[0].part, "head");
    // (step 36's 2b) a pane with its view's stream: the head without the turns, but how many
    const bare = await get(fake, "files", { part: "head", turns: "0" });
    assert.deepEqual(
      [bare.turns, bare.turns_from, bare.turns_count, bare.turn, bare.count],
      [undefined, undefined, 1, 0, 1],
    );
    const lines = await get(fake, "files", { part: "lines", first: "0", last: "1" });
    assert.deepEqual(lines, { turn: 0, commands: [{ have: "line", text: "Read a.ts" }], first: 0, count: 1 });
    assert.deepEqual([of("turn_files")[2].first, of("turn_files")[2].last], [0, 1]);
    assert.equal((await get(fake, "files", {})).files !== undefined, true); // (none named: all of them, as before)
    assert.equal(of("turn_files")[3].part, "all");
    const [status] = await fake.json(null, "GET", `chat/${AGENT}/files`, undefined, {
      query: { group: "g", cwd: CWD, part: "some" },
    });
    assert.equal(status, 400);
  });
});
