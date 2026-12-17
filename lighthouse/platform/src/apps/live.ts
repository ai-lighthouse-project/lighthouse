// What follows an instance live (application_layer/server/app_host.py's `subscribe`, `tell`, `rung`, `_following`,
// _Sub): a panel's following of an instance's events -- each new event of its types (in one agent's channel alone,
// where it names one) as it is stored, read again each time its group's log rings -- and what the instance's backend
// tells its panels (`tell`), on each subscription's queue. A burst of rings is read once (RING_WAIT); a subscription
// reads until it is caught up, a batch at a time (READ_BATCH); one that can't be read now (its app gone, the agent
// layer away) waits for the next ring.
import type { Instance } from "../interfaces/apps.ts";
import { Queue } from "./backends/queue.ts";

export const READ_BATCH = 500;
const RING_WAIT = 50; // ms: a burst of rings, read once

/** A following of an instance (app_host.py's _Sub): what it reads, from which row on, and its queue of [name, value]
 * -- ["event", row], ["message", value] -- or null, its end. `messages`: one stream of a panel's has them, so a tool
 * call reaches it once. */
export class Sub {
  readonly app: string;
  readonly instance: Instance;
  readonly types: string[];
  after: number;
  readonly messages: boolean;
  readonly channel: string | null;
  readonly queue = new Queue<[string, unknown] | null>();

  constructor(
    app: string,
    instance: Instance,
    types: string[],
    after: number,
    messages: boolean,
    channel: string | null,
  ) {
    this.app = app;
    this.instance = instance;
    this.types = types;
    this.after = after;
    this.messages = messages;
    this.channel = channel;
  }
}

/** A subscription's read: its events after its row, as the host reads them for its app. */
export type Read = (s: Sub) => Promise<Record<string, unknown>[]>;

export class Live {
  readonly subs: Sub[] = [];
  private read: Read;
  private rings = new Set<string | null>();
  private following: Promise<void> | null = null;
  over = false;

  constructor(read: Read) {
    this.read = read;
  }

  /** A following of the instance (module doc) -> it, and how to stop. */
  follow(
    app: string,
    instance: Instance,
    types: string[],
    after: number,
    messages: boolean,
    channel: string | null,
  ): [Sub, () => void] {
    const sub = new Sub(app, instance, types, after, messages, channel);
    this.subs.push(sub);
    this.rung(instance.gatherer);
    const leave = () => {
      const at = this.subs.indexOf(sub);
      if (at >= 0) this.subs.splice(at, 1);
    };
    return [sub, leave];
  }

  /** `message` to every open panel of the instance: its followings that take messages. */
  tell(instance: Pick<Instance, "id">, message: unknown): void {
    for (const s of this.subs) if (s.instance.id === instance.id && s.messages) s.queue.put(["message", message]);
  }

  /** How many panels of the instance are open: its followings that take its backend's messages. */
  panelsOf(instance: Pick<Instance, "id">): number {
    return this.subs.filter((s) => s.instance.id === instance.id && s.messages).length;
  }

  /** The word that `group` changed (null: any): its followings read again. */
  rung(group: string | null): void {
    this.rings.add(group);
    if (this.following) return;
    this.following = this.readAgain().finally(() => (this.following = null));
  }

  private async readAgain(): Promise<void> {
    while (this.rings.size && !this.over) {
      await new Promise((r) => setTimeout(r, RING_WAIT));
      const groups = new Set(this.rings);
      this.rings.clear();
      for (const s of this.subs.filter((x) => groups.has(x.instance.gatherer) || groups.has(null))) {
        for (;;) {
          let rows: Record<string, unknown>[];
          try {
            rows = await this.read(s);
          } catch {
            break;
          }
          for (const r of rows) {
            s.after = Math.max(s.after, Number(r.row_id));
            s.queue.put(["event", r]);
          }
          if (rows.length < READ_BATCH) break;
        }
      }
    }
  }
}
