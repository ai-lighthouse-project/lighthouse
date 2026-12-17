// (Step 43, I5b) Whose an app instance is, with several Lighthouse instances of one server (instances.ts's module doc;
// lighthouses.ts): what instances.ts asks of the owner, what it answers another instance as the owner, and the records the
// other instances wrote, followed.
//
//   new There(held)     held: what of instances.ts this reads and changes
//     elsewhere(id)     the Lighthouse instance that owns open instance `id`, where it is another; null: this one's
//     here(i)           whether `i` is the group's open one for an open here (this instance's, or one at a folder of
//                       this machine)
//     askOwner(i, op, args)   `op` asked of its owner: refused plainly, in the user's words, while it is not running
//     serveOwn()        what another instance asks of one this instance owns: closed, put to sleep, folded
//     seen(row), follow()   the newest record read; the records written since, applied (only while several)
//     forget(i)         one closed by its owner, let go of here, its pages told
//   homeInstances(ins)  the open instances as the home read gives them, another Lighthouse instance's said so
import type { Instance, InstanceHooks, AppsHost } from "../interfaces/relationships.ts";
import type { AppInstances } from "../interfaces/apps.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { Lighthouses } from "./lighthouses.ts";
import { instanceDict, instanceOf, movedTo } from "./instance_keys.ts";
import { saidMore } from "./instance_titles.ts";

/** A record of the host's, as AgentAPI's `app_events` gives it. */
export interface Followed {
  row?: number;
  type: string;
  properties?: Record<string, unknown>;
  payload?: unknown;
}

/** The apps' host, as it says whose each instance is (apps.ts's Apps: its `lighthouses`; none, a host made alone). */
export type Owned = AppsHost & { lighthouses?: Lighthouses | null };

/** What of instances.ts There reads and changes. */
export interface Held {
  readonly byId: Map<string, Instance>;
  readonly attached: Map<string, Set<string>>;
  readonly closedIds: Set<string>;
  /** (1.23) each instance's moves to another machine so far */
  readonly moves: Map<string, number>;
  apps: AppsHost;
  hooks: InstanceHooks;
  readonly calls: AgentCalls;
  /** the host's record kinds it reads (instances.ts's LOADED) */
  readonly kinds: readonly string[];
  /** the groups whose records have been read (the home's own, "", among them) */
  loadedGroups(): string[];
  load(group: string): Promise<void>;
  closeInstance(group: string, id: string, by?: string): Promise<void>;
  sleep(group: string, id: string): Promise<void>;
  ring(instance: Instance): void;
}

export class There {
  /** the newest row of the records read (`seen`, `follow`) */
  followed = 0;
  private following: Promise<void> | null = null;
  private readonly held: Held;

  constructor(held: Held) {
    this.held = held;
  }

  private get lighthouses(): Lighthouses | null {
    return (this.held.apps as Owned).lighthouses ?? null;
  }

  elsewhere(id: string) {
    return this.lighthouses?.elsewhere(id) ?? null;
  }

  /** Whether an open instance is the group's open one for an open here: this Lighthouse instance's, or another's whose
   * folders are this machine's (one on another machine names a folder there by the same path). */
  here(i: Instance): boolean {
    const there = this.elsewhere(i.id);
    return !there || (this.lighthouses as Lighthouses).sameMachine(there.id);
  }

  /** An instance closed by its owner, no longer held here: its pages told. */
  forget(i: Instance): void {
    this.held.closedIds.add(i.id);
    if (!this.held.byId.delete(i.id)) return;
    this.held.attached.delete(i.id);
    this.held.apps.tell(i, { ag: "instance", attached: [], name: i.name, closed: "elsewhere" });
    try {
      this.held.hooks.told(i.gatherer);
    } catch {
      // the home has it at its next read
    }
  }

  /** What another Lighthouse instance asks of this one about an instance this one owns: closed, put to sleep, what its app
   * keeps for a group carried into it -- each as if asked here. */
  serveOwn(): void {
    const g = this.lighthouses;
    if (!g) return;
    const own = async (a: Record<string, unknown>): Promise<Instance> => {
      await this.held.load(String(a.group ?? ""));
      const i = this.held.byId.get(String(a.id ?? ""));
      if (!i) throw new AppError(`${String(a.id)}: no such instance open here`, 404);
      if (!g.holds(i.id)) throw new AppError(`${i.id}: not this Lighthouse instance's`, 409);
      return i;
    };
    g.serve("app.close", async (_from, a) => {
      const i = await own(a);
      await this.held.closeInstance(i.gatherer, i.id, String(a.by ?? "user"));
      return null;
    });
    g.serve("app.sleep", async (_from, a) => {
      const i = await own(a);
      await this.held.sleep(i.gatherer, i.id);
      return null;
    });
    g.serve("app.folded", async (_from, a) => {
      const i = await own(a);
      await this.held.apps.folded(i, String(a.was ?? ""), String(a.title ?? ""));
      return null;
    });
  }

  /** `op` asked of the Lighthouse instance that owns `i` -- refused plainly, in the user's words, while it is not
   * running. */
  async askOwner(i: Instance, op: string, args: Record<string, unknown>): Promise<unknown> {
    const g = this.lighthouses as Lighthouses;
    const there = g.elsewhere(i.id) as NonNullable<ReturnType<Lighthouses["elsewhere"]>>;
    try {
      return await g.ask(there.id, op, { group: i.gatherer, id: i.id, ...args });
    } catch (err) {
      if (err instanceof AppError && err.kind === "unavailable") {
        const label = (this.held.apps.hosted(i.app)?.manifest ?? this.lighthouses?.apps?.manifest(i.app))?.label ?? i.app;
        throw new AppError(Lighthouses.notRunning(label, there), 503, "unavailable");
      }
      throw err;
    }
  }

  /** A record read (instances.ts's `read`): the newest kept, what `follow` reads after. */
  seen(row: unknown): void {
    if (typeof row === "number" && row > this.followed) this.followed = row;
  }

  /** The records the other Lighthouse instances wrote since the newest read here, applied in the order they were
   * written: an instance opened there held here (listed, its calls asked of its owner), one closed there let go of, a
   * name, a move, an agent put with one or taken out -- the last written what every page shows. Only while the server
   * has several instances, and some group has been read (until then a read reads them all). */
  async follow(): Promise<void> {
    if (this.following) await this.following;
    this.following ??= this.readFollowing().finally(() => {
      this.following = null;
    });
    await this.following;
  }

  private async readFollowing(): Promise<void> {
    const g = this.lighthouses;
    const some = this.held.loadedGroups().find((x) => x !== "");
    if (!g || !g.several() || some === undefined) return;
    try {
      await this.held.apps.flush();
      const events = (await this.held.calls.call("app_events", {
        group: some, // (any group's: the log holds every group's records)
        types: this.held.kinds,
        after: this.followed,
      })) as Followed[];
      this.apply(events, g);
    } catch (err) {
      process.stderr.write(
        `platform: the other Lighthouse instances' app records not read now: ${(err as Error).message}\n`,
      );
    }
  }

  private apply(events: Followed[], g: Lighthouses): void {
    const rung = new Map<string, Instance>();
    const groups = new Set<string>();
    for (const e of events) {
      this.seen(e.row);
      const p = e.payload as Record<string, unknown>;
      const id = e.properties?.instance as string | undefined;
      if (!p || typeof p !== "object" || Array.isArray(p) || !id) continue;
      const held = this.held.byId.get(id);
      if (e.type === "app_opened") {
        if (p.by === "adopted" && this.held.closedIds.has(id)) continue;
        if (held || g.mine(p.lighthouse as string | undefined)) continue; // (this instance's own, read back)
        const got = this.opened(p, id, g);
        if (got) groups.add(got.gatherer);
        continue;
      }
      if (e.type === "app_closed") this.held.closedIds.add(id);
      if (!held) continue;
      if (e.type === "app_closed") {
        // (one of this instance's closed by another -- an instance of before I5b: its backend told too)
        if (g.holds(id)) void this.held.apps.closed(held, String(p.by ?? "elsewhere")).catch(() => undefined);
        rung.delete(id);
        this.forget(held);
        continue;
      }
      if (e.type === "app_regrouped") groups.add(held.gatherer);
      const now = this.changed(e.type, p, held, e.properties?.channel as string | undefined);
      if (now) rung.set(id, now); // (this instance's own records, read back: nothing changed, nothing told)
    }
    for (const i of rung.values()) this.held.ring(i);
    for (const group of [...groups].sort())
      try {
        this.held.hooks.told(group);
      } catch {
        // the home has it at its next read
      }
  }

  /** Another instance's new one held here, as a read holds it (one of an app not found here: left, as a read leaves
   * it -- but one its owner hosts, kept on the server: apps_there.ts). */
  private opened(p: Record<string, unknown>, id: string, g: Lighthouses): Instance | null {
    if (!p.instance || typeof p.instance !== "object") return null;
    let inst: Instance;
    try {
      inst = instanceOf(p.instance as Record<string, unknown>);
    } catch {
      return null;
    }
    if (!this.held.apps.hosted(inst.app) && !this.lighthouses?.apps?.manifest(inst.app)) return null;
    g.owned(id, p.lighthouse);
    this.held.byId.set(id, inst);
    this.held.attached.set(id, new Set());
    return inst;
  }

  /** A record of a name, a move, an agent put with it or taken out, applied -> the instance as it is now, where it
   * changed; null: nothing did. */
  private changed(kind: string, p: Record<string, unknown>, held: Instance, channel?: string): Instance | null {
    const agents = this.held.attached.get(held.id) ?? new Set<string>();
    this.held.attached.set(held.id, agents);
    let now = held;
    if (kind === "app_named") now = { ...held, name: String(p.name || "") };
    else if (kind === "app_regrouped" && p.group) now = { ...held, gatherer: String(p.group) };
    else if (kind === "app_machine" && typeof p.machine === "string") {
      now = movedTo(held, p);
      this.held.moves.set(held.id, typeof p.moves === "number" ? p.moves : (this.held.moves.get(held.id) ?? 0) + 1);
    } else if (kind === "app_attached" && channel && !agents.has(channel)) return (agents.add(channel), held);
    else if (kind === "app_detached" && channel) return agents.delete(channel) ? held : null;
    if (JSON.stringify(now) === JSON.stringify(held)) return null;
    this.held.byId.set(held.id, now);
    return now;
  }
}

/** The open instances as the home read gives them (overview.ts's `instances`): each its dict, its agents and (I5b) the
 * Lighthouse instance it runs on, where another -- {name, home, up}, said by none of this one's (a whole home's, as
 * before). */
export function homeInstances(ins: AppInstances) {
  return {
    groups: () => ins.groups(),
    open: async () => {
      await ins.load(""); // (the home's own, read first)
      return Object.fromEntries(
        ins.all().map((i) => {
          const there = ins.elsewhere?.(i.id) ?? null;
          const on = there ? { elsewhere: { name: there.name, home: there.home, up: there.up } } : {};
          return [i.id, { ...instanceDict(i), ...saidMore(i), attached: ins.agentsOf(i.id), ...on }];
        }),
      );
    },
    loadGroups: (groups: readonly string[]) => ins.loadGroups(groups),
  };
}

/** Every instance of app `name` this Lighthouse instance owns closed, as the user closes one (background.ts's "Stop
 * Background"): one whose close fails is said, the rest closed all the same. */
export async function closeAllOf(
  instances: {
    all(): { id: string; app: string; gatherer: string }[];
    elsewhere?(id: string): unknown;
    closeInstance(group: string, id: string, by?: string): Promise<void>;
  },
  name: string,
): Promise<void> {
  for (const i of instances.all().filter((x) => x.app === name && !instances.elsewhere?.(x.id)))
    await instances
      .closeInstance(i.gatherer, i.id, "user")
      .catch((err: Error) => void process.stderr.write(`platform: ${name}'s ${i.id} not closed: ${err.message}\n`));
}
