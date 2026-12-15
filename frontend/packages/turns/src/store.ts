// What Chat's backend keeps of an agent's events (agent.ts reads them in, page by page): its records by type (the
// facts its harness's record and the platform keep, its failed calls, what it messaged other actors), its user's
// messages (every one: which open a turn is decided over the whole session), its model calls (ag's read log), and its
// events withdrawn now -- each read the way data.py reads the database for chat_view.py, so the view's parts agree.
import type { Obj, Read, Sender, Withdrawn } from "./types.ts";

/** A record, as kept: its row, type, when stored, its payload (parsed), the read of the call it came with (its
 * `read_id` property), and the sizes of its payload's strings a preview cut (by path, "/error"). */
export interface Fact {
  row: number;
  type: string;
  at: number | null;
  payload: Obj;
  read: number | null;
  sizes?: Record<string, number>;
}

/** A user's message, as kept: its row, when stored, its texts in the user's role (its parts'), its kind and words --
 * and, one another agent sent or a watch's news, who it is from (its part's `sender`: the agent layer's, as the message
 * was delivered, or read from its envelope for one of before). */
export interface UserMessage {
  row: number;
  at: number | null;
  said: string[];
  kind: string | null;
  words: string | null;
  sender?: Sender | null;
}

/** The records kept by type: those Chat's view reads (chat_view.py's, data.py's, files.py's). */
export const FACT_TYPES = [
  "chat_sent",
  "message_queued",
  "message_sent",
  "message_withdrawn",
  "turn_stopped",
  "session_file",
  "asked",
  "ask_settled",
  "task_started",
  "task_ended",
  "call_failed",
  "actor_message",
  "delivered",
  "chat_stored",
  "chat_sending",
] as const;
/** What the harness's own record of a session says (data.py's FACTS, but its tasks' activity, which Chat reads none of). */
export const FACTS = [
  "session_file",
  "message_queued",
  "message_sent",
  "message_withdrawn",
  "asked",
  "ask_settled",
  "turn_stopped",
  "task_started",
  "task_ended",
];
export const FACTS_READ = 400;

export class Store {
  facts = new Map<string, Fact[]>();
  users: UserMessage[] = [];
  readonly userAt = new Map<number, UserMessage>();
  /** The read log, by read: ids ascending, each its time and the row it answered. */
  readIds: number[] = [];
  readAts: (number | null)[] = [];
  readRows: (number | null)[] = [];
  withdrawn: Withdrawn[] = [];
  /** Of each record type read by its newest alone (newest.ts's NEWEST: a first read's), how many were read: a reader
   * of more, or of all of one (`of`), fails -- it would read short. Null: all were read. */
  capped: Record<string, number> | null = null;

  addFact(f: Fact): void {
    let got = this.facts.get(f.type);
    if (!got) this.facts.set(f.type, (got = []));
    if (got.length && got[got.length - 1].row >= f.row) {
      if (got.some((g) => g.row === f.row)) return; // (read again: a page read twice)
      got.push(f);
      got.sort((a, b) => a.row - b.row);
    } else got.push(f);
  }

  /** `f` in the place of the record of its row (one read again whole: agent.ts's `#sendsWhole`), else added. */
  replaceFact(f: Fact): void {
    const got = this.facts.get(f.type);
    const k = got ? got.findIndex((g) => g.row === f.row) : -1;
    if (k >= 0) got![k] = f;
    else this.addFact(f);
  }

  addUser(u: UserMessage): void {
    if (this.userAt.has(u.row)) return;
    this.userAt.set(u.row, u);
    if (this.users.length && this.users[this.users.length - 1].row > u.row) {
      this.users.push(u);
      this.users.sort((a, b) => a.row - b.row);
    } else this.users.push(u);
  }

  addReads(reads: Read[]): void {
    for (const r of reads) {
      const last = this.readIds.length ? this.readIds[this.readIds.length - 1] : -Infinity;
      if (r.id > last) {
        this.readIds.push(r.id);
        this.readAts.push(r.at);
        this.readRows.push(r.row);
      } else if (!this.readIds.includes(r.id)) {
        const k = lowerBound(this.readIds, r.id);
        this.readIds.splice(k, 0, r.id);
        this.readAts.splice(k, 0, r.at);
        this.readRows.splice(k, 0, r.row);
      }
    }
  }

  /** Every record of `type`, oldest first. */
  of(type: string): Fact[] {
    if (this.capped && type in this.capped) throw new Error(`only the newest ${this.capped[type]} ${type} were read`);
    return this.facts.get(type) || [];
  }

  /** The newest `n` records of `types`, oldest first (data.py's `_facts`, `_newest`). */
  newest(types: readonly string[], n: number): Fact[] {
    for (const t of types)
      if (this.capped && t in this.capped && this.capped[t] < n)
        throw new Error(`only the newest ${this.capped[t]} ${t} were read, not ${n} (newest.ts)`);
    const lists = types.map((t) => this.facts.get(t) || []).filter((l) => l.length);
    if (lists.length === 1) return lists[0].slice(Math.max(0, lists[0].length - n));
    const all = lists.flat().sort((a, b) => a.row - b.row);
    return all.slice(Math.max(0, all.length - n));
  }

  /** The index of read `id`, -1 for none. */
  readIndex(id: number): number {
    const k = lowerBound(this.readIds, id);
    return k < this.readIds.length && this.readIds[k] === id ? k : -1;
  }

  /** The index of the first read after read `id`. */
  readAfter(id: number): number {
    return upperBound(this.readIds, id);
  }

  /** The newest `n` reads, newest first. */
  newestReads(n: number): { id: number; at: number | null; row: number | null }[] {
    const out = [];
    for (let k = this.readIds.length - 1; k >= 0 && out.length < n; k--)
      out.push({ id: this.readIds[k], at: this.readAts[k], row: this.readRows[k] });
    return out;
  }
}

export function lowerBound(xs: number[], x: number): number {
  let lo = 0,
    hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function upperBound(xs: number[], x: number): number {
  let lo = 0,
    hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (x < xs[mid]) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}
