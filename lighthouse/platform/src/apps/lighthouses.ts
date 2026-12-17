// The Lighthouse instances of this home's server, as the platform reads them (DESIGN.md, step 43, I5b): which one this is,
// which is the first, each up or not (AgentAPI's `lighthouse_instances`: read as it starts, and again each time the agent
// service tells it they changed -- one joined the router, stopped, went down or came back: its call back
// `instances_changed`; nothing read on a clock) -- and which of them owns an app instance. Every app instance belongs to the Lighthouse instance that opened it, recorded with its `app_opened` (its
// `lighthouse`; a home's own, in its row's JSON); one recorded before (none said) is the first instance's, as agents of
// before are (I1). Only the owner runs its backend, its schedules and keeps its data; another instance asks the owner
// (`ask`: AgentAPI's `route`, through the server's router, answered there by `routed`), refused plainly while the owner
// is not running.
//
//   new Lighthouses(agents)   read()        the instances read now (once at the start: `ready`, which other parts wait on)
//                          start(follow), close()   read now; `follow` (instances.ts's) every FOLLOW s, which
//                                        reads nothing but while there are several
//                          mine(owner), ownerOf(id), owned(id, owner)    whose an app instance is
//                          elsewhere(id)  the owner where it is another instance: {id, name, home, up}; null: this one's
//                          removed(id)    (step 45) whether instance `id` was removed from the server (not merely down)
//                          ask(to, op, args, wait)   `op` of instance `to`'s platform -> its answer; AppError, plainly
//                          serve(op, fn), routed(from, op, args)   what another instance's platform asks of this one's
//
// A whole home -- its server's only instance, never split -- owns every app instance: nothing is recorded of it, nothing
// read again, nothing asked; nor is anything followed for a split home while it is its server's only instance.
import { AppError } from "../interfaces/dispatch.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import type { AppsThere } from "./apps_there.ts";

export const READY_WAIT = 10; // seconds the first read is waited for by what needs it (then: not known, as a whole home)
export const FOLLOW = 2; // seconds between reads of the records the other instances wrote (instances.ts's `follow`)

export interface Lighthouse {
  id: string;
  name: string;
  home: string;
  machine: string;
  /** true: running; false: not (the router says, past its grace); null: not known */
  up: boolean | null;
}

/** What another instance's platform may ask of this one's: answered with its value, an AppError its refusal. */
export type Served = (from: string, args: Record<string, unknown>) => unknown;

export class Lighthouses {
  own: string | null = null;
  first: string | null = null;
  split = false;
  list: Lighthouse[] = [];
  /** each app instance's owner, where one is recorded (an instance of before, and a whole home's: none) */
  readonly owners = new Map<string, string>();
  /** resolved once the first read is done (or failed) */
  readonly ready: Promise<void>;
  private readied: () => void = () => undefined;
  private following: NodeJS.Timeout | null = null;
  private served = new Map<string, Served>();
  private started = false;
  private read_ = false;
  /** told whether each instance is up changed, or one was added (the page's list read again) */
  changed: (() => void) | null = null;
  /** (2026-12-15) the apps each instance hosts, kept on the server (apps_there.ts; lighthousesFor's) */
  apps: AppsThere | null = null;

  private readonly agents: AgentCalls;
  private readonly say: (line: string) => void;

  constructor(agents: AgentCalls, say: (line: string) => void = (l) => process.stderr.write(`${l}\n`)) {
    this.agents = agents;
    this.say = say;
    this.ready = new Promise<void>((ok) => (this.readied = ok));
  }

  /** whether the server has more than one instance: what following another's records is for */
  several(): boolean {
    return this.list.length > 1;
  }

  /** The instances read now (module doc). A failure leaves what was read before (at first: a whole home's). */
  async read(): Promise<void> {
    try {
      const got = (await this.agents.call("lighthouse_instances", {}, { timeoutMs: 10_000 })) as {
        own: string | null;
        first: string | null;
        split: boolean;
        instances: Lighthouse[];
      };
      const before = this.read_ ? JSON.stringify([this.list.map((g) => [g.id, g.up])]) : null;
      this.own = got.own ?? null;
      this.first = got.first ?? null;
      this.split = !!got.split;
      this.list = [...(got.instances ?? [])];
      this.read_ = true; // (the first read changes nothing the page was told: nothing rung for it)
      if (before !== null && before !== JSON.stringify([this.list.map((g) => [g.id, g.up])]) && this.changed)
        try {
          this.changed();
        } catch {
          // the page reads it next time all the same
        }
    } catch (err) {
      if (!this.split) return; // (an agent service of before 11.4: a whole home's answer, as before)
      this.say(`platform: the Lighthouse instances not read now (${(err as Error).message})`);
    } finally {
      this.readied();
    }
  }

  /** Read now (module doc); `follow` (instances.ts's: the others' records read) every FOLLOW s -- it reads nothing but
   * while there are several. */
  start(follow?: () => unknown): this {
    this.started = true;
    if (follow) {
      this.following = setInterval(() => void follow(), FOLLOW * 1000);
      this.following.unref?.();
    }
    void this.read();
    return this;
  }

  close(): void {
    if (this.following) clearInterval(this.following);
  }

  /** The first read waited for, READY_WAIT at most. */
  async waitReady(): Promise<void> {
    if (!this.started) return; // (a platform that reads no instances: `--out`, a host made alone -- a whole home's)
    await Promise.race([this.ready, new Promise((ok) => setTimeout(ok, READY_WAIT * 1000).unref?.())]);
  }

  /** What a new app instance opened here is recorded with: this instance's id where the home is a server's instance;
   * null for a whole home, which records none (its records as before). */
  recorded(): string | null {
    return this.split ? this.own : null;
  }

  /** The owner of an app instance recorded with `lighthouse` (none: the first instance's). */
  ownerOf(id: string): string | null {
    return this.owners.get(id) ?? this.first;
  }

  /** Whether `owner` (an app instance's, as recorded; none: the first's) is this instance: always, for a whole home
   * or before the instances are known. */
  mine(owner: string | null | undefined): boolean {
    if (!this.split || this.own === null) return true;
    return (owner || this.first || this.own) === this.own;
  }

  /** Whether app instance `id` is this instance's own. */
  holds(id: string): boolean {
    return this.mine(this.owners.get(id) ?? null);
  }

  /** An app instance's owner recorded (`app_opened`'s, or a home row's). */
  owned(id: string, owner: unknown): void {
    if (typeof owner === "string" && owner) this.owners.set(id, owner);
  }

  /** The instance `id` of the server, as last read; one not listed: named by its id, not known whether up. */
  lighthouse(id: string): Lighthouse {
    return this.list.find((g) => g.id === id) ?? { id, name: id.slice(0, 8), home: "", machine: "", up: null };
  }

  /** (step 45) Whether the Lighthouse instance `id` was removed from the server (`lighthouse server remove`): the instances
   * were read and it is no longer among them -- not merely down (a stopped instance keeps its row). An app instance of
   * a removed one may be closed from any instance, nothing else of it (instances.ts's `closeInstance`). */
  removed(id: string | null | undefined): boolean {
    return !!id && this.read_ && this.split && !this.list.some((g) => g.id === id);
  }

  /** App instance `id`'s owner, where it is another Lighthouse instance; null: this one's. */
  elsewhere(id: string): Lighthouse | null {
    if (this.holds(id)) return null;
    return this.lighthouse(this.ownerOf(id) as string);
  }

  /** Whether the Lighthouse instance `id` runs on this instance's machine (its folders are this one's). */
  sameMachine(id: string): boolean {
    const me = this.list.find((g) => g.id === this.own);
    const it = this.list.find((g) => g.id === id);
    return !me || !it || me.machine === it.machine;
  }

  /** Why an app instance of `there` is not served here, in plain words. */
  static notRunning(label: string, there: Lighthouse): string {
    return (
      `${label} runs on the Lighthouse instance ${there.name}` +
      (there.home ? ` (${there.home})` : "") +
      ", which is not running now: it is that instance's, and only it runs it. Start that instance, or open another " +
      `${label} here.`
    );
  }

  /** `op` of the instance `to`'s platform, through the server's router -> its answer. AppError: refused there (its
   * words), or not reachable (503, plainly: that instance not running, the router away). */
  async ask(to: string, op: string, args: Record<string, unknown>, wait = 60): Promise<unknown> {
    try {
      return await this.agents.call("route", { to, op, args, wait }, { timeoutMs: (wait + 15) * 1000 });
    } catch (err) {
      const e = err as { kind?: string; message?: string; status?: number };
      if (err instanceof AppError) throw err;
      const status =
        (
          { not_found: 404, invalid: 400, launch_forbidden: 403, launch_pending: 503, refused: 503 } as Record<
            string,
            number
          >
        )[e.kind ?? ""] ?? 502;
      throw new AppError(String(e.message ?? err), status, e.kind === "refused" ? "unavailable" : (e.kind ?? ""));
    }
  }

  /** What another instance's platform may ask: `op`, answered by `fn`. */
  serve(op: string, fn: Served): void {
    this.served.set(op, fn);
  }

  /** (the agent service's call back `routed`) What the instance `from`'s platform asks of this one's -> its answer. */
  async routed(from: string, op: string, args: Record<string, unknown>): Promise<unknown> {
    const fn = this.served.get(op);
    if (!fn) throw new AppError(`${op}: not asked of another Lighthouse instance's platform`, 404, "not_found");
    try {
      const got = await fn(from, args ?? {});
      return got === undefined ? null : got;
    } catch (err) {
      if (!(err instanceof AppError) || err.kind) throw err; // (its kind as the wire names kinds)
      const kind =
        err.status === 404 ? "not_found" : err.status === 400 ? "invalid" : err.status < 500 ? "refused" : "error";
      throw new AppError(err.message, err.status, kind);
    }
  }
}
