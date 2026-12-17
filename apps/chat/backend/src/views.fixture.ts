// What Chat's backend's tests of its views of agents (chat.test.ts) read from: an agent's log of the test's own, paged
// as the agent layer's events.py pages it, and the agent's status as the home lists it.
import assert from "node:assert/strict";
import type { Event, Page, PageAsk, Read } from "@lighthouse/turns/types";
import { patched, type Frame } from "@lighthouse/turns/patch";

export const AGENT = "c1";
export const T = 1_800_000_000;

/** An agent's log, paged as events.py pages it (after, before, types, skip, limit, reads_after; a `tail`: drawn.py's). */
export class Log {
  events: Event[] = [];
  reads: Read[] = [];
  asked: PageAsk[] = [];
  add(type: string, parts: Event["parts"] = [], extra: Partial<Event> = {}): Event {
    const row = this.events.length + 1;
    const e: Event = {
      row,
      type,
      at: T + row,
      agent: AGENT,
      text: null,
      payload: null,
      properties: {},
      parts,
      cut: [],
      reading: {},
      ...extra,
    } as Event;
    this.events.push(e);
    return e;
  }
  user(text: string): Event {
    return this.add("user_message", [{ kind: "text", role: "user", text }], {
      properties: { kind: "user", words: text },
    });
  }
  /** A message a coordinator agent sent the agent, stored as it was given it (its first part saying who it is from). */
  given(text: string): Event {
    const sender = { from: "coordinator", id: "c-1", name: null, text };
    return this.add("user_message", [{ kind: "text", role: "user", text, sender }], {
      properties: { kind: "user", words: text },
    });
  }
  /** What each turn held by its message alone did, as the agent layer counts it (turn_counts): its calls, and whether
   * the agent said or thought anything in it -- each turn from its start to the next's (the last, to `end`). */
  counts(a: { starts?: number[]; end?: number }): { counts: { row: number; calls: number; replied: boolean }[] } {
    const starts = a.starts || [];
    return {
      counts: starts.map((row, k) => {
        const upto = k + 1 < starts.length ? starts[k + 1] : (a.end ?? Infinity);
        const of = this.events.filter((e) => e.row > row && e.row < upto);
        return {
          row,
          calls: of.reduce((n, e) => n + e.parts.filter((p) => p.kind === "call").length, 0),
          replied: of.some((e) => e.type === "agent_message" || e.type === "agent_reasoning"),
        };
      }),
    };
  }
  page(a: PageAsk): Page {
    this.asked.push(a);
    if (a.tail !== undefined) return tailOf(this, a);
    const newest = this.events.length;
    const first = (a.after || 0) + 1;
    const upper = a.before !== undefined ? Math.min(newest, a.before - 1) : newest;
    const limit = a.limit || 2000;
    const rows = this.events.filter(
      (e) =>
        e.row >= first && e.row <= upper && (!a.types || a.types.includes(e.type)) && !(a.skip || []).includes(e.type),
    );
    const more = rows.length > limit;
    // of each type `newest` names, its newest n alone, up to the page's bound (the agent layer's `_floors`)
    const floors = new Map<string, number>();
    for (const [type, n] of Object.entries(a.newest || {})) {
      const of = this.events.filter((e) => e.type === type && e.row >= first && e.row <= upper);
      if (of.length >= n) floors.set(type, of[of.length - n].row);
    }
    const got = rows.slice(0, limit).filter((e) => !floors.has(e.type) || e.row >= floors.get(e.type)!);
    let reads: Read[] = [];
    let readsNext = Math.max(a.reads_after || 0, 0);
    if (a.reads_after !== undefined) {
      let after = a.reads_after;
      if (after < 0) after = Math.max(0, ...this.reads.filter((r) => (r.row || 0) < first).map((r) => r.id)) - 1;
      reads = this.reads.filter((r) => r.id > after);
      readsNext = reads.length ? reads[reads.length - 1].id : after;
    }
    return {
      events: structuredClone(got),
      first,
      next: more ? rows[limit - 1].row : Math.max(a.after || 0, upper),
      more,
      newest,
      remade: false,
      withdrawn: [],
      reads,
      reads_next: readsNext,
      reads_more: false,
      spans: [],
      // (a tail and the turns' starts: none asked of the fixture -- step 36, part A)
      outline: null,
      tail_from: null,
      turn_count: null,
      openings: null,
      others: null,
    };
  }
}

/** The rows of the messages that open the log's turns, as the agent layer starts them (drawn.py's `starts`): the
 * first whoever wrote it, then each with no sender (the user's own). */
function opens(events: Event[]): Event[] {
  const users = events.filter((e) => e.type === "user_message");
  return users.filter((e, k) => k === 0 || !senderOf(events, e));
}

/** Who a user message is from, as the agent layer's `_read` says it (senders.py): its part's, else a delivery's record
 * of its words (a prompt the agent scheduled, firing). */
function senderOf(events: Event[], e: Event): Record<string, unknown> | null {
  const own = e.parts[0]?.sender as unknown as Record<string, unknown> | undefined;
  if (own) return own;
  const words = String(e.properties?.words ?? e.parts[0]?.text ?? "");
  const got = events.find(
    (d) => d.type === "delivered" && (d.payload as Record<string, unknown> | null)?.text === words,
  );
  return ((got?.payload as Record<string, unknown> | null)?.sender as Record<string, unknown>) ?? null;
}

/** `e` as the agent layer pages it: its first part saying who it is from, where a delivery says so. */
function withSender(events: Event[], e: Event): Event {
  if (e.type !== "user_message" || e.parts[0]?.sender) return e;
  const sender = senderOf(events, e);
  return sender
    ? { ...e, parts: [{ ...e.parts[0], sender } as unknown as Event["parts"][number], ...e.parts.slice(1)] }
    : e;
}

/** The records, and what a first read reads none of (kinds.ts's SKIP_FIRST): none in a turn's page (drawn.py's SKIP). */
const NOT_IN_TAIL =
  /^(chat_|message_|turn_stopped|session_file|asked|ask_settled|task_|call_failed|actor_message|delivered|file_touched|model_call|reply_|exec_|app_call)/;

/** The latest turn as the agent layer reads it for Chat (drawn.py's `tail`): every event of it whole (the fixture
 * outlines none), each turn's start and the user's messages before it that open none (`openings`, `others`). */
function tailOf(log: Log, a: PageAsk): Page {
  const newest = log.events.length;
  const starts = opens(log.events);
  const first = starts.length ? starts[starts.length - 1].row : 1;
  const words = (e: Event) => String(e.properties?.words ?? e.parts[0]?.text ?? "");
  const startRows = new Set(starts.map((e) => e.row));
  return {
    events: structuredClone(
      log.events.filter((e) => e.row >= first && !NOT_IN_TAIL.test(e.type)).map((e) => withSender(log.events, e)),
    ),
    first,
    next: newest,
    more: false,
    newest,
    remade: false,
    withdrawn: [],
    reads: log.reads.filter((r) => (r.row || 0) >= first),
    reads_next: log.reads.length ? log.reads[log.reads.length - 1].id : 0,
    reads_more: false,
    spans: [],
    outline: null,
    tail_from: first,
    turn_count: starts.length,
    openings: a.openings
      ? starts.map((e) => ({
          row: e.row,
          at: e.at,
          text: words(e),
          kind: String(e.properties?.kind ?? "user"),
          sender: senderOf(log.events, e),
        }))
      : null,
    others: a.openings
      ? log.events
          .filter((e) => e.type === "user_message" && e.row < first && !startRows.has(e.row))
          .map((e) => [e.row, e.at, String(e.properties?.kind ?? "user"), words(e), senderOf(log.events, e), 1])
      : null,
  } as unknown as Page;
}

export const NOW = {
  agent: AGENT,
  group: "g",
  status: "idle",
  code: "idle",
  turn_over: true,
  running: false,
  stopped: null,
  cut_off: null,
  cut: null,
  stop: null,
  failing: null,
  asking: null,
  background: [],
  taken_back: null,
  queued: [],
  sent: [],
  ended: 0,
  terminal: { open: false, shown: null, box: null, stopped_at: null, typed: null },
  harness: "claude",
  esc_takes_back: true,
  queue_ends_with_process: true,
};

/** The frames a watch sent, as they came. */
export const frames: Frame[] = [];
/** A watch's views, each as its pane takes it: the first whole, each after a patch on the one before (patch.ts). */
export function viewsOf<V>(items: AsyncIterator<unknown>): () => Promise<V> {
  let at: { seq: number; view: Record<string, unknown> } | null = null;
  return async () => {
    const frame = ((await items.next()).value as [Frame])[0];
    frames.push(frame);
    if ("view" in frame) at = { seq: frame.seq, view: frame.view };
    else {
      assert.equal(frame.patch.base, at!.seq, "a patch on the view before it");
      at = { seq: frame.patch.seq, view: patched(at!.view, frame.patch) };
    }
    return at.view as V;
  };
}
