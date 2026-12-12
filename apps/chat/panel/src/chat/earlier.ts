// The earlier turns of a long conversation. The server's view of it (data.ts: the stream's `chat`) and a turn's files
// (files.ts) carry its latest turns alone (files.py's WINDOW) -- `turns_from` the first one's number, `turns_count` how
// many there are -- so a long session's pane opens as soon as a short one's. The turns before them are fetched as the
// reader comes to them (Chat's backend's view of those turns: `chat/<agent>?from=&to=`), PAGE at a time, and kept by
// actor for the revision that supplied them. `whole` gives every turn its number, with an unfetched turn shown as a
// loading stub that asks for its page, so the rest of Chat counts and picks turns as it
// did. Pulling earlier turns in (pull.ts) fetches them first (`fetchEarlier`), then draws them.
import { galaxia } from "../core/features";
import { parse } from "../core/model/keys";
import type { Turn } from "./types";

/** How many earlier turns are fetched at once. */
export const PAGE = 20;

/** Each actor's earlier turns fetched, by number. */
const kept = new Map<string, Map<number, Turn>>();
const revisions = new Map<string, string>();
/** Drop bodies and in-flight reads together before drawing the new revision. */
export function takeHistoryRevision(actor: string, revision?: string): void {
  if (revisions.get(actor) === revision) return;
  forgetEarlier(actor);
  if (revision !== undefined) revisions.set(actor, revision);
}

/** The fetches under way, by the actor and the turn they end before. */
const flying = new Map<string, Promise<void>>();
/** What to do once an actor's earlier turns came: its view and files made whole again, and drawn (files-view.ts). */
let cameTo: (actor: string) => void = () => {};
export function onEarlier(fn: (actor: string) => void): void {
  cameTo = fn;
}

/** A turn not fetched yet: its place, drawn as loading. */
export const isStub = (t: Turn | null | undefined): boolean => !!t && (t as { stub?: boolean }).stub === true;

const stub = (n: number): Turn =>
  ({
    n,
    row_id: null,
    at: null,
    text: "",
    replies: [],
    more: [],
    now: null,
    last: null,
    end: null,
    stopped: null,
    calls: 0,
    stub: true,
  }) as unknown as Turn;

/** `turns`, the actor's from turn `from` on (the view's, or its files'), as every one of its turns: those before kept,
 * else stubs. The same array where it has them all. */
export function whole(actor: string, turns: Turn[], from: number | null | undefined): Turn[] {
  const mine = kept.get(actor);
  const withBodies = (t: Turn) => {
    const full = t.bare && mine?.get(t.n);
    return full && !full.bare && full.row_id === t.row_id ? full : t;
  };
  if (!from || from <= 0) return mine?.size ? turns.map(withBodies) : turns;
  const out = new Array<Turn>(from + turns.length);
  for (let n = 0; n < from; n++) out[n] = mine?.get(n) ?? stub(n);
  for (let i = 0; i < turns.length; i++) out[from + i] = withBodies(turns[i]);
  return out;
}

/** The first turn after `n` that is not a stub (`turns.length`: none). */
export const loadedAfter = (turns: readonly Turn[], n: number): number => {
  let m = n + 1;
  while (m < turns.length && isStub(turns[m])) m++;
  return m;
};

/** Whether any of `turns` from `from` to `to` (not including it) is a stub. */
export const missing = (turns: readonly Turn[], from: number, to: number): boolean =>
  turns.slice(Math.max(0, from), Math.max(0, to)).some(isStub);

/**
 * The actor's turns from `from` to `to` (not including it) fetched -- a PAGE at least, ending at `to` -- unless kept;
 * settled once they are kept (and the actor's view made whole with them: `onEarlier`), or the fetch failed (they stay
 * stubs, asked for again as they are drawn).
 */
export function fetchEarlier(actor: string, from: number, to: number): Promise<void> {
  const mine = kept.get(actor);
  while (to > from && mine?.has(to - 1)) to--;
  if (from >= to) return Promise.resolve(); // all kept
  from = Math.max(0, Math.min(from, to - PAGE));
  while (from < to && mine?.has(from)) from++;
  if (from >= to) return Promise.resolve();
  const id = `${actor}\u0000${to}`,
    now = flying.get(id);
  if (now) return now;
  const { group, id: channel } = parse(actor);
  const got = galaxia
    .request(`chat/${encodeURIComponent(channel)}`, undefined, { query: { group, from, to, summaries: 1 } })
    .then((answer) => {
      const a = answer as { turns?: Turn[]; turns_from?: number; history_revision?: string };
      if (flying.get(id) !== got || a.history_revision !== revisions.get(actor)) return;
      const at = a.turns_from ?? from;
      const into = kept.get(actor) ?? new Map<number, Turn>();
      (a.turns ?? []).forEach((t, i) => {
        const old = into.get(at + i);
        if (!old || !t.bare || old.bare || old.row_id !== t.row_id) into.set(at + i, t);
      });
      kept.set(actor, into);
      cameTo(actor);
    })
    .catch(() => {})
    .finally(() => {
      if (flying.get(id) === got) flying.delete(id);
    });
  flying.set(id, got);
  return got;
}

const reads = new Map<string, Promise<void>>();
/** Turn `n` of the actor's conversation, held by its message alone (`bare`: a first read's earlier turns, step 36),
 * read whole: asked of Chat's backend as an earlier page is (`chat/<agent>?from=n&to=n+1`), which resolves its opening row and reads its events.
 * Turns with cross-turn dependencies use replay. The response is kept as fetchEarlier's is.
 * Settled once read, or the ask failed (asked again as the turn is drawn again). */
export function readTurn(actor: string, n: number): Promise<void> {
  const id = `${actor}\u0000${n}`,
    now = reads.get(id);
  if (now) return now;
  const { group, id: channel } = parse(actor);
  const got = galaxia
    .request(`chat/${encodeURIComponent(channel)}`, undefined, { query: { group, from: n, to: n + 1 } })
    .then((answer) => {
      const a = answer as { turns?: Turn[]; turns_from?: number; history_revision?: string };
      if (reads.get(id) !== got || a.history_revision !== revisions.get(actor)) return;
      const at = a.turns_from ?? n;
      const into = kept.get(actor) ?? new Map<number, Turn>();
      (a.turns ?? []).forEach((t, i) => into.set(at + i, t));
      kept.set(actor, into);
      cameTo(actor);
    })
    .catch(() => {})
    .finally(() => {
      if (reads.get(id) === got) reads.delete(id);
    });
  reads.set(id, got);
  return got;
}

/** Whether turn `t` is held by its message alone (step 36): what it did read once asked for (`readTurn`). */
export const isBare = (t: Turn | null | undefined): boolean => !!t && t.bare === true;

/** The earlier turns kept, forgotten: an actor's (its conversation read again from the start), or every one's (tests). */
export function forgetEarlier(actor?: string): void {
  if (actor === undefined) {
    revisions.clear();
    kept.clear();
    flying.clear();
    reads.clear();
  } else {
    revisions.delete(actor);
    kept.delete(actor);
    for (const pending of [flying, reads])
      for (const id of pending.keys()) if (id.startsWith(actor + "\u0000")) pending.delete(id);
  }
}
