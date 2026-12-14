// The lines under a working turn kept a while: what they say the agent does ("Thinking…", "Working…", "Running:" and its
// call) and the turn's end each stay at least `statusHold.ms` once shown, so a step that comes and goes in a blink is no
// flash there. When that is up, what the agent does then shows: what came and went meanwhile is passed over, so the
// lines are never further behind than that. What the reader did (an Esc: "Interrupting…"), what asks them, a stop, a
// turn begun and another turn show at once.
import { useEffect, useState } from "react";
import type { CallRun } from "./types";

/** How long a status stays once shown, in ms -- 0: none kept (tests that do not look at it set so). */
export const statusHold = { ms: 500 };

/** A call by what names it: its id, or its words where it has none. */
export const callKey = (c: { id?: string | null; text: string }): string => c.id || c.text;

/** What the lines under the latest stored turn say: at work (`live`), what it does (`now`), the call it runs. */
export interface Said {
  turn: number;
  live: boolean;
  now: string;
  /** the call it runs, as it was when first said; its place among the turn's calls (-1: none) */
  call: CallRun | null;
  ci: number;
}

export const sameSaid = (a: Said, b: Said): boolean =>
  a.turn === b.turn &&
  a.live === b.live &&
  a.now === b.now &&
  a.ci === b.ci &&
  (a.call && b.call ? callKey(a.call) === callKey(b.call) : a.call === b.call);

/** Whether `next` shows at once, not after what shows has had its time: another turn, the turn at work begun, the
 * reader's Esc, and the turn no longer at work but for its end (`ended`: done) -- a question, a stop, a message opening. */
export const atOnce = (shown: Said, next: Said, ended: boolean, interrupting: boolean): boolean =>
  next.turn !== shown.turn || (next.live && !shown.live) || interrupting || (!next.live && !ended);

/** `value` as shown: once shown, kept `statusHold.ms` before another takes its place -- unless `now(shown, value)` says
 * at once. `same`: whether two say the same (a newer copy of what shows does not start its time again). */
export function useHeld<T>(value: T, same: (a: T, b: T) => boolean, now: (shown: T, value: T) => boolean): T {
  const ms = statusHold.ms;
  const [held, hold] = useState({ shown: value, free: ms <= 0, n: 0 });
  let shown = held.shown;
  if (!same(shown, value) && (held.free || ms <= 0 || now(shown, value))) {
    hold({ shown: value, free: ms <= 0, n: held.n + 1 });
    shown = value;
  }
  // its time up: free to give way (what shows then, the next draw's)
  const { n, free } = held;
  useEffect(() => {
    if (free || ms <= 0) return;
    const id = setTimeout(() => hold((h) => (h.n === n ? { ...h, free: true } : h)), ms);
    return () => clearTimeout(id);
  }, [n, free, ms]);
  return shown;
}

/** The held call's latest copy: the turn's latest call (`last`) while it is that call -- running, or run and how it
 * went -- else the latest seen of it; `known` false where it was last seen running and is no more the latest (how it
 * went not seen). */
export function useCallNow(
  held: CallRun | null,
  last: CallRun | null | undefined,
): { c: CallRun; known: boolean } | null {
  const [seen, see] = useState<CallRun | null>(null);
  const cur = held && last && callKey(last) === callKey(held) ? last : null;
  if (cur && cur !== seen) see(cur);
  if (!held) return null;
  if (cur) return { c: cur, known: true };
  const copy = seen && callKey(seen) === callKey(held) ? seen : held;
  return copy.running ? { c: { ...copy, running: false }, known: false } : { c: copy, known: true };
}
