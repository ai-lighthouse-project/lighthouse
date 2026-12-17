// Chat's backend's view of an agent as it changes (`chat/<agent>/watch`: step 36's 3a): its first frame the view whole,
// then what changed since (@lighthouse/turns' patch.ts) -- each pane's stream its own, a pane asked again whole, said in the
// app's log. Given @lighthouse/app's fake Lighthouse, an agent's log of the test's own (views.fixture.ts).
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { FakeLighthouse } from "@lighthouse/app/testing";
import type { Page, PageAsk, Source } from "@lighthouse/turns/types";
import { AgentView } from "@lighthouse/turns/agent";
import { chats, setup } from "./backend.ts";
import { AGENT, frames, Log, NOW, viewsOf } from "./views.fixture.ts";

const FOLDER = path.resolve(import.meta.dirname, "..", ".."); // apps/chat: its app.toml
process.env.LIGHTHOUSE_FIRST_PARTY_APPS = path.dirname(FOLDER);

function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

describe("Chat's backend's view of an agent as it changes", () => {
  let tmp: string, log: Log;
  const started: FakeLighthouse[] = [];
  const start = async () => {
    const home = path.join(tmp, "home");
    fs.mkdirSync(home, { recursive: true });
    const fake = await FakeLighthouse.start((g) => setup(g, { chats: { saveMs: 10 } }), {
      folder: FOLDER,
      home,
      data: path.join(home, "lighthouse", "apps", "chat", "data"),
    });
    started.push(fake);
    const answers = fake.platform.answers;
    answers["agents.events"] = (a: PageAsk) => log.page(a);
    answers["agents.event_body"] = () => ({ value: null });
    answers["agents.turn_counts"] = (a: { starts?: number[]; end?: number }) => log.counts(a);
    answers["agents.watch_events"] = (a: PageAsk) => ({ page: log.page(a) });
    answers["agents.now"] = () => ({ now: NOW });
    return fake;
  };
  const watch = async (fake: FakeLighthouse, query: Record<string, string> = {}) => {
    const s = await fake.request(null, "GET", `chat/${AGENT}/watch`, { query: { group: "g", ...query } });
    return (s.items as AsyncIterable<unknown>)[Symbol.asyncIterator]();
  };
  type View = {
    turns_count: number;
    current: { state: string; turn: number };
    turns: { replies: unknown[]; bare?: boolean; replied?: boolean }[];
  };
  /** A pane's first view, and the one after it once its earlier turns held by their messages are counted (step 36's
   * (B): what each did, the agent layer's turn_counts, drawn as it comes) -- its frames as a pane takes them. */
  const counted = async (next: () => Promise<View>): Promise<View> => {
    let v = await next();
    while (v.turns.some((t) => t.bare && t.replied === undefined)) v = await next();
    return v;
  };
  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "chat-watch-"));
    log = new Log();
    log.user("Hello.");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Hi." }]);
    log.user("List the files.");
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Two files." }]);
  });
  afterEach(async () => {
    await chats?.close();
    for (const fake of started.splice(0)) await fake.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  for (const change of ["withdraw a skill", "withdraw an opening", "delay the watch count"] as const) {
    it(change + " after counting a historical turn", { timeout: 5000 }, async () => {
      log = new Log();
      log.user("First");
      const skill = log.add("context", [
        { kind: "note", said: { kind: "skill", detail: { name: "drawing", instructions: "Draw." } } },
      ]);
      const opening = log.user("Second");
      log.add("tool_call", [
        { kind: "call", name: "Bash", id: "run", input: { command: "ls" }, view: { shape: "shell", command: "ls" } },
      ]);
      // Keep turn 0 outside the automatic count window except in the delayed-watch case.
      for (let i = 0; i < (change === "delay the watch count" ? 1 : 25); i++) log.user("Tail " + i);
      const fake = await start();
      let withdrawn: Page["withdrawn"] = [];
      const page = (a: PageAsk) => ({ ...log.page(a), withdrawn });
      const source: Source = { events: async (a) => page(a), body: async () => null };
      fake.platform.answers["agents.events"] = page;
      let firstReads = 0;
      const waiting = deferred();
      const release = deferred();
      fake.platform.answers["agents.turn_counts"] = async (a: {
        starts: number[];
        end: number;
        left_out: number[];
      }) => {
        const got = log.counts(a);
        // A standalone skill note contributes one command unless the projection withdrew it.
        const i = a.starts.findIndex((row, k) => row <= skill.row && skill.row < (a.starts[k + 1] ?? a.end));
        if (i >= 0 && !a.left_out.includes(skill.row)) got.counts[i].calls++;
        if (a.starts.includes(1) && ++firstReads === 1 && change === "delay the watch count") {
          waiting.resolve();
          await release.promise;
        }
        return got;
      };
      const summary = async () => {
        const [status, result] = await fake.json(null, "GET", `chat/${AGENT}`, undefined, {
          query: { group: "g", from: "0", to: "1", summaries: "1" },
        });
        assert.equal(status, 200);
        return result as { history_revision: string; turns: { row_id: number; calls: number; replied: boolean }[] };
      };
      const replayCount = async () => {
        const v = new AgentView(AGENT);
        await v.readAll(source);
        return v.turns()[0].calls;
      };
      const items = await watch(fake);
      const next = viewsOf<{ history_revision: string; turns: { calls: number; replied?: boolean }[] }>(items);
      try {
        const first = await next();
        assert.equal(await replayCount(), 1);
        if (change === "delay the watch count") await waiting.promise;
        else assert.equal((await summary()).turns[0].calls, 1);
        const before = log.events.length;
        log.add("agent_message", [{ kind: "text", role: "assistant", text: "Still working" }]);
        fake.platform.shell.push("agents.watch_events", { page: page({ after: before }) });
        if (change !== "delay the watch count") {
          assert.equal((await summary()).history_revision, first.history_revision);
          assert.equal(firstReads, 1);
        }
        withdrawn = [{ row: (change === "withdraw an opening" ? opening : skill).row, read: null, at: null }];
        fake.platform.shell.push("agents.watch_events", { page: page({ after: log.events.length }) });
        let current = await next();
        while (current.history_revision === first.history_revision) current = await next();
        const expected = await replayCount();
        assert.equal(expected, change === "withdraw an opening" ? 2 : 0);
        if (change === "delay the watch count") {
          release.resolve();
          while (current.turns[0].replied === undefined) current = await next();
          assert.equal(current.turns[0].calls, expected);
        }
        const fresh = await summary();
        assert.equal(fresh.history_revision, current.history_revision);
        assert.equal(fresh.turns[0].calls, expected);
        assert.equal((await summary()).turns[0].calls, expected);
        assert.equal(firstReads, 2);
      } finally {
        release.resolve();
        await items.return?.(undefined);
      }
    });
  }

  it("opens history while the first status is still pending", { timeout: 4000 }, async () => {
    const fake = await start();
    let release!: (value: unknown) => void;
    fake.platform.answers["agents.now"] = () => new Promise((resolve) => (release = resolve));
    const items = await watch(fake);
    try {
      const next = viewsOf<View>(items);
      assert.equal((await counted(next)).turns_count, 2);
      release({ now: { ...NOW, status: "running", code: "running", turn_over: false } });
      assert.equal((await next()).current.state, "working");
    } finally {
      release?.({ now: NOW });
      await items.return?.(undefined);
    }
  });

  it("watches it change, as its events are stored and its status changes", async () => {
    const fake = await start();
    const items = await watch(fake);
    const next = viewsOf<View>(items);
    const first = await counted(next);
    assert.equal(first.turns_count, 2);
    log.user("And now?");
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 4, skip: ["file_touched"] }) });
    const second = await next();
    assert.deepEqual([second.turns_count, second.current.state], [3, "done"]);
    fake.platform.shell.push("agents.now", { now: { ...NOW, status: "running", code: "running", turn_over: false } });
    const third = await next();
    assert.deepEqual([third.current.state, third.current.turn], ["working", 2]);
    assert.deepEqual(
      frames.slice(-2).map((f) => Object.keys(f)),
      [["patch"], ["patch"]],
    ); // (what changed, after the first)
    await items.return?.(undefined);
  });

  it("sends each pane's stream its own frames: two panes of the same agent, each whole first, then its own patches", async () => {
    const fake = await start();
    const [a, b] = [await watch(fake), await watch(fake)];
    const [nextA, nextB] = [viewsOf<View>(a), viewsOf<View>(b)];
    const opened = frames.length;
    assert.deepEqual([(await counted(nextA)).turns_count, (await counted(nextB)).turns_count], [2, 2]);
    assert.ok(frames.slice(opened).filter((f) => "view" in f).length === 2); // (each pane's first whole)
    const sent = frames.length;
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "And a third." }]);
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 4, skip: ["file_touched"] }) });
    const [gotA, gotB] = [await nextA(), await nextB()];
    assert.deepEqual(gotA, gotB);
    assert.equal(gotA.turns[1].replies.length, 2);
    assert.deepEqual(
      frames.slice(sent).map((f) => Object.keys(f)[0]),
      ["patch", "patch"],
    );

    await a.return?.(undefined);
    await b.return?.(undefined);
  });

  it("relabels a message once the record of the prompt that fired it comes after it: the patch makes the view a whole one draws", async () => {
    const fake = await start();
    const items = await watch(fake);
    const next = viewsOf<View>(items);
    assert.equal((await counted(next)).turns_count, 2);
    const prompt = "Check the test log and report.";
    const asked = log.user(prompt); // (Claude Code sends a prompt it fired as the user's words)
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 4, skip: ["file_touched"] }) });
    const before = await next();
    const head = before.turns[2] as { text?: string };
    assert.deepEqual([before.turns_count, head.text], [3, prompt]); // the user's turn, till its record comes
    const sender = { from: "schedule", id: "e4bd6ede", name: null, text: prompt };
    log.add("delivered", [], { payload: { text: prompt, sender, at: asked.at } });
    fake.platform.shell.push("agents.watch_events", { page: log.page({ after: 5, skip: ["file_touched"] }) });
    const after = await next();
    assert.ok("patch" in frames[frames.length - 1]); // (what changed, not the view whole)
    assert.equal(after.turns_count, 2); // no turn of the user's: a row of the turn before
    const row = after.turns[1].replies.find((r) => (r as { kind: string }).kind === "received") as { sender: unknown };
    assert.deepEqual(row.sender, sender);
    const whole = viewsOf<View>(await watch(fake)); // another pane's: the view whole
    assert.deepEqual(after, await whole());
    await items.return?.(undefined);
  });

  it("draws a prompt the agent scheduled, stored with its record before the pane was opened, as its schedule's on a first read", async () => {
    const prompt = "Continue";
    const asked = log.user(prompt);
    const sender = { from: "schedule", id: null, name: null, text: prompt };
    log.add("delivered", [], { payload: { text: prompt, sender, at: asked.at } }); // (a first read's window keeps it)
    log.add("agent_message", [{ kind: "text", role: "assistant", text: "Done." }]);
    const fake = await start();
    const first = await viewsOf<View>(await watch(fake))();
    assert.equal(first.turns_count, 2);
    const row = first.turns[1].replies.find((r) => (r as { kind: string }).kind === "received") as { sender: unknown };
    assert.deepEqual(row.sender, sender);
  });

  it("says in its log a pane asked for the view whole again, and sends it whole", async () => {
    const said: string[] = [];
    const error = console.error;
    console.error = (...x: unknown[]) => void said.push(x.join(" "));
    try {
      const fake = await start();
      const s = await watch(fake, { again: "a patch on view 3, the view taken 2" });
      const first = ((await s.next()).value as [Record<string, unknown>])[0];
      assert.ok("view" in first && "seq" in first);
      assert.ok(
        said.some((x) => /c1's view sent whole again: its pane could not take a patch \(a patch on view 3/.test(x)),
      );
      await s.return?.(undefined);
    } finally {
      console.error = error;
    }
  });
});
