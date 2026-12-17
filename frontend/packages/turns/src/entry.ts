// One agent's entry in an app's views of the agents it shows (keep.ts's Chats): its kept view, what is its own now (and
// a status held until the view has read the events it is of), its streams, its lock -- every change to its kept view
// made in turn -- and what is being read of it apart (its latest turn whole, earlier turns, counts).
import type { AgentView } from "./agent.ts";
import type { AgentNow, Followed } from "./types.ts";

/** The longest a status of events not read yet is held (`Entry.ahead`) before it is taken as it is: its events' page
 * comes as the same change woke both streams, within a coalesce or two, unless that stream is stuck. */
export const AHEAD_MS = 1500;
/** How soon a stream of a view still open that ended -- the platform attached the backend again (its web service
 * started again: each stream it had ended, "gone"), or ended it -- is followed again (ms): the first wait, twice that
 * each time it ends again before an item came, at most the second. @lighthouse/app's RESUBSCRIBE, as its events.on. */
export const FOLLOW_AGAIN = [500, 15_000] as const;

/** Its events' stream let go of by the view, then ended: not followed again as it ends (`#again`). */
export function letGo(e: Entry): void {
  const events = e.events;
  e.events = null;
  events?.close();
}

export class Entry {
  readonly key: string;
  readonly agent: string;
  readonly group: string;
  view: AgentView | null = null;
  now: AgentNow | null = null;
  /** A status of more of the agent's events than the view has read (its `as_of` past the cursor): held, not drawn, until
   * the page of those events is taken in -- so the view never shows a status ahead of its events (a turn the status
   * says began, before its message is read) -- or AHEAD_MS have gone by. */
  ahead: AgentNow | null = null;
  aheadTimer: ReturnType<typeof setTimeout> | null = null;
  /** How long its events' and its status's streams wait before they are followed again, once ended (FOLLOW_AGAIN). */
  waits = { events: FOLLOW_AGAIN[0] as number, now: FOLLOW_AGAIN[0] as number };
  /** The timers of a stream to be followed again: cleared as it is closed. */
  readonly again = new Set<ReturnType<typeof setTimeout>>();
  #lock: Promise<unknown> = Promise.resolve();
  events: Followed | null = null;
  nowStream: Followed | null = null;
  opened: Promise<void> | null = null;
  readonly listeners = new Set<() => void>();
  watching = 0;
  /** The latest turn's outlined events being read whole (keep.ts's `#whole`). */
  wholeRead: Promise<void> | null = null;
  /** The earlier turns being read (`#fill`): one read for all who wait on it. */
  filling: Promise<void> | null = null;
  /** An earlier turn asked for being read back to (`#extended`): the turn asked for, how many turns the read has come
   * back over, and how many it reads in all -- said in its view (`reading`). */
  reading: { from: number; done: number; total: number } | null = null;
  /** The counts of its turns held by their messages alone being read (`#count`). */
  countingTurns: Promise<void> | null = null;
  /** A view of it made (`#made`): what a first read's earlier turns are read after (`#fill`, "soon"). */
  shown = false;
  used = Date.now();
  saveTimer: ReturnType<typeof setTimeout> | null = null;
  wakeTimer: ReturnType<typeof setTimeout> | null = null;
  constructor(agent: string, group: string) {
    this.agent = agent;
    this.group = group;
    this.key = JSON.stringify([group, agent]);
  }
  /** `fn` run once every change before it is made. */
  locked<T>(fn: () => Promise<T>): Promise<T> {
    const got = this.#lock.then(fn);
    this.#lock = got.catch(() => {});
    return got;
  }
  changed(): void {
    for (const fn of this.listeners) fn();
  }
  /** The status held (`ahead`) taken, if any: the view's now from here on. */
  takeAhead(): boolean {
    if (this.aheadTimer) clearTimeout(this.aheadTimer);
    this.aheadTimer = null;
    if (!this.ahead) return false;
    this.now = this.ahead;
    this.ahead = null;
    return true;
  }
  /** Agents.now's item `got`: the view's now -- or, of events the view has not read yet, held (`ahead`) until they are. */
  tookNow(got: AgentNow | null): boolean {
    const v = this.view;
    if (got && v?.opened && (got.as_of ?? 0) > v.next) {
      this.ahead = got;
      if (!this.aheadTimer) {
        this.aheadTimer = setTimeout(() => {
          this.aheadTimer = null;
          if (this.takeAhead()) this.changed();
        }, AHEAD_MS);
        this.aheadTimer.unref?.();
      }
      return false;
    }
    this.takeAhead();
    this.now = got;
    return true;
  }
  /** After a page is taken in: the status held, once the view has read the events it is of. */
  caughtUp(): void {
    const v = this.view;
    if (this.ahead && v && (this.ahead.as_of ?? 0) <= v.next) this.takeAhead();
  }
}
