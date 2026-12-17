// Chat's backend's first read of a session as its harness starts (step 36's bare carry, agent.ts's #bare): a view whose
// first read came before the session's first message draws each turn as it comes -- one kept so before, read back,
// too -- and one whose turns begin at a message it read draws a turn come later as before. Given @lighthouse/app's fake
// Lighthouse, an agent's log of the test's own (views.fixture.ts), as chat.test.ts.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { NotFound } from "@lighthouse/app";
import { FakeLighthouse } from "@lighthouse/app/testing";
import { chats, setup } from "./backend.ts";
import type { PageAsk } from "@lighthouse/turns/types";
import { AgentView } from "@lighthouse/turns/agent";
import type { Page, Source } from "@lighthouse/turns/types";
import { AGENT, Log, NOW, T, viewsOf } from "./views.fixture.ts";

const FOLDER = path.resolve(import.meta.dirname, "..", ".."); // apps/chat: its app.toml
process.env.LIGHTHOUSE_FIRST_PARTY_APPS = path.dirname(FOLDER); // (the system tier's: an app that comes with Lighthouse)
describe("Chat's backend's first read as a session starts", () => {
  let tmp: string, home: string, data: string, log: Log;
  const started: FakeLighthouse[] = [];
  const start = async (source?: string) => {
    const fake = await FakeLighthouse.start((g) => setup(g, { chats: { saveMs: 10 } }), { folder: FOLDER, home, data });
    started.push(fake);
    const answers = fake.platform.answers;
    answers["agents.events"] = (a: PageAsk) => ({ ...log.page(a), source });
    answers["agents.event_body"] = () => ({ value: null });
    answers["agents.turn_counts"] = (a: { starts?: number[]; end?: number }) => log.counts(a);
    answers["agents.watch_events"] = (a: PageAsk) => ({ page: { ...log.page(a), source } });
    answers["agents.now"] = () => ({ now: NOW });
    return fake;
  };
  const view = async (fake: FakeLighthouse) => {
    const [status, got] = await fake.json(null, "GET", `chat/${AGENT}`, undefined, { query: { group: "g" } });
    assert.equal(status, 200, JSON.stringify(got));
    return got as Record<string, unknown> & { turns: Record<string, unknown>[] };
  };
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "chat-first-read-"));
    home = path.join(tmp, "home");
    data = path.join(home, "lighthouse", "apps", "chat", "data");
    fs.mkdirSync(home);
    log = new Log();
    log.user("Hello.");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Hi." }]);
    log.add("model_call", [], { payload: { kind: "turn", harness: "claude" } });
    log.user("List the files.");
    log.add("tool_call", [
      {
        kind: "call",
        id: "t1",
        name: "Bash",
        input: { command: "ls" },
        view: { shape: "shell", command: "ls" },
        label: "ls",
        doing: "read",
      },
    ]);
    log.add("tool_output", [{ kind: "result", id: "t1", error: false, text: "a\nb" }]);
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Two files." }]);
    log.reads.push({ id: 1, at: T + 1, row: 1 }, { id: 2, at: T + 4, row: 4 });
  });
  afterEach(async () => {
    await chats?.close();
    for (const fake of started.splice(0)) await fake.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("expands one indexed turn independently of intervening turns, also after restart", async () => {
    for (let n = 0; n < 155; n++) {
      log.user("Q" + n);
      log.add("agent_message", [{ kind: "text", role: "assistant", text: "A" + n }]);
    }
    let fake = await start();
    await view(fake);
    const read = async () => {
      const [status, result] = await fake.json(null, "GET", `chat/${AGENT}`, undefined, {
        query: { group: "g", from: "1", to: "2" },
      });
      assert.equal(status, 200, JSON.stringify(result));
      return (result as { turns: { replies: { text: string }[] }[] }).turns[0];
    };
    const summary = async () => {
      const [status, page] = await fake.json(null, "GET", `chat/${AGENT}`, undefined, {
        query: { group: "g", from: "1", to: "2", summaries: "1" },
      });
      assert.equal(status, 200);
      const [head] = (page as { turns: { bare: boolean; calls: number; replied: boolean; replies: unknown[] }[] })
        .turns;
      assert.deepEqual(Object.keys(head).sort(), [
        "at",
        "bare",
        "calls",
        "kind",
        "n",
        "replied",
        "replies",
        "row_id",
        "text",
      ]);
      assert.deepEqual([head.bare, head.calls, head.replied, head.replies], [true, 1, true, []]);
    };
    await summary();
    const before = log.asked.length;
    const at = performance.now();
    const turn = await read();
    console.log("157 turns, first expansion ms", Math.round(performance.now() - at));
    assert.deepEqual(
      turn.replies.map((r) => r.text),
      ["Two files."],
    );
    const bounds = log.asked.slice(before).filter((a) => a.before != null && !a.types);
    assert.deepEqual(
      bounds.map((a) => [a.after, a.before]),
      [[3, 8]],
    );
    await chats!.close();
    fake = await start();
    const restarted = log.asked.length;
    assert.deepEqual(await read(), turn);
    await summary();
    assert.ok(!log.asked.slice(restarted).some((a) => a.before != null && !a.types));
  });

  it("reprojects an expanded turn after a withdrawal or late stop while retaining it across plain tail appends", async () => {
    log = new Log();
    log.user("First");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Saved answer" }]);
    const given = log.given("Withdraw this note");
    log.user("Second");
    let withdrawn: Page["withdrawn"] = [];
    const source: Source = {
      events: async (ask) => ({ ...log.page(ask), source: "same", withdrawn }),
      body: async () => null,
    };
    const v = new AgentView(AGENT);
    await v.drawn(source);
    const ask = { at: T + 100, now: null, from: 0, to: 1 };
    const compare = async () => {
      assert.ok(await v.readIndexed(source, 0));
      const replay = new AgentView(AGENT);
      await replay.readAll(source);
      const actual = v.view(ask);
      assert.deepEqual(actual.turns, replay.view(ask).turns);
      return actual.turns as { replies: unknown[]; stopped: unknown }[];
    };
    assert.match(JSON.stringify(await compare()), /Withdraw this note/);
    const firstRevision = v.historyRevision;
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Later answer" }]);
    await v.catchUp(source);
    assert.equal(v.historyRevision, firstRevision);
    const reads = log.asked.length;
    assert.ok(await v.readIndexed(source, 0));
    assert.equal(log.asked.length, reads);
    withdrawn = [{ row: given.row, read: null, at: T + 6 }];
    await v.catchUp(source);
    assert.notEqual(v.historyRevision, firstRevision);
    assert.doesNotMatch(JSON.stringify(await compare()), /Withdraw this note/);
    const afterWithdrawal = v.historyRevision;
    log.add("turn_stopped", [], { payload: { at: T + 3.5, how: "error", error: "Historical stop" } });
    await v.catchUp(source);
    assert.notEqual(v.historyRevision, afterWithdrawal);
    assert.match(JSON.stringify((await compare())[0].stopped), /Historical stop/);
  });

  it("checks membership before serving an open or saved view after the agent moves", async () => {
    let fake = await start("same-log");
    assert.equal((await view(fake)).turns_count, 2);
    const refuseScope = () => {
      const read = fake.platform.answers["agents.events"] as (a: PageAsk) => unknown;
      fake.platform.answers["agents.events"] = (a: PageAsk & { group: string }) => {
        if (a.group === "g") throw new NotFound("The agent moved");
        return read(a);
      };
    };
    const first = async (group: string) => {
      const response = await fake.request(null, "GET", `chat/${AGENT}/watch`, { query: { group } });
      const items = (response.items as AsyncIterable<unknown>)[Symbol.asyncIterator]();
      try {
        return await viewsOf<{ error?: boolean; turns_count?: number }>(items)();
      } finally {
        await items.return?.(undefined);
      }
    };
    refuseScope();
    assert.deepEqual(await first("g"), { error: true });
    await chats!.close();
    await fake.close();
    started.length = 0;

    fake = await start("same-log");
    refuseScope();
    assert.deepEqual(await first("g"), { error: true });
    assert.equal((await first("new-group")).turns_count, 2);
  });

  it("discards a snapshot when the source changes at the same high-water row", async () => {
    let fake = await start("first-source");
    assert.equal((await view(fake)).turns_count, 2);
    await chats!.close();
    await fake.close();
    started.length = 0;
    log = new Log();
    log.user("Only this conversation");
    for (let i = 0; i < 6; ++i) log.add("model_call");
    fake = await start("replacement");
    const got = await view(fake);
    assert.deepEqual(
      got.turns.map((t) => t.text),
      ["Only this conversation"],
    );
    assert.equal(got.source, "replacement");
  });

  it("draws a turn come after a first read whose turns begin at a message it read, as before (step 36)", async () => {
    const fake = await start();
    const s = await fake.request(null, "GET", `chat/${AGENT}/watch`, { query: { group: "g" } });
    const items = (s.items as AsyncIterable<unknown>)[Symbol.asyncIterator]();
    type View = {
      turns_count: number;
      turns: { n: number; text: string; replies: { text: string }[]; calls: number }[];
    };
    const next = viewsOf<View>(items);
    const shape = (v: View) => v.turns.map((t) => [t.n, t.text, t.replies.map((r) => r.text), t.calls]);
    const first = await next();
    assert.deepEqual(shape(first), [
      [0, "Hello.", [], 0], // (held by its message alone: step 36's (B))
      [1, "List the files.", ["Two files."], 1],
    ]);
    log.add("file_touched");
    log.user("And the third?");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Three." }]);
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 7, skip: ["file_touched"] }) });
    let got = await next();
    while (got.turns_count < 3) got = await next();
    assert.deepEqual(shape(got), [
      [0, "Hello.", [], 0],
      [1, "List the files.", ["Two files."], 1],
      [2, "And the third?", ["Three."], 0],
    ]);
    await items.return?.(undefined);
  });

  it("draws the turns of a view kept with a carry before the session's first message, read back, with no read again", async () => {
    // what a first read before the session's first message kept before: a bare carry of no turn, at the row after its
    // cursor -- no event's -- that held every later turn back
    log = new Log();
    log.add("session_made", [], { payload: { harness: "claude" } });
    let fake = await start();
    assert.equal((await view(fake)).turns_count, 0);
    await chats!.close();
    await fake.close();
    started.length = 0;
    const kept = path.join(data, "chats", "g", `${AGENT}.json`);
    const o = JSON.parse(fs.readFileSync(kept, "utf8"));
    const none = { heads: [], wentOn: [], ats: [], inOrder: true, agents: {}, spawned: {}, skills: {}, used: [] };
    o.carry = { row: o.next + 1, ...none, asked: [], leftOut: [], bare: true };
    fs.writeFileSync(kept, JSON.stringify(o));
    log.add("file_touched");
    log.user("Hello.");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Hi." }]);
    log.asked.length = 0;
    fake = await start();
    const got = await view(fake);
    assert.deepEqual(
      got.turns.map((t) => [t.text, (t.replies as { text: string }[]).map((r) => r.text)]),
      [["Hello.", ["Hi."]]],
    );
    assert.equal(log.asked[0].after, 1); // read on from its cursor: no first read again
    assert.equal(log.asked[0].types, undefined);
  });

  it("draws the turns of a session its first read came before any message of (a new agent's Chat opened at once)", async () => {
    // a new actor: its Chat opened as its harness starts, the session's events records alone, no message stored yet
    log = new Log();
    log.add("session_made", [], { payload: { harness: "claude" } });
    const fake = await start();
    const s = await fake.request(null, "GET", `chat/${AGENT}/watch`, { query: { group: "g" } });
    const items = (s.items as AsyncIterable<unknown>)[Symbol.asyncIterator]();
    type View = { turns_count: number; turns: { text: string; replies: { text: string }[] }[]; waiting: unknown[] };
    const next = viewsOf<View>(items);
    const first = await next();
    assert.equal(first.turns_count, 0);
    // its first message stored and answered, then a second: each a turn of its own, never left unread as none
    // (rows are the database's: other channels' between this one's, so its next event is no row it knows yet)
    log.add("file_touched");
    log.user("Hello.");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Hi." }]);
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 1, skip: ["file_touched"] }) });
    let got = await next();
    while (got.turns_count < 1) got = await next();
    assert.deepEqual(
      got.turns.map((t) => [t.text, t.replies.map((r) => r.text)]),
      [["Hello.", ["Hi."]]],
    );
    log.user("And now?");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Now." }]);
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 4, skip: ["file_touched"] }) });
    got = await next();
    while (got.turns_count < 2) got = await next();
    assert.deepEqual(
      got.turns.map((t) => [t.text, t.replies.map((r) => r.text)]),
      [
        ["Hello.", ["Hi."]],
        ["And now?", ["Now."]],
      ],
    );
    await items.return?.(undefined);
  });
});
