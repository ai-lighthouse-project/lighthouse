// What Esc did to a turn, from the events (lighthouse/agents/log/data.py's `on_esc`, `sent_again`, `withdrawn_reads`,
// `taken_back`, and files.py's `_kept`, `_stops`, ported): which calls hung up on took their user's message back, which
// events ag withdrew are left out of the conversation, the message the harness put back in its box.
import { type Stop } from "./heads.ts";
import { FACTS, FACTS_READ, type Fact, type Store } from "./store.ts";
import { clip, said as sayOf, strip } from "./text.ts";
import { Kind, type AgentNow, type Obj } from "./types.ts";

export const HUNG_UP = 499;
export const ERROR_CHARS = 2000;
export const STOPS_READ = 1000;
export const AGAIN_READ = 3;
export const TAKEN_SECONDS = 2.0;
export const ESC_FACTS = ["message_sent", "message_queued", "message_withdrawn"];
/** What the agent said and did: shown though a call that carried it was hung up on (files.py's AGENTS_OWN). */
export const AGENTS_OWN = new Set([
  "agent_message",
  "agent_reasoning",
  "tool_call",
  "tool_output",
  "exec_started",
  "exec_call",
  "exec_ended",
]);

const num = (x: unknown): x is number => typeof x === "number";

/** What the harness's own record says (data.py's `Record`), of its newest facts. */
export class HarnessRecord {
  readonly facts: Fact[];
  readonly followed: boolean;
  constructor(facts: Fact[]) {
    this.facts = facts;
    this.followed = facts.some((f) => f.type === "session_file");
  }
  /** {an agent's path: what it answered, as its own record had it once it ended}, the newest of each. */
  reports(): Record<string, string> {
    const out: Record<string, string> = {};
    for (const f of this.facts)
      if (f.type === "task_ended" && f.payload.path && typeof f.payload.report === "string" && strip(f.payload.report))
        out[f.payload.path as string] = f.payload.report;
    return out;
  }
}

export const recordOf = (s: Store): HarnessRecord => new HarnessRecord(s.newest(FACTS, FACTS_READ));

/** When the record says the user interrupted a turn (data.py's `interrupts`). */
export const interrupts = (rec: HarnessRecord): number[] =>
  rec.facts
    .filter((f) => f.type === "turn_stopped" && f.payload.how === "interrupted" && num(f.payload.at))
    .map((f) => f.payload.at as number);

/** How the session's turns stopped short, as its record said (files.py's `_stops`). */
export function stops(s: Store): Stop[] {
  const out: Stop[] = [];
  for (const f of s.newest(["turn_stopped"], STOPS_READ)) {
    const p = f.payload;
    if ((p.how === "interrupted" || p.how === "error") && num(p.at)) {
      const sizes = new Map(Object.entries(f.sizes || {}).filter(([k]) => k === "/error"));
      const error = clip(p.error ?? null, ERROR_CHARS, sizes, "/error");
      out.push({
        kind: p.how,
        at: p.at,
        text: (error as string) || null,
        status: Number.isInteger(p.status) ? (p.status as number) : null,
        reason: typeof p.reason === "string" ? p.reason : null,
      });
    }
  }
  return out;
}

/** What the record (`facts`, of ESC_FACTS; `stopsAt`: its interrupts) says of a call hung up on whose newest row is the
 * user's message `said`, its hang-up stored at `failedAt`: [kept, queued] (data.py's `on_esc`). */
export function onEsc(
  facts: Fact[],
  stopsAt: number[],
  said: string,
  failedAt: number,
  after: number | null,
  until = Infinity,
): [boolean, boolean] {
  const sends: [number, string][] = [];
  for (const f of facts)
    if (f.type === "message_sent" && f.payload.how === "prompt" && num(f.payload.at))
      sends.push([f.payload.at, (f.payload.words as string) || (f.payload.text as string) || ""]);
  let sent: number | null = null;
  for (const [at, w] of sends)
    if (sayOf(w) === sayOf(said) && at <= failedAt && (sent === null || at > sent)) sent = at;
  const start = sent !== null ? sent : after;
  if (start === null) return [false, false];
  let end = until;
  for (const [at] of sends) if (at > start && at < end) end = at;
  const kept = stopsAt.some((s) => start <= s && s < end);
  const waiting = new Set<unknown>();
  for (const f of facts) {
    const at = f.payload.at;
    if (f.type === "message_queued" && num(at) && start <= at && at <= failedAt) waiting.add(f.payload.queued ?? null);
    else if (f.type === "message_withdrawn" && !(num(at) && at > failedAt)) waiting.delete(f.payload.queued ?? null);
  }
  return [kept, waiting.size > 0];
}

/** Whether the user's message of row `row` was stored again as a newer row (data.py's `sent_again`). */
export function sentAgain(s: Store, row: number, words: string): boolean {
  let k = 0;
  while (k < s.users.length && s.users[k].row <= row) k++;
  for (const m of s.users.slice(k, k + AGAIN_READ))
    if (m.kind === Kind.USER && sayOf(m.words) === sayOf(words)) return true;
  return false;
}

export interface WithdrawnRead {
  said: string | null;
  said_row: number | null;
  reached: string | null;
  kept: boolean;
  queued: boolean;
  again: boolean;
  failed: boolean;
}

/** The calls hung up on whose events ag withdrew, by their read (data.py's `withdrawn_reads`). */
export function withdrawnReads(s: Store, stopsAt: number[]): Map<number, WithdrawnRead> {
  const out = new Map<number, WithdrawnRead>();
  for (const w of [...s.withdrawn].filter((w) => w.read !== null).sort((a, b) => a.row - b.row)) {
    let r = out.get(w.read!);
    if (!r) {
      r = { said: null, said_row: null, reached: null, kept: false, queued: false, again: false, failed: false };
      out.set(w.read!, r);
    }
    const u = s.userAt.get(w.row);
    if (u && u.kind === Kind.USER && strip(u.words || "")) {
      r.said = strip(u.words || "");
      r.said_row = w.row;
    }
  }
  if (!out.size) return out;
  const least = Math.min(...out.keys());
  const failedAt = new Map<number, number | null>();
  for (const f of s.of("call_failed")) {
    if (f.read === null || f.read < least) continue;
    const r = out.get(f.read);
    if (r) {
      r.failed = true;
      if (!failedAt.has(f.read)) failedAt.set(f.read, f.at);
      if (f.payload.status === HUNG_UP && f.payload.reached) {
        r.reached = f.payload.reached as string;
        r.kept = f.payload.reached === "text";
      }
    }
  }
  const facts = [...out.values()].some((r) => r.said) ? s.newest(ESC_FACTS, FACTS_READ) : [];
  for (const [read, r] of out) {
    const k = s.readIndex(read);
    const began = k >= 0 ? s.readAts[k] : null;
    const next = s.readAfter(read);
    const until = (next < s.readIds.length ? s.readAts[next] : null) || Infinity;
    let kept: boolean;
    if (r.said) {
      r.again = sentAgain(s, r.said_row!, r.said);
      const got = onEsc(facts, stopsAt, r.said, failedAt.get(read) || until, began, until);
      r.queued = got[1];
      kept = got[0] || r.queued;
    } else kept = began !== null && stopsAt.some((x) => began <= x && x < until);
    r.kept = r.kept || kept;
  }
  return out;
}

/** The rows of the conversation left out (files.py's `_kept`): withdrawn and not the agent's own -- every one withdrawn
 * with no read, and of a call that took its message back (said, failed, not kept or sent again) its rows from the
 * message on. As (row -> left out), by the withdrawn rows; the agent's own are told apart by their type, as read. */
export function leftOutRows(s: Store, stopsList: Stop[]): Set<number> {
  const out = new Set<number>();
  if (!s.withdrawn.length) return out;
  const back = withdrawnReads(
    s,
    stopsList.filter((x) => x.kind === "interrupted").map((x) => x.at),
  );
  const taken = new Map<number, number>();
  for (const [read, w] of back) if (w.said && w.failed && (!w.kept || w.again)) taken.set(read, w.said_row!);
  for (const w of s.withdrawn) {
    if (w.read === null) out.add(w.row);
    else if (taken.has(w.read) && w.row >= taken.get(w.read)!) out.add(w.row);
  }
  return out;
}

/** The message the harness put back in its box, stopped (Esc) before any of its answer came (data.py's `taken_back`):
 * [{text, at, since}, null], or [null, when to look again], or [null, null]. */
export function takenBack(s: Store, rec: HarnessRecord, now: number): [Obj | null, number | null] {
  const last = s.newestReads(2);
  const r = last[0];
  if (!r) return [null, null];
  const failed = s.of("call_failed").find((f) => f.read === r.id);
  if (!failed || failed.payload.status !== HUNG_UP) return [null, null];
  const got = withdrawnReads(s, interrupts(rec)).get(r.id);
  if (!got || !got.said || got.kept) return [null, null];
  const since = last.length > 1 ? last[1].at : null;
  if (got.reached === "nothing") return [{ text: got.said, at: r.at || now, since }, null];
  if (!rec.followed) return [null, null];
  let at: number | null = null;
  for (const f of s.of("call_failed")) if (f.read === r.id && f.at !== null && (at === null || f.at > at)) at = f.at;
  at = at || r.at || now;
  if (now - at < TAKEN_SECONDS) return [null, at + TAKEN_SECONDS];
  return [{ text: got.said, at, since }, null];
}

/** An opening (a message sent to an agent at rest, not stored yet) a stop key in its terminal cut off before the
 * harness recorded anything of it (chat.ts's view, from the agent's own now): its box empty -- the opening stopped,
 * Interrupted -- or holding the message -- taken back, the opening gone: [the opening as it is now, the take-back]. */
export function stopOn(opening: Obj | null, now: AgentNow | null): [Obj | null, Obj | null] {
  const stop = now?.terminal?.stopped_at ?? null,
    box = now?.terminal?.box ?? null;
  if (opening === null || opening.seen || !stop || stop <= (opening.began as number)) return [opening, null];
  if (box === "empty")
    return [
      { ...opening, unseen: false, stopped: { kind: "interrupted", at: stop, text: null, status: null, reason: null } },
      null,
    ];
  if (box === "holds") return [null, { text: opening.text, at: stop, cid: opening.cid ?? null, since: opening.began }];
  return [opening, null];
}
