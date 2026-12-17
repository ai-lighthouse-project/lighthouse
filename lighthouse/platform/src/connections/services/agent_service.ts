// THE LINK to the agent service (DESIGN.md, step 15, section 2: connections/services/ the only part that talks to the
// layers below): AgentAPI over the home's run/lighthouse.sock -- utils/rpc's frames, agent_api.json's calls (the generated
// client, agent_api_client.gen.ts, over utils/rpc's client.ts) -- with the Python platform's client's rules
// (lighthouse/agents/service/client.py's SocketAgentAPI), case by case:
//
//   open()            connected: the agent service's socket waited for (START_WAIT: the supervisor starts it, never
//                     this), its hello said -- as "platform", naming the services it answers (`answer`) -- then
//                     `attach`ed (READY_WAIT: once what was called back while none was connected is told); `serve_at`
//                     told again where it was told. Mismatch: it speaks another version of agent_api.
//   call(op, args)    over the connection now, waited for (CONNECT_WAIT) while it is made again; a read (READS) asked
//                     again on the next connection where the one it was asked on ends first (ASKED_AGAIN at most) --
//                     a call that changes something is never asked twice: it may have been done -- but one refused
//                     "unavailable" (the agent service stopping gracefully: never begun), asked of the next one once
//                     its connection has ended (37.3a); its `signal` aborted,
//                     cancelled there (utils/rpc's cancel: its request `stopped()`, which ends an actors_wait)
//   rings(since)      the agent service's changes, across connections: each after the version it said it was at as it
//                     was attached -- after one change of everything at that version, on every connection but the
//                     first, where only when `since` is not that version (null: from now on, whatever it is)
//   tell(op, args)    an op answered by nothing (the gateway's `listed`), while connected: dropped while not -- but
//                     one told with a key keeps its latest by that key (KEPT_TELLS at most), told again on each
//                     connection as it is attached, as `serve_at` is: the agent service keeps `listed` in its memory
//                     alone, so one started again (an update's `restart --agents`) would never hear of a tool server's
//                     listing made before it -- and a run that kept going across it would wait for its tools for good
//   answer(service, calls)   what the agent service calls back (`<service>.<call>`): each call of the service (the
//                     contract's `callbacks`) answered by the part that registered it -- one not here yet answers so
//   leave()           (37.3a) the platform stopping: a call not yet begun refused, never begun, not waited on
//   close()           its connection ended, not the agent service
//   AGENT_CALLS       the calls an agent makes (11.0: the contract's ops with `for_agents`, made as it), as the
//                     contract defines them, with its named types: read here for agents/' tools (actor_tools.ts), so
//                     that a call added to the contract is an agent's tool with no change to the platform
//
// A connection that ends while it is open is made again, in the background (RETRY between tries; 2 s after a
// mismatch), said on stderr as the Python platform says it.
import { RpcClient, RpcError } from "../../../../utils/rpc/client.ts";
import type { AgentCall, AgentCallParam, AgentCallsDefined } from "../../interfaces/agents.ts";
import type { AgentCalls, CallbackAnswer, Callbacks, Feed } from "../../interfaces/services.ts";
import type { Home } from "../../shared/home_folder.ts";
import CONTRACT from "../../../../agents/protocols/agent_api.json" with { type: "json" };
import { INTERFACE, VERSION } from "./agent_service_client.gen.ts";

/** how long the agent service has to listen (the supervisor's to start) */
export const START_WAIT = 60_000;
/** how many keyed tells are kept to be told again (`tell`): the oldest let go of past it */
export const KEPT_TELLS = 10_000;
/** how long a call waits for the agent service to be connected again, before it is refused */
export const CONNECT_WAIT = 30_000;
/** how long the agent service may take to tell what it queued while none was connected */
export const READY_WAIT = 120_000;
/** between tries to connect */
export const RETRY = 200;
/** how many times a read is asked again so */
export const ASKED_AGAIN = 3;
/** "1": the agent service stops when its last platform does (the tests' scratch homes) */
export const STOPS_WITH_PLATFORM = "LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM";
/** The calls that only read, asked again on the next connection when the one they were asked on ends before they are
 * answered -- the agent service restarted under them (client.py's READS, the same). */
export const READS: ReadonlySet<string> = new Set([
  "agents", "state", "agent_now", "detail", "harnesses", "models", "output", "output_after", "events",
  "event_body", "turn_files", "turn_file", "event", "transcript", "read", "group_events", "tasks", "find", "picked_events", "image",
  "app_events", "config", "whoami", "home_records",
  "session", "sessions", "scopes", "covering", "merge_plan", "move_plan",
  "agent_history", "event_parts", "job", "read_by_kind", "stored_events", "group_names",
  "has_calls", "runs_under", "writers", "home_agents", "listening", "snapshot",
  "start_options", "actors_list", "actors_coordinators", "actors_show", "actors_who", "actors_apps",
  "actors_reach", "actors_find", "run_of",
]); // prettier-ignore

/** The calls back each service of the contract answers (agent_api.json's `callbacks`). */
export const SERVICES: Readonly<Record<string, readonly string[]>> = Object.fromEntries(
  Object.entries(
    (
      CONTRACT as {
        callbacks: Record<string, { ops: Record<string, unknown> }>;
      }
    ).callbacks,
  ).map(([s, d]) => [s, Object.keys(d.ops)]),
);

/** A contract's calls an agent makes (11.0: those with `for_agents`, made by the platform as that agent), each as
 * AgentCall has it -- what a model is told of it its `for_agents` -- and its named types. */
export function agentCalls(contract: {
  ops: Record<string, { doc?: string; for_agents?: string; params?: AgentCallParam[]; callers?: string[] }>;
  types?: Record<string, Record<string, unknown>>;
}): AgentCallsDefined {
  const calls: AgentCall[] = Object.entries(contract.ops)
    .filter(([, op]) => Boolean(op.for_agents))
    .map(([name, op]) => ({
      name,
      about: (op.for_agents || op.doc || name).trim(),
      params: (op.params ?? []).map((p) => ({ ...p })),
    }));
  return { calls, types: contract.types ?? {} };
}

/** The calls an agent may make itself, as agent_api.json defines them (module doc). */
export const AGENT_CALLS: AgentCallsDefined = agentCalls(CONTRACT as Parameters<typeof agentCalls>[0]);

export interface Ring {
  v: number;
  [key: string]: unknown;
}

/** A refusal of the agent layer's: its kind, as the Python's AgentAPIError has it. */
export class Refused extends RpcError {
  constructor(message: string, kind = "refused") {
    super(kind, message);
    this.name = "Refused";
  }
}

const sleep = (ms: number) => new Promise((ok) => setTimeout(ok, ms));
/** (37.3a) A call refused as the platform stops, never begun at the agent service (`leave`). */
const notBegun = (op: string) =>
  new RpcError("unavailable", `${op}: not done -- Lighthouse is restarting. Call it again in a few seconds.`);

export interface AgentServiceOptions {
  home: Home;
  /** how long the agent service has to listen at first (START_WAIT) */
  startWait?: number;
  connectWait?: number;
  retry?: number;
  /** what it says of itself (stderr, by default) */
  say?: (line: string) => void;
}

export class AgentService implements AgentCalls, Callbacks {
  readonly o: AgentServiceOptions;
  /** each connection's `attach` answer */
  private attached = new WeakMap<RpcClient, Record<string, unknown>>();
  private services = new Map<string, Record<string, CallbackAnswer>>();
  private client: RpcClient | null = null;
  private waiters: (() => void)[] = [];
  private ended = false;
  private reconnecting = false;
  private why = "not connected yet";
  private servedAt: string | null = null;
  /** the latest of each op told with a key, by op and key: told again on each connection (`tell`) */
  private readonly told = new Map<string, { op: string; args: Record<string, unknown>; key: string }>();
  /** (37.3a) the platform stopping (`leave`): a call not yet begun refused, not waited on */
  private leaving = false;
  private gone: () => void = () => undefined;
  private readonly going = new Promise<void>((ok) => (this.gone = ok));
  private asClient = false;
  /** connections made so far (the first is 1) */
  connections = 0;

  constructor(o: AgentServiceOptions) {
    this.o = o;
  }

  private say(line: string): void {
    (this.o.say ?? ((l: string) => process.stderr.write(`${l}\n`)))(line);
  }

  // -- the calls back

  /** `service`'s calls back answered by `calls` (each call of it this part answers); before `open()`: the hello names
   * the services it answers. */
  answer(service: string, calls: Record<string, CallbackAnswer>): void {
    if (!(service in SERVICES)) throw new Error(`no such service to answer: ${service}`);
    this.services.set(service, {
      ...(this.services.get(service) ?? {}),
      ...calls,
    });
  }

  private handlers(): Record<string, (args: Record<string, unknown>) => unknown> {
    const out: Record<string, (args: Record<string, unknown>) => unknown> = {};
    for (const [service, answers] of this.services)
      for (const call of SERVICES[service]) {
        const fn = answers[call];
        out[`${service}.${call}`] = async (args) => {
          if (!fn) throw new RpcError("error", `${service}.${call}: nothing answers it here`);
          try {
            const got = await fn(args);
            return got === undefined ? null : got;
          } catch (err) {
            if (err instanceof RpcError) throw err;
            const kind = (err as { kind?: unknown })?.kind;
            throw new RpcError(typeof kind === "string" ? kind : "error", (err as Error)?.message ?? String(err));
          }
        };
      }
    return out;
  }

  // -- the connection

  /** Connected, attached (module doc). */
  async open(): Promise<void> {
    const client = await this.reach(this.o.startWait ?? START_WAIT);
    this.set(client);
  }

  /** Connected as a client of the agent service, not as the application: its hello names no service, so it is called
   * back for nothing -- a platform that runs on the home meanwhile is called back as before (`lighthouse --out`, a page
   * written with its data inside it, asks the agent service this way). */
  async openClient(): Promise<void> {
    this.asClient = true;
    await this.open();
  }

  private set(client: RpcClient): void {
    this.client = client;
    this.connections += 1;
    const waiters = this.waiters;
    this.waiters = [];
    for (const w of waiters) w();
    void client.ended().then((why) => this.lost(client, why));
  }

  /** The agent service's socket, connected and attached: waited for `wait` ms. */
  private async reach(wait: number): Promise<RpcClient> {
    const path = this.o.home.agentSocket;
    const end = Date.now() + wait;
    for (;;) {
      if (this.ended) throw new Refused("this platform's connection to the agent layer is closed");
      const client = new RpcClient(path, {
        interface: INTERFACE,
        version: VERSION,
        caller: "platform",
        hello: {
          side: "application",
          home: this.o.home.folder,
          pid: process.pid,
          services: this.asClient ? [] : [...this.services.keys()].sort(),
        },
        handlers: this.asClient ? {} : this.handlers(),
        timeoutMs: 24 * 3600_000,
        connectMs: 50,
        reconnect: false,
      });
      try {
        await client.connect();
      } catch (err) {
        client.close();
        if (err instanceof RpcError && err.kind === "mismatch") throw new Refused(refusal(err.message), "mismatch");
        if (Date.now() > end)
          throw new Refused(
            `the agent service for ${this.o.home.folder} did not listen in ${Math.round(wait / 1000)}s ` +
              `(${(err as Error).message})`,
          );
        await sleep(this.o.retry ?? RETRY);
        continue;
      }
      try {
        const attached = (await client.call("attach", {}, { timeoutMs: READY_WAIT })) as Record<string, unknown>;
        this.attached.set(client, attached ?? {});
        if (this.servedAt) await client.call("serve_at", { url: this.servedAt });
        for (const t of this.told.values()) void client.tell(t.op, t.args, { key: t.key }).catch(() => undefined);
      } catch (err) {
        client.close();
        if (err instanceof RpcError && err.kind === "timeout")
          throw new Refused(
            `the agent layer's agent service for ${this.o.home.folder} did not say it was ready: ${err.message}`,
          );
        if (err instanceof RpcError && err.kind === "lost") {
          if (Date.now() > end) throw new Refused(err.message);
          await sleep(this.o.retry ?? RETRY);
          continue;
        }
        throw err;
      }
      return client;
    }
  }

  /** A connection ended: made again, in the background, unless this one was ended (module doc). */
  private lost(client: RpcClient, why: string): void {
    if (client !== this.client || this.ended) return;
    this.why = why;
    if (this.reconnecting) return;
    this.reconnecting = true;
    this.say(`platform: the agent layer's agent service went away (${why}): connecting again`);
    void this.reconnect();
  }

  private async reconnect(): Promise<void> {
    let said = "";
    while (!this.ended) {
      let client: RpcClient;
      try {
        client = await this.reach(START_WAIT);
      } catch (err) {
        const text = (err as Error).message;
        if (text !== said) {
          said = text;
          this.say(`platform: not connected to the agent layer's agent service yet: ${text}`);
        }
        this.why = text;
        await sleep(err instanceof RpcError && err.kind === "mismatch" ? 2000 : (this.o.retry ?? RETRY));
        continue;
      }
      if (this.ended) {
        client.close();
        return;
      }
      this.reconnecting = false;
      this.set(client);
      this.say(`platform: connected to the agent layer's agent service again (pid ${String(client.server.pid)})`);
      return;
    }
  }

  /** The connection now, waited for (CONNECT_WAIT) while it is made again. Refused: none. */
  private async connected(): Promise<RpcClient> {
    const end = Date.now() + (this.o.connectWait ?? CONNECT_WAIT);
    for (;;) {
      if (this.ended) throw new Refused("this platform's connection to the agent layer is closed");
      const c = this.client;
      if (c && c.isConnected) return c;
      if (this.leaving) throw notBegun("the call"); // (37.3a: the platform stopping -- not waited on)
      const left = end - Date.now();
      if (left <= 0)
        throw new Refused(`the agent layer's agent service for ${this.o.home.folder} is not reachable (${this.why})`);
      await new Promise<void>((ok) => {
        const timer = setTimeout(ok, Math.min(left, 1000));
        this.waiters.push(() => {
          clearTimeout(timer);
          ok();
        });
      });
    }
  }

  /** What the agent service said of itself as this connection was attached. */
  attachedNow(): Record<string, unknown> {
    return (this.client && this.attached.get(this.client)) || {};
  }

  /** The agent service's hello on the connection now. */
  server(): Record<string, unknown> {
    return this.client?.server ?? {};
  }

  // -- AgentAPI's calls

  /** `op` asked of the agent service: its answer, or a Feed (module doc). */
  async call(
    op: string,
    args: Record<string, unknown> = {},
    options: { timeoutMs?: number; signal?: AbortSignal } = {},
  ): Promise<unknown> {
    for (let again = ASKED_AGAIN; ; again--) {
      const client = await this.connected();
      try {
        return await client.call(op, args, {
          timeoutMs: options.timeoutMs ?? 24 * 3600_000,
          ...(options.signal ? { signal: options.signal } : {}),
        });
      } catch (err) {
        if (err instanceof RpcError && err.kind === "lost" && again > 0 && READS.has(op) && !this.ended) continue;
        if (err instanceof RpcError && err.kind === "unavailable" && again > 0 && !this.ended) {
          // (37.3a) the agent service stopping (rpc's graceful stop): refused unread -- never begun, a send or a read
          // alike -- so asked again of the next one, once this connection has ended (CONNECT_WAIT at most)
          if (this.leaving) throw notBegun(op);
          await Promise.race([client.ended(), sleep(CONNECT_WAIT), this.going]);
          if (this.leaving) throw notBegun(op); // (the platform stopping meanwhile: never begun, said so)
          continue;
        }
        throw err;
      }
    }
  }

  async feed(op: string, args: Record<string, unknown> = {}): Promise<Feed> {
    const got = await this.call(op, args);
    if (!got || typeof got !== "object" || !(Symbol.asyncIterator in got))
      throw new RpcError("invalid", `${op} answered no feed`);
    return got as Feed;
  }

  /** `op` told the agent service (answered by nothing: the gateway's `listed`), while connected: dropped while not
   * (client.py's `_tell`). */
  tell(op: string, args: Record<string, unknown> = {}, options: { key?: string } = {}): void {
    if (options.key !== undefined) {
      const kept = `${op}\u0000${options.key}`;
      this.told.delete(kept); // (its latest last: the oldest first let go of)
      this.told.set(kept, { op, args, key: options.key });
      if (this.told.size > KEPT_TELLS) this.told.delete(this.told.keys().next().value as string);
    }
    const c = this.client;
    if (!c || !c.isConnected || this.ended) return;
    void c.tell(op, args, options).catch(() => undefined);
  }

  /** Where agents' `lighthouse actors` reach the platform: told now, and again on each connection. */
  async serveAt(url: string): Promise<void> {
    this.servedAt = url;
    await this.call("serve_at", { url });
  }

  /** The agent service's changes, across connections (module doc). */
  async *rings(since: number | null = null): AsyncGenerator<Ring> {
    let first = true;
    while (!this.ended) {
      let client: RpcClient;
      try {
        client = await this.connected();
      } catch {
        if (this.ended || this.leaving) return; // (the platform stopping: `connected` refuses at once -- never again)
        continue; // still away: wait again
      }
      const at = Number(this.attached.get(client)?.version ?? 0) || 0;
      if (!first || (since !== null && since !== at)) yield { v: at };
      first = false;
      let feed: Feed | null = null;
      try {
        feed = (await client.call("rings", { since: at })) as Feed;
        for await (const item of feed) yield item as Ring;
      } catch {
        // (the connection ended: its next)
      } finally {
        feed?.cancel();
      }
      if (this.ended) return;
      await client.ended(); // its end: the agent service going, then connected again
    }
  }

  /** Its connection ended, and its feeds; the agent service goes on. */
  /** (37.3a) The platform stopping (main.ts's stop, before its agents' calls are drained): a call not yet begun at the
   * agent service -- waiting for it to be connected again, or refused `unavailable` by one stopping -- refused now,
   * never begun ("not done"), rather than waited on past the platform's own end: so an agent's call is answered or
   * not done, never begun with no answer. A call already asked is answered as ever. */
  leave(): void {
    this.leaving = true;
    this.gone();
    for (const w of this.waiters.splice(0)) w();
  }

  close(): void {
    if (this.ended) return;
    this.ended = true;
    const c = this.client;
    this.client = null;
    for (const w of this.waiters.splice(0)) w();
    c?.close();
  }
}

/** Why the agent service and this platform refuse each other (rpc's words), and how to go on. */
export function refusal(said: string): string {
  return (
    `${said}. Start the agent service again on the same code (lighthouse restart --agents --web, under the supervisor: ` +
    `its agents go on)`
  );
}
