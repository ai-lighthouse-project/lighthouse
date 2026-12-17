// What the conversation shows now: the server's view of it (types.ts's ChatView, chat_view.py's), and the page's own sends
// the view does not have yet (the feed's `mine`: the platform has each from the moment it is sent, so a send is in the
// view a moment later, by its id). Nothing here matches messages by their words or times: the view did that once.
import type { ChatFeed, Current, Opening, Reply, Turn, Waits } from "./types";

/** The states of a turn at work: a message sent from here waits for the agent's next step. */
export const AT_WORK: ReadonlySet<string> = new Set(["opening", "working", "asking"]);

/** The turns: the view's -- before it has come for this actor, the page's files feed's, drawn with no state; none before
 * either has come (an actor shown for the first time, or the page's first draw after a reload: Chat says "Loading…").
 * Each as the panel draws it (`unfold`). */
export function turnsOf(feed: ChatFeed): Turn[] {
  const turns = feed.view?.turns ?? feed.data?.turns ?? [];
  if (!turns.some(holdsOutlined)) return turns;
  let got = UNFOLDED.get(turns);
  if (!got) UNFOLDED.set(turns, (got = turns.map(unfold)));
  return got;
}

/** What the view sends in the place of a run of a turn's replies read as outlines (step 36's (B): @lighthouse/turns'
 * outline.ts `foldOutlined` -- the far part of a long latest turn, its words not read): what each of them is, and how
 * many -- {kind, after, n, steps: [[its kind, message type, sender, id], how many]}. */
export const OUTLINED = "outlined";
type Steps = [Reply, number][];
const holdsOutlined = (t: Turn): boolean => (t.replies || []).some((r) => r.kind === OUTLINED);
const UNFOLDED = new WeakMap<Turn[], Turn[]>();
const UNFOLDED_TURN = new WeakMap<Turn, Turn>();

/** A turn as the panel draws it: each run of replies the view sent outlined put back as as many replies, each its
 * kind, type and sender alone, said so (`outline`) -- counted and folded behind its + as the steps they stand for, and
 * never drawn: its turn read whole first (Turn.tsx). A turn with none, as it is. */
export function unfold(t: Turn): Turn {
  if (!holdsOutlined(t)) return t;
  let got = UNFOLDED_TURN.get(t);
  if (got) return got;
  const replies = (t.replies || []).flatMap((r): Reply[] => {
    if (r.kind !== OUTLINED) return [r];
    const o = r as unknown as { after?: number; steps?: Steps };
    return (o.steps || []).flatMap(([s, n]) =>
      Array.from({ length: n }, () => ({ ...s, after: o.after ?? 0, outline: true }) as unknown as Reply),
    );
  });
  UNFOLDED_TURN.set(t, (got = { ...t, replies }));
  return got;
}

/** Whether a reply is one the view sent outlined (`unfold`): its words not read, drawn once its turn is read whole. */
export const isOutline = (r: Reply | null | undefined): boolean => !!r && (r as { outline?: boolean }).outline === true;

/** Whether a turn holds replies the view sent outlined (`unfold`). */
export const isOutlined = (t: Turn | null | undefined): boolean => !!t && (t.replies || []).some(isOutline);

/** The turn sent and not stored yet: the view's; else a send from here the view does not have yet, while the actor is
 * not at work (at work, it waits). Null: none. */
export function openingOf(feed: ChatFeed): Opening | null {
  const v = feed.view;
  if (v?.opening) return v.opening;
  if (v && AT_WORK.has(v.current.state)) return null;
  const m = feed.mine[0];
  return m ? { text: m.text, cid: m.cid, began: m.at / 1000, seen: false, unseen: false } : null;
}

/** The latest turn's state: the view's -- opening, for a send from here it does not have yet that opens the turn. Null
 * before the view has come (and nothing sent from here). */
export function currentOf(feed: ChatFeed): Current | null {
  const v = feed.view;
  if (!v?.opening && openingOf(feed))
    return { state: "opening", turn: "opening", doing: null, failing: null, asking: null, stopped: null };
  return v ? v.current : null;
}

/** What waits for the agent's next step: the view's, and the sends from here it does not have yet, but one opening a
 * turn. */
export function waitsOf(feed: ChatFeed): Waits[] {
  const opening = openingOf(feed);
  const mine = feed.mine.filter((m) => m.cid !== opening?.cid);
  return [...(feed.view?.waiting ?? []), ...mine.map((m): Waits => ({ text: m.text, cid: m.cid, how: "chat" }))];
}

/** Every send's id the view has: in a turn, opening one, waiting, taken back, or not sent. */
export function cidsOf(view: ChatFeed["view"]): Set<string> {
  const out = new Set<string>();
  if (!view) return out;
  const add = (cid?: string | null) => {
    if (cid) out.add(cid);
  };
  for (const t of view.turns) {
    add(t.cid);
    for (const m of t.more || []) add(m.cid);
  }
  add(view.opening?.cid);
  for (const w of view.waiting) add(w.cid);
  add(view.taken_back?.cid);
  for (const u of view.unsent ?? []) add(u.cid);
  return out;
}

/** What the line under the turn at work says while it is at work, neither thinking, retrying nor stopping: where it
 * runs a call, that call (Working's `doing`). */
export const WORKING = "Working…";

/** What the line under the turn at work says it does: the Esc sent for it, its calls retried, thinking, at work. */
export const nowWords = (cur: Current | null, t: Turn | null, interrupting: boolean): string =>
  interrupting
    ? "Interrupting…"
    : cur?.failing
      ? "Retrying…"
      : (cur?.doing ?? t?.now)?.kind === "thinking"
        ? "Thinking…"
        : WORKING;

/** The turn picked, its files and commands shown at the left -- the latest, unless one is. */
export const pickedOf = (feed: ChatFeed, turns: Turn[]): number | null =>
  feed.picked ?? (turns.length ? turns.length - 1 : null);
