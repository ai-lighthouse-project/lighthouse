// A first read's turns before what Chat draws whole, held by their messages alone (step 36's step 2, (B); agent.ts's
// `drawn`, `extend`): the user's messages kept as the passes read them, and the carry that holds the turns before a
// row so.
import { carried, pass, type Carry, type Head, type Ev } from "./heads.ts";
import { contextOf, keptBy } from "./pass-input.ts";
import type { Store } from "./store.ts";

/** The user's messages kept, as the passes read them (the context's left out: `leftOut`, when already made). */
export function usersOf(store: Store, leftOut: Set<number> = contextOf(store).leftOut): Ev[] {
  const kept = keptBy(leftOut);
  return store.users
    .filter((u) => kept(u.row, "user_message"))
    .map((u) => ({
      row: u.row,
      type: "user_message",
      at: u.at,
      parts: u.said.map((t, k) => ({
        kind: "text",
        role: "user",
        text: t,
        ...(k === 0 && u.sender ? { sender: u.sender } : {}),
      })),
      stored: u.kind && u.words !== null ? [u.kind, u.words] : null,
    }));
}

/** The turns before `row` held by their messages alone (a bare carry), and the events `conv` from it on read whole.
 * `opened`: the messages known begin after the session's first (a turn before them: heads.ts's givenAsRow). */
export function bareTo(
  store: Store,
  conv: Ev[],
  row: number,
  opened = false,
  users: Ev[] = usersOf(store),
): { carry: Carry; conv: Ev[] } {
  const ctx = contextOf(store);
  const { left } = pass(
    { ...ctx, stops: [], sent: [] },
    users.filter((u) => u.row! < row),
    null,
    false,
    opened,
  );
  const leftOut = [...ctx.leftOut].filter((r) => r <= row).sort((a, b) => a - b);
  return { carry: { ...carried(null, left, row, leftOut), bare: true }, conv: conv.filter((e) => e.row! >= row) };
}

/** Whether `carry` holds no turn, at a row none of the events `conv` has, no message of the user's (`users`) before it:
 * what a first read before the session's first message kept before (Chat opened on a new actor as its harness starts:
 * agent.ts's #bare now carries none there). Its turns are read whole from that row, which no later event has -- a row
 * is the database's, every channel's -- so every turn was held back, the view left with none: none carried instead,
 * the first message opening turn 0 as it comes. */
export function carriesNothing(carry: Carry | null, conv: Ev[], users: { row: number }[]): boolean {
  if (!carry?.bare || carry.heads.length) return false;
  return !conv.some((e) => e.row === carry.row) && !users.some((u) => u.row < carry.row);
}

type TurnCount = { calls: number; replied: boolean };

/** The rows of the turns held by their messages alone among the latest `window` with nothing counted yet: what
 * the agent layer's turn_counts is asked for (keep.ts), with the row the turns read whole begin at. */
export function countsWanted(
  c: Carry,
  from: number,
  to: number,
  counts: ReadonlyMap<number, TurnCount>,
): { starts: number[]; end: number } | null {
  const rows = c.heads
    .slice(from, to)
    .map((h) => h.row_id)
    .filter((r): r is number => r !== null);
  if (!rows.length || rows.every((r) => counts.has(r))) return null;
  const next = c.heads.slice(to).find((h) => h.row_id !== null);
  return { starts: rows, end: next?.row_id ?? c.row };
}

/** The turns, each held by its message alone (a bare carry's) said so (`bare`), with what it did where counted. */
export function countedHeads(turns: Head[], carry: Carry | null, counts: ReadonlyMap<number, TurnCount>): Head[] {
  if (!carry?.bare) return turns;
  for (let k = 0; k < carry.heads.length && k < turns.length; k++) {
    const h = turns[k];
    h.bare = true;
    const c = h.row_id === null ? undefined : counts.get(h.row_id);
    h.calls = c?.calls ?? 0;
    if (c) h.replied = c.replied;
    else delete h.replied;
  }
  return turns;
}
