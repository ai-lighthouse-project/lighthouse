// The agents/ tests' fakes (agents.test.ts, agents_pane_calls.test.ts): an agent layer's error as connections/services/
// throws one, a home watch woken by hand, the parts an agents/ call is given (the agent layer's calls answered by the
// test's own functions), and a call's context.
import os from "node:os";
import type { AgentsParts } from "../src/interfaces/agents.ts";
import type { Bound, CallContext } from "../src/interfaces/dispatch.ts";
import type { HomeWatch } from "../src/interfaces/overview.ts";

export type Row = Record<string, unknown>;

/** An agent layer's error, as connections/services/ throws one (RpcError's shape). */
export function refused(kind: string, message: string, details: Row = {}): Error {
  return Object.assign(new Error(message), { name: "RpcError", kind, details });
}

/** A watch the test wakes by hand: what changed it says once taken. */
export class FakeWatch implements HomeWatch {
  woken = true;
  homeChanged = true;
  agentChanged = true;
  private waiting: (() => void)[] = [];
  wait(ms: number): Promise<boolean> {
    if (this.woken) return Promise.resolve(true);
    return new Promise((ok) => {
      const t = setTimeout(() => ok(false), ms);
      this.waiting.push(() => {
        clearTimeout(t);
        ok(true);
      });
    });
  }
  take(): [boolean, boolean, Set<number>] {
    const got: [boolean, boolean, Set<number>] = [this.homeChanged, this.agentChanged, new Set()];
    this.woken = this.homeChanged = this.agentChanged = false;
    return got;
  }
  wake(): void {
    this.woken = true;
    for (const go of this.waiting.splice(0)) go();
  }
  ring(home: boolean, agent: boolean): void {
    this.homeChanged ||= home;
    this.agentChanged ||= agent;
    this.wake();
  }
}

export function parts(
  o: { calls?: Record<string, (a: Row) => unknown>; home?: () => Row; cached?: () => Row; uploads?: string } = {},
) {
  const watches: FakeWatch[] = [];
  const said: string[] = [];
  const asked: [string, Row][] = [];
  const p: AgentsParts = {
    saved: () => ({}),
    agents: {
      call: async (op, args = {}) => {
        asked.push([op, args]);
        const fn = o.calls?.[op];
        if (!fn) throw refused("not_found", `no ${op} here`);
        return fn(args);
      },
      feed: async () => {
        throw new Error("no feed");
      },
    },
    home: {
      read: async () => (o.home ? o.home() : {}),
      cached: () => o.cached?.() ?? null,
      watch: () => {
        const w = new FakeWatch();
        watches.push(w);
        return w;
      },
      drop: () => undefined,
      timing: { keepalive: 15, coalesce: 0 },
    },
    coordinator: async () => ({ session_id: "coord" }),
    attached: () => ["c-attached"],
    instance: (b) => ({ title: "", data: {}, name: "", folder: null, ...b }),
    apps: {
      sendAgent: async () => undefined,
      startAgent: async () => "new",
      messenger: { send: async () => undefined },
    },
    uploads: o.uploads ?? os.tmpdir(),
    now: () => 1000,
    say: (line) => void said.push(line),
  };
  return { p, watches, said, asked };
}

export function ctx(
  instance: Bound | null = null,
  caps: Row = { chat: true },
  firstParty = true,
  name = "chat",
): CallContext {
  return {
    who: { name, manifest: { name, label: name, capabilities: caps }, firstParty, instanced: true, serves: null },
    instance,
    seat: "s",
    panel: null,
    signal: new AbortController().signal,
  };
}
