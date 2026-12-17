// What the object's handlers are built of, as lighthouse_app's parts.py has it: a panel's routes, the followers of
// events (`events.on`) -- each instance's keeping its place, subscribed again after its stream ends -- and (1.19) a job
// on an agent of the instance's own (`agents.job`).
import type { LighthouseStream } from "@lighthouse/protocol";
import type { Instance } from "./answers.ts";
import { NotFound } from "./errors.ts";
import type { LighthouseEvent, Here, JobEnded, JobOptions } from "./types.ts";

/** How long a follower waits before it subscribes again, its stream over (ms): the first, the most. */
export const RESUBSCRIBE = [500, 15000] as const;
/** How long a follower of an instance just opened keeps trying while the platform does not know it yet (ms). */
export const NOT_YET = 20000;

/** (1.19) `agents.job`, as lighthouse_app's parts.py's: how often it looks at its agent's state (ms); how long it gives a
 * new agent to be seen at work (ms) -- agents.state knows an agent only once its harness has said something (NotFound
 * before), and says one at work once its first message has reached it: idle before that is no end yet, and an agent
 * never heard from in that time did not start; the states (agents.state's `status`) in which a job goes on, and those
 * that end it. */
export const JOB_EVERY = 1000;
export const JOB_SETTLE = 60000;
export const JOB_AT_WORK: readonly string[] = ["starting", "running", "background", "asking", "error"];
export const JOB_DONE: readonly string[] = ["idle", "stopped"];

/** What `job` asks of the instance's agents part: its generated calls. */
export interface JobAgents {
  start(text: string, options?: Record<string, unknown>): Promise<string>;
  state(channel: string): Promise<unknown>;
  close(channel: string): Promise<void>;
}

/** (1.19) A job on a new agent of the instance's own: started with `text` (agents.start, attached), waited for until
 * its turn is over, then closed (agents.close) -> {agent, ended, status} (`channel`: the agent too, as it was named
 * before) -- `ended` "done" (its turn over, or cut
 * off), "timeout" (at work after `options.timeout` seconds: closed all the same), "failed" (it could not start, or its
 * process went, or it was never heard from in JOB_SETTLE: closed), "gone" (closed meanwhile: not closed again). It waits through a turn's background tasks, a
 * question to the user, model calls tried again; anything thrown while it waits closes it first. `sleep`: a test's. */
export async function job(
  agents: JobAgents,
  text: string,
  options: JobOptions = {},
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((ok) => setTimeout(ok, ms)),
): Promise<JobEnded> {
  const { timeout, ...start } = options;
  const channel = await agents.start(text, start);
  const began = Date.now();
  let seenAtWork = false;
  let ended: JobEnded["ended"] = "timeout";
  let status: string;
  try {
    for (;;) {
      try {
        status = String(((await agents.state(channel)) as { status?: unknown } | null)?.status ?? "");
      } catch (e) {
        if (!(e instanceof NotFound)) throw e;
        status = ""; // its harness has said nothing yet
      }
      const waited = Date.now() - began;
      const settled = waited >= JOB_SETTLE;
      if (status === "closed") {
        ended = "gone";
        break;
      }
      if (status === "failed" || (!status && settled)) {
        ended = "failed";
        break;
      }
      if (JOB_AT_WORK.includes(status)) seenAtWork = true;
      else if (JOB_DONE.includes(status) && (seenAtWork || settled)) {
        ended = "done";
        break;
      }
      if (timeout !== undefined && timeout !== null && waited >= timeout * 1000) break;
      await sleep(JOB_EVERY);
    }
  } finally {
    if (ended !== "gone")
      await agents.close(channel).catch((e: unknown) => {
        if (!(e instanceof NotFound)) throw e;
      });
  }
  return { agent: channel, channel, ended, status };
}

const SEGMENT = /<([A-Za-z_][A-Za-z0-9_]*)(\.\.\.)?>/g;
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** One of requests.route's: a method and a path -- "<name>" a segment, "<name...>" the rest of the path -- and what
 * answers it; `raw`, given its body's bytes rather than its JSON. */
export class Route {
  readonly method: string;
  readonly path: string;
  readonly fn: (...a: never[]) => unknown;
  readonly raw: boolean;
  readonly #pattern: RegExp;
  constructor(method: string, path: string, fn: (...a: never[]) => unknown, raw = false) {
    this.method = method.toUpperCase();
    this.path = path.replace(/^\/+|\/+$/g, "");
    this.fn = fn;
    this.raw = raw;
    let pattern = "",
      at = 0;
    for (const m of this.path.matchAll(SEGMENT)) {
      pattern += escape(this.path.slice(at, m.index)) + (m[2] ? `(?<${m[1]}>.+)` : `(?<${m[1]}>[^/]+)`);
      at = m.index + m[0].length;
    }
    this.#pattern = new RegExp(`^${pattern}${escape(this.path.slice(at))}$`);
  }
  /** The values of a request's path, if it is this route's (its method aside); null if not. */
  match(path: string): Record<string, string> | null {
    const got = this.#pattern.exec(path.replace(/^\/+|\/+$/g, ""));
    if (!got) return null;
    const values: Record<string, string> = {};
    for (const [k, v] of Object.entries(got.groups || {})) {
      try {
        values[k] = decodeURIComponent(v);
      } catch {
        values[k] = v;
      }
    }
    return values;
  }
}

/** What a follower needs of its connection. */
export interface FollowerHost {
  up(): boolean;
  here(instance: Instance): Here;
  subscribe(args: Record<string, unknown>): LighthouseStream<unknown>;
  list(): Promise<unknown[]>;
  followers: Set<Follower>;
}

const kindOf = (e: unknown): string => String((e as { kind?: unknown })?.kind || "error");

/** A handler run for each event of an instance as it comes (`events.on`): its place (`position`, the last row given)
 * kept, subscribed again from there after its stream ends -- while the app's connection is up. */
export class Follower {
  readonly instance: Instance;
  position: number;
  #closed = false;
  #stream: LighthouseStream<unknown> | null = null;
  #sleeping: (() => void) | null = null;
  readonly #s: FollowerHost;
  readonly #types: string[];
  readonly #fn: (here: Here, event: LighthouseEvent) => unknown;
  readonly #channel: string | undefined;

  constructor(
    s: FollowerHost,
    instance: Instance,
    types: string[],
    fn: (here: Here, event: LighthouseEvent) => unknown,
    channel?: string,
    after = 0,
  ) {
    this.#s = s;
    this.instance = instance;
    this.#types = types;
    this.#fn = fn;
    this.#channel = channel;
    this.position = Number(after) || 0;
  }
  get closed(): boolean {
    return this.#closed;
  }
  start(): this {
    this.#s.followers.add(this);
    void this.#run();
    return this;
  }
  /** Stopped: no event given after this one. */
  close(): void {
    this.#closed = true;
    this.#stream?.close();
    this.#sleeping?.();
    this.#s.followers.delete(this);
  }

  async #run(): Promise<void> {
    const here = this.#s.here(this.instance);
    const began = Date.now();
    let wait: number = RESUBSCRIBE[0],
      ever = false;
    while (!this.#closed && this.#s.up()) {
      const args: Record<string, unknown> = {
        types: this.#types,
        after: this.position,
        instance: { id: this.instance.id, gatherer: this.instance.gatherer },
      };
      if (this.#channel !== undefined) args.channel = this.#channel;
      const stream = (this.#stream = this.#s.subscribe(args));
      try {
        for await (const item of stream) {
          ever = true;
          wait = RESUBSCRIBE[0];
          if (this.#closed) break;
          const event = item as LighthouseEvent;
          if (event && typeof event.row_id === "number") {
            if (event.row_id <= this.position) continue;
            this.position = event.row_id;
          }
          try {
            await this.#fn(here, event);
          } catch (e) {
            console.error(e); // one event's trouble stops none of the next
          }
        }
        ever = true;
      } catch (e) {
        const kind = kindOf(e);
        if (kind === "not_found") {
          if (ever || Date.now() - began > NOT_YET) break; // its instance gone, or never there
        } else if (kind !== "gone") {
          console.error(
            `lighthouse: events.on(${JSON.stringify(this.#types)}) on ${this.instance.id}: ${String((e as Error).message)}`,
          );
          break; // refused, malformed: it never will
        }
      }
      if (this.#closed) break;
      await new Promise<void>((resolve) => {
        const t = setTimeout(resolve, wait);
        t.unref?.();
        this.#sleeping = () => {
          clearTimeout(t);
          resolve();
        };
      });
      this.#sleeping = null;
      wait = Math.min(wait * 2, RESUBSCRIBE[1]);
    }
    this.close();
  }
}

/** The unbound `lighthouse.events.on`'s: one Follower for each open instance of the app, as it learns of it. */
export class Each {
  readonly #s: FollowerHost;
  readonly #types: string[];
  readonly #fn: (here: Here, event: LighthouseEvent) => unknown;
  readonly #channel: string | undefined;
  readonly #after: number;
  readonly followers = new Map<string, Follower>();
  #closed = false;

  constructor(
    s: FollowerHost,
    types: string[],
    fn: (here: Here, event: LighthouseEvent) => unknown,
    channel?: string,
    after = 0,
  ) {
    this.#s = s;
    this.#types = types;
    this.#fn = fn;
    this.#channel = channel;
    this.#after = after;
  }
  get position(): number {
    return Math.max(0, ...[...this.followers.values()].map((f) => f.position));
  }
  /** Each instance open now, followed (and later ones as the app learns of them: `seen`). */
  async start(instanceOf: (d: unknown) => Instance): Promise<void> {
    try {
      for (const d of await this.#s.list()) this.seen(instanceOf(d));
    } catch {
      // (none listed: those it learns of later)
    }
  }
  /** An instance the app learnt of: followed, if it is not already. */
  seen(instance: Instance): void {
    const had = this.followers.get(instance.id);
    if (this.#closed || (had && !had.closed)) return;
    this.followers.set(
      instance.id,
      new Follower(this.#s, instance, this.#types, this.#fn, this.#channel, this.#after).start(),
    );
  }
  gone(id: string): void {
    this.followers.get(id)?.close();
    this.followers.delete(id);
  }
  /** Every instance's follower stopped, and none followed from now on. */
  close(): void {
    this.#closed = true;
    for (const f of this.followers.values()) f.close();
    this.followers.clear();
  }
}
