// agents.watch_events (agents/pane/views.ts's `eventItems`) woken by the platform's real hub (overview/hub.ts): its
// agent's page read again only for a change that names that agent -- or names none, or no group -- and at each
// KEEPALIVE besides. A page holds its agent's own rows alone (the agent layer's `events` reads one channel): what others
// wrote to it among them -- another actor's message delivered to it, an app's notice given to it (both a user message
// of its channel: as the agent layer stores them), the calls of a subagent of its own harness (recorded under its own
// session) -- and its reads and withdrawals. Each is rung as the agent layer rings it (knowledge/feed.py: a write's own
// properties' channel; a read logged, the context side's, "llm"; a withdrawal its call's, none named).
import assert from "node:assert/strict";
import os from "node:os";
import { describe, it } from "node:test";
import { Pane } from "../src/agents/pane/pane.ts";
import { Hub } from "../src/overview/hub.ts";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import type { CallContext, Streamed } from "../src/interfaces/dispatch.ts";
import type { HomeWatch } from "../src/interfaces/overview.ts";

type Row = Record<string, unknown>;

/** An agent service of a few agents' events: `events` a page of one channel's rows after `after` (and its reads
 * after `reads_after`), each read of it counted by channel. */
function service() {
  const rows: Row[] = [];
  const reads: Row[] = [];
  const asked = new Map<string, number>();
  const add = (channel: string, type: string, text = "") => {
    rows.push({ row: rows.length + 1, agent: channel, type, text });
  };
  const events = (a: Row): Row => {
    const channel = String(a.agent);
    asked.set(channel, (asked.get(channel) ?? 0) + 1);
    const after = Number(a.after ?? 0);
    const mine = rows.filter((r) => r.agent === channel && (r.row as number) > after);
    const newest = rows.length;
    const readsAfter = a.reads_after === null || a.reads_after === undefined ? null : Number(a.reads_after);
    const theirs = readsAfter === null ? [] : reads.filter((r) => r.agent === channel && (r.id as number) > readsAfter);
    return {
      events: mine,
      first: after + 1,
      next: newest,
      more: false,
      newest,
      remade: false,
      withdrawn: [],
      reads: theirs,
      reads_next: theirs.length ? (theirs[theirs.length - 1].id as number) : (readsAfter ?? 0),
      reads_more: false,
    };
  };
  return { rows, reads, asked, add, events };
}

function partsOf(hub: Hub, s: ReturnType<typeof service>, keepalive = 15): AgentsParts {
  return {
    saved: () => ({}),
    agents: {
      call: async (op: string, args: Row = {}) => {
        if (op === "events") return s.events(args);
        if (op === "session") return { gatherer: "g" };
        throw new Error(`no ${op} here`);
      },
      feed: async () => {
        throw new Error("no feed");
      },
    },
    home: {
      read: async () => ({}),
      watch: (g: string | null, c: string | null) => hub.watch(g, c),
      drop: (w: HomeWatch) => hub.drop(w),
      timing: { keepalive, coalesce: 0 },
    },
    coordinator: async () => ({ session_id: "coord" }),
    attached: () => [],
    instance: (b: Row) => ({ title: "", data: {}, name: "", folder: null, ...b }),
    apps: {
      sendAgent: async () => undefined,
      startAgent: async () => "new",
      messenger: { send: async () => undefined },
    },
    uploads: os.tmpdir(),
    now: () => 1000,
    say: () => undefined,
  } as unknown as AgentsParts;
}

function ctx(signal: AbortSignal): CallContext {
  return {
    who: { name: "chat", manifest: { name: "chat", label: "chat", capabilities: { chat: true } }, firstParty: true },
    instance: null,
    seat: "s",
    panel: null,
    signal,
  } as unknown as CallContext;
}

const tick = (ms = 30) => new Promise((ok) => setTimeout(ok, ms));
/** `p`, waited for 30 s at most: a watch's item that never comes fails the test, naming `what` -- not a file held till
 * the run's own limit (one run, under load, sat 9 min here with nothing to say which wait it was in). */
async function within<T>(p: Promise<T>, what: string): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>(
    (_, no) => (timer = setTimeout(() => no(new Error(`pane_events: no ${what} in 30 s`)), 30_000)),
  );
  try {
    return await Promise.race([p, late]);
  } finally {
    clearTimeout(timer);
  }
}

async function follow(parts: AgentsParts, channel: string) {
  const ac = new AbortController();
  const answers = new Pane(parts).answers();
  const s = (await answers["agents.watch_events"](ctx(ac.signal), { channel, reads_after: 0 })) as Streamed;
  const it = s.items[Symbol.asyncIterator]();
  const first = (await within(it.next(), "first page")).value as { page: Row };
  return {
    first,
    next: () => it.next() as Promise<IteratorResult<{ page: Row }>>,
    stop: () => {
      ac.abort();
      s.cancel?.();
    },
  };
}

describe("agents.watch_events, woken by the hub", () => {
  it("reads its agent's page again for a change naming it -- whoever wrote it -- not another agent's", async () => {
    const hub = new Hub();
    const s = service();
    s.add("a", "user_message", "Hello.");
    const f = await follow(partsOf(hub, s), "a");
    assert.equal(f.first.page.events instanceof Array && (f.first.page.events as Row[]).length, 1);
    const readsOf = (c: string) => s.asked.get(c) ?? 0;
    let pending = f.next();
    await tick(); // (its watch starts woken -- a change before its first page not lost -- so it reads once more first)
    // [what, the change, read again, a page sent (it brings rows or reads)]
    const changes: [string, () => void, boolean, boolean][] = [
      // another agent's events: nothing of `a`'s to read
      ["another agent's event", () => (s.add("b", "agent_message", "b's"), hub.ring("g", "b", "events")), false, false],
      ["a read logged for another agent", () => hub.ring("g", "b", "llm"), false, false],
      // what others wrote to `a`, as the agent layer stores and rings it: a's channel
      [
        "a message another agent sent it",
        () => (s.add("a", "user_message", "Message from agent b"), hub.ring("g", "a", "events")),
        true,
        true,
      ],
      [
        "an app's notice given to it",
        () => (s.add("a", "user_message", "(From the executor: background command)"), hub.ring("g", "a", "events")),
        true,
        true,
      ],
      [
        "a call of a subagent of its harness",
        () => (s.add("a", "model_call"), hub.ring("g", "a", "events")),
        true,
        true,
      ],
      ["its own reply", () => (s.add("a", "agent_message", "Hi."), hub.ring("g", "a", "events")), true, true],
      [
        "a read logged for it (the context side's)",
        () => (s.reads.push({ id: 1, agent: "a", row: 2 }), hub.ring("g", "a", "llm")),
        true,
        true,
      ],
      // naming no agent (a withdrawal's call names none), or no group (followed again after a loss): every agent's
      ["a change of the group naming no agent", () => hub.ring("g", null, "events"), true, false],
      ["a change of no group", () => hub.ring(null), true, false],
    ];
    for (const [what, change, concerned, sent] of changes) {
      const before = readsOf("a");
      change();
      await tick();
      assert.equal(readsOf("a") - before, concerned ? 1 : 0, `${what}: ${concerned ? "read again" : "not read"}`);
      if (sent) {
        const got = await within(pending, `page after "${what}"`);
        assert.ok(!got.done, what);
        pending = f.next();
      }
    }
    f.stop();
    await within(pending, "end of the watch, stopped");
  });

  it("reads its agent's page again at each KEEPALIVE, no change rung: a ring lost", async () => {
    const hub = new Hub();
    const s = service();
    s.add("a", "user_message", "Hello.");
    const f = await follow(partsOf(hub, s, 0.05), "a");
    const before = s.asked.get("a") ?? 0;
    s.add("a", "agent_message", "written, its ring lost");
    const got = await within(f.next(), "page at the KEEPALIVE");
    assert.ok((s.asked.get("a") ?? 0) > before);
    assert.deepEqual(
      (got.value.page.events as Row[]).map((r) => r.text),
      ["written, its ring lost"],
    );
    f.stop();
  });
});

describe("agents.live_reply", () => {
  it("forwards the scoped preview feed and cancels it without reading history", async () => {
    const hub = new Hub();
    const serviceFixture = service();
    const parts = partsOf(hub, serviceFixture);
    const preview = { live_reply: { part: "answer:0", text: "In progress" } };
    let cancelled = false;
    parts.agents.feed = async (op, args) => {
      assert.equal(op, "live_replies");
      assert.deepEqual(args, { agent: "a", group: "g" });
      return {
        async *[Symbol.asyncIterator]() {
          yield preview;
        },
        cancel: () => (cancelled = true),
      };
    };
    const s = (await new Pane(parts).answers()["agents.live_reply"](ctx(new AbortController().signal), {
      channel: "a",
    })) as Streamed;
    try {
      assert.deepEqual(await s.items[Symbol.asyncIterator]().next(), { done: false, value: preview });
      assert.equal(serviceFixture.asked.size, 0);
    } finally {
      s.cancel?.();
    }
    assert.equal(cancelled, true);
  });
});
