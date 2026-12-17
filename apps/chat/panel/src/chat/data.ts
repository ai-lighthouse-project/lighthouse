// What Chat shows of each actor, as Chat's own stream of it says it (watch.ts: the system tier's agents.view, through the
// page's `lighthouse`): the server's view of its conversation (`chat`: chat_view.py's view, application_layer/server/
// CHAT_VIEW.md), and the actor as the home lists it (`actor`: its session, its state, what it asks, what Esc took back),
// by the actor's key; and the harnesses' facts (`harnesses`: their labels, what each says it asks and stopped with), the
// home's. The one place its turns come from once the stream has sent them (`turnsOf`); the files and commands of a turn
// are fetched beside it (files.ts), when a view says the turns moved on. Kept for the actors shown lately, so one shown
// again is drawn at once as it was last.
import { create } from "zustand";
import type { Actor, ChatView, FilesData, Harnesses, Turn } from "./types";

/** How many actors' views are kept: those shown lately, the one shown last last. */
export const KEPT_ACTORS = 12;

/** A view taken, and which it is: each one taken counts on (`seq`), so the page's change checks compare a number, not
 * the view. `view` null: the server could not make one (its `error`). */
export interface Taken {
  view: ChatView | null;
  seq: number;
}

/** The actor as its stream listed it last, and which (`seq`, as a view's). `actor` null: the home lists no such actor
 * (gone, or an actor of the page's alone): the page's record of it stands. */
export interface Listed {
  actor: Actor | null;
  seq: number;
}

interface ChatData {
  views: ReadonlyMap<string, Taken>;
  records: ReadonlyMap<string, Listed>;
  /** The stream's facts. Undefined before they arrive, null when the stream clears them. */
  harnesses: Harnesses | null | undefined;
  /** how many times a stream sent them: what changes when they do (a pane drawn again) */
  harnessesSeq: number;
  /** the actor's view, as the stream sent it: put last, as the actor shown latest */
  take: (actor: string, view: ChatView | null) => void;
  /** the actor as the home lists it, as the stream sent it */
  list: (actor: string, record: Actor | null) => void;
}

let taken = 0;

/** `m` with `k` set to `v`, put last, the oldest let go of past KEPT_ACTORS (never `k`). */
function keptWith<V>(m: ReadonlyMap<string, V>, k: string, v: V): Map<string, V> {
  const now = new Map(m);
  now.delete(k);
  now.set(k, v);
  for (const old of now.keys()) {
    if (now.size <= KEPT_ACTORS) break;
    if (old !== k) now.delete(old);
  }
  return now;
}

export const useChatData = create<ChatData>()((set) => ({
  views: new Map(),
  records: new Map(),
  harnesses: undefined,
  harnessesSeq: 0,
  take: (actor, view) => set((st) => ({ views: keptWith(st.views, actor, { view, seq: ++taken }) })),
  list: (actor, record) => set((st) => ({ records: keptWith(st.records, actor, { actor: record, seq: ++taken }) })),
}));

/** A view as the stream sends it: none for one the server could not make. */
export const viewOrNone = (got: unknown): ChatView | null => {
  const v = got as (ChatView & { error?: unknown }) | null;
  return v && !v.error && v.current ? v : null;
};

/** The actor's view as last taken; null before one came (or the server could not make it). */
export const viewOf = (actor: string): ChatView | null => useChatData.getState().views.get(actor)?.view ?? null;

/** Which view of the actor's was taken last (0: none yet): what changes when it does. */
export const viewSeq = (actor: string): number => useChatData.getState().views.get(actor)?.seq ?? 0;

/** The actor's turns: its view's -- before one came (the page not streaming: paused), those its files were fetched with. */
export const turnsOf = (actor: string, files: FilesData | null): Turn[] => viewOf(actor)?.turns ?? files?.turns ?? [];

/** Where a conversation's turns are: how many, and how far the latest has got -- the same for turns the same as far as
 * their files and commands go (files.ts compares it to know a turn's files are stale). */
export function stampOf(turns: readonly Turn[]): string {
  const t = turns.length ? turns[turns.length - 1] : null;
  if (!t) return "0";
  return [turns.length, t.row_id, t.end, t.calls ?? 0, (t.replies || []).length, t.program_at].join(":");
}

/** The actor as its stream listed it last (its key on it, as the page's list keys its own); null before one came, or
 * the home lists none such. */
export const recordOf = (actor: string): Actor | null => useChatData.getState().records.get(actor)?.actor ?? null;

/** Which record of the actor's was taken last (0: none yet): what changes when it does. */
export const recordSeq = (actor: string): number => useChatData.getState().records.get(actor)?.seq ?? 0;

/** The actor as Chat draws it: as its own stream lists it -- else, before that has come (or with no stream: a snapshot,
 * the page paused), as the page hands it (`given`). */
export const infoOf = <A extends Actor | null | undefined>(actor: string | null | undefined, given: A): Actor | A =>
  (actor && recordOf(actor)) || given;

/** The harnesses' facts as a stream sent them last -- else as the page's home has them (`given`: a snapshot's, or before
 * any stream sent them). */
export function harnessesOf(given: Harnesses | null = null): Harnesses | null {
  const streamed = useChatData.getState().harnesses;
  return streamed === undefined ? given : streamed;
}

/** Settled once the actor's view has come (now, if it has), and the page has drawn it (a task on). */
export function viewCame(actor: string): Promise<void> {
  return new Promise<void>((done) => {
    const drawn = () => setTimeout(done, 0);
    if (useChatData.getState().views.has(actor)) return drawn();
    const stop = useChatData.subscribe((st) => {
      if (!st.views.has(actor)) return;
      stop();
      drawn();
    });
  });
}
