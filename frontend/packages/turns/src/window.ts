import type { Head } from "./heads.ts";
import { foldOutlined } from "./outline.ts";
import type { Obj } from "./types.ts";

/** How many of a session's latest turns the view gives at first (files.py's WINDOW). */
export const WINDOW = 20;

/** Turns as the view sends them (step 36's (B)): each one's replies made of outlined events -- a first read's, never
 * drawn -- folded to what the panel counts them by (outline.ts's `foldOutlined`). */
export const foldTurns = (turns: Head[]): Head[] =>
  turns.map((t) => {
    const replies = foldOutlined((t.replies as Obj[]) || []);
    return replies === t.replies ? t : { ...t, replies };
  });

/** `out` with only its turns `start` to `stop` -- null: the latest WINDOW, and to the end (files.py's `windowed`);
 * `wake`, when the time alone changes it (none: null), beside it (a View's `wake`). */
export function windowed(
  out: Obj,
  start?: number | null,
  stop?: number | null,
  wake: number | null = null,
  visible = WINDOW,
): Obj {
  const turns = (out.turns as Obj[]) || [];
  const count = turns.length;
  const to = stop === null || stop === undefined ? count : Math.max(0, Math.min(Math.trunc(stop), count));
  const from =
    start === null || start === undefined ? Math.max(0, to - visible) : Math.max(0, Math.min(Math.trunc(start), to));
  const got: Obj = {
    ...out,
    turns: turns.slice(from, to).map((t) => ({ ...t })),
    turns_from: from,
    turns_count: count,
  };
  Object.defineProperty(got, "wake", { value: wake, enumerable: false }); // (not the view's: not sent)
  return got;
}

/** The folded page contains only what its headers draw. Opening one fetches that turn's body. */
export function summarized(out: Obj): Obj {
  const turns = (out.turns as Head[]).map((t) => ({
    n: t.n,
    row_id: t.row_id,
    at: t.at,
    text: t.text,
    kind: t.kind,
    sender: t.sender,
    calls: t.calls,
    bare: true,
    replied: Boolean(t.replied || t.replies.length),
    replies: [],
  }));
  return {
    turns,
    turns_from: out.turns_from,
    turns_count: out.turns_count,
    source: out.source,
    history_revision: out.history_revision,
  };
}
