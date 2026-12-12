import { type Ev, type Head, pass, turnStarts } from "./heads.ts";
import { orderedEvents } from "./history-range.ts";
import { contextOf, keptBy, sentOf } from "./pass-input.ts";
import { usersOf } from "./bare.ts";
import { FACT_TYPES, type Store } from "./store.ts";
import type { Page, Part } from "./types.ts";

/** Whether parts tie their turn to another, which only the full pass resolves: a subagent started or its report
 * handed back, a task waited on, a skill a call loaded, another agent's message (an answer to one sent before). */
export const linksTurns = (parts: readonly Part[]): boolean =>
  parts.some(
    (p) =>
      p.spawned ||
      p.waited?.length ||
      p.loaded_by ||
      p.said?.kind === "agent_report" ||
      p.said?.kind === "peer_message",
  );

const FACTS = new Set<string>(FACT_TYPES);

/** What a page from the cursor can change of the turns before the latest -- the closed turns, read whole once and
 * kept (`indexed`, and Chat's panel by the history revision):
 * - true: rows read again, the rows withdrawn changed, or an event ties turns together;
 * - "check": the read log, an opening, a record the turns are made with, or a program's earlier rows came -- whether
 *   a closed turn changed is told by `closedState` before and after (`closedChanged`);
 * - false: what it brings is the latest turn's alone: its text and thinking, its calls and their results, a program's
 *   own rows, the records the view reads none of. */
export function historyChange(page: Page, cursor: number, withdrawn: Page["withdrawn"]): boolean | "check" {
  if (JSON.stringify(page.withdrawn ?? []) !== JSON.stringify(withdrawn ?? [])) return true;
  let check = !!page.reads?.length;
  for (const e of page.events) {
    if (e.row <= cursor || linksTurns(e.parts)) return true;
    const rows = e.properties?.program_rows;
    if (e.type === "user_message" || FACTS.has(e.type) || (Array.isArray(rows) && rows.length)) check = true;
  }
  return check ? "check" : false;
}

/** The closed turns as the records make them: `bound`, the latest turn's opening (row and time) -- the turns before it
 * closed; null, no turn yet -- and `key`, what they are made of besides their own events: where each opens and the
 * messages joined to it, whether the latest still opens at `bound`, the stops placed in them, the rows left out of them,
 * the messages they sent and the subagents' reports. */
export interface Closed {
  bound: { row: number; at: number | null } | null;
  key: string;
}

/** `Closed` now: with the latest turn's opening as the records say (`bound` none), or as given (a page's before). */
export function closedState(store: Store, bound?: Closed["bound"]): Closed {
  const ctx = contextOf(store);
  const { starts, more } = turnStarts(usersOf(store, ctx.leftOut), ctx.held, false);
  if (bound === undefined) {
    const last = starts.at(-1);
    bound = last && last.row !== null ? { row: last.row, at: last.at } : null;
  }
  if (!bound) return { bound, key: "" };
  const b = bound;
  const at = starts.findIndex((s) => s.row === b.row);
  const closed = at >= 0 ? at : starts.filter((s) => s.row !== null && s.row < b.row).length;
  const key = JSON.stringify([
    at >= 0,
    starts.slice(0, closed).map((s, n) => [s.row, s.at, s.kind, s.text.length, s.sender ?? null, more.get(n) ?? null]),
    ctx.stops.filter((s) => b.at === null || s.at < b.at),
    [...ctx.leftOut].filter((r) => r < b.row).sort((x, y) => x - y),
    sentOf(store, 0).filter(([r]) => r < b.row),
    ctx.reports,
  ]);
  return { bound, key };
}

/** Whether what a page brought (taken in since `before`, its `closedState` then) changed a closed turn: a program's
 * row before the latest turn's opening, or what the closed turns are made of. */
export function closedChanged(page: Page, before: Closed, store: Store): boolean {
  const b = before.bound;
  if (!b) return false;
  for (const e of page.events) {
    const rows = e.properties?.program_rows;
    if (Array.isArray(rows) && rows.some((r) => typeof r !== "number" || r < b.row)) return true;
  }
  return closedState(store, b).key !== before.key;
}

/** Before a page is taken in: true, it changes a closed turn (`historyChange`); false, it cannot; else the closed
 * turns' state now, to compare with once it is taken in (`historyChanged`). */
export function historyBefore(page: Page, cursor: number, store: Store): boolean | Closed {
  const change = historyChange(page, cursor, store.withdrawn);
  return change === "check" ? closedState(store) : change;
}

/** Whether the page taken in since `was` (`historyBefore`'s) changed a closed turn: a new history revision. */
export const historyChanged = (page: Page, was: boolean | Closed, store: Store): boolean =>
  was === true || (was !== false && closedChanged(page, was, store));

/** A view's closed turns let go -- those read whole (`indexed`) dropped -- under a new history revision. */
export function newRevision(v: { indexed: Map<number, unknown>; historyRevision: string }): void {
  v.indexed.clear();
  v.historyRevision = crypto.randomUUID();
}

/** Reduce a completed turn with both boundaries known. Cross-turn references require the replay pass. */
export function indexedHead(
  store: Store,
  turns: Head[],
  n: number,
  row: number,
  before: number,
  events: Ev[],
): Head | null {
  const ctx = contextOf(store);
  const kept = keptBy(ctx.leftOut);
  const evs = events.filter((e) => kept(e.row, e.type));
  if (evs.some((e) => linksTurns(e.parts))) return null;
  const sent = sentOf(store, row).filter(([r]) => r < before);
  const stops = ctx.stops.filter((s) => turns.findLast((t) => (t.at ?? 0) <= s.at)?.row_id === row);
  const projected = pass({ ...ctx, sent, stops }, orderedEvents(evs), null, true, n > 0).turns;
  if (projected.length !== 1 || projected[0].row_id !== row) return null;
  projected[0].n = n;
  return projected[0];
}
