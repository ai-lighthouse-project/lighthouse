// What Chat shows of each actor it draws, followed through the page's `lighthouse` alone (core/features/lighthouse.ts: DESIGN.md,
// "The end", step 4): two streams for each actor a pane shows, at once and as each changes -- its conversation as Chat's
// backend makes its view of it (`chat`: apps/chat/backend's view, of the agent's events: `chat/<agent>/watch`, frames
// over the panel's own connection, lighthouse.stream), and the system tier's agents.view for the actor as the home lists
// it (`actor`), the harnesses' facts (`harnesses`) and what ag recorded of it (`detail`). Not the page's own stream
// (features/page/stream.ts), which carries the home. Each item kept (data.ts) and drawn: Chat's frame draws itself as
// its view comes (ChatMain.tsx); the rest of the card is drawn with the pane (the host's `redraw`).
//
// The streams are opened as Chat is drawn for an actor (`follow`, from the card: chat.ts) and let go of once no pane
// shows the actor (`settle`, after the draw); its `detail` -- a read of the agent service's each time the agent changes
// -- in a stream of its own, open only while the frame wants it (`detailWhen`: Details, or a view drawing from it,
// shown), and what came of it let go of with it (`onDetail`'s null), so none is drawn stale once it is wanted again; none while the page is not live (paused: its streams closed, as the
// page's are; or a snapshot, no server). One the platform ends (restarting: the connection gone) is opened again a
// second later, as the Terminal's is, from all of it: a new stream starts with the whole view.
import type { LighthouseStream } from "@lighthouse/protocol";
import { patched, PatchError, type Patch } from "@lighthouse/turns/patch";
import { lighthouse } from "../core/features";
import { parse } from "../core/model/keys";
import { useChatData } from "./data";
import { takeChatView } from "./files-view";
import { TURNS_SHOWN } from "./store";
import { P } from "./link";
import { takeLiveReply } from "./LiveReply";
import type { Actor, Harnesses } from "./types";

/** How long after its stream goes an actor shown is followed again. */
export const AGAIN_MS = 1000;

/** What agents.view sends, each item one of these -- and Chat's backend its view (`chat`). */
export interface ViewItem {
  chat?: unknown;
  actor?: Actor | null;
  harnesses?: {
    info?: Harnesses["harness_info"];
    default?: Harnesses["harness_default"];
    available?: Harnesses["harnesses"];
    terminals?: boolean;
  } | null;
  /** what ag recorded of the agent (agents.detail's): Details' and the views' drawing from it -- its own stream's */
  detail?: unknown;
}

/** Where an actor's detail goes as it comes (the frame's: frame/data.ts's detailCame); null: let go of -- what came is
 * kept up to date no more. */
let detailTo: (actor: string, detail: unknown) => void = () => {};
export function onDetail(fn: (actor: string, detail: unknown) => void): void {
  detailTo = fn;
}
/** Whether an actor's detail is wanted now (the frame's: Details, or a view drawing from it, shown); asked as each pane
 * of it is drawn. Till a host says, always. */
let detailWanted: (actor: string) => boolean = () => true;
export function detailWhen(fn: (actor: string) => boolean): void {
  detailWanted = fn;
}
/** Where the harnesses' facts go as they come, beside Chat's own copy (the frame's: whether terminals run here). */
let harnessesTo: (h: NonNullable<ViewItem["harnesses"]>) => void = () => {};
export function onHarnesses(fn: (h: NonNullable<ViewItem["harnesses"]>) => void): void {
  harnessesTo = fn;
}

/** A frame of a backend's stream (lighthouse.stream's): its head, and its bytes (none here). */
interface LighthouseFrame {
  head: Record<string, unknown>;
  data: Uint8Array | null;
}

/** An actor followed: its agents.view stream, its view's from Chat's backend, and its detail's while it is wanted. */
interface Followed {
  actor: LighthouseStream<ViewItem>;
  chat: LighthouseStream<LighthouseFrame>;
  /** agents.view, its `detail` alone: open while the frame wants it (`detailWhen`), else null */
  detail: LighthouseStream<ViewItem> | null;
  reply: LighthouseStream<{ live_reply?: unknown }> | null;
  /** an item of any of them come: kept and drawn, if the actor is still shown */
  take: (item: ViewItem) => void;
  /** one of them ended: all let go of, followed again a second later if the platform ended it */
  ended: (error: unknown) => void;
}
const followed = new Map<string, Followed>();
const enc = encodeURIComponent;

/** The actor's conversation as Chat's backend makes its view of it: at once and as it changes -- frames, the first
 * {view, seq}, each after {patch}: what changed since (@lighthouse/turns' patch.ts). `again`: read whole again, a patch
 * the pane could not take (the backend logs why). */
const chatStream = (group: string, id: string, again?: string): LighthouseStream<LighthouseFrame> =>
  lighthouse.stream(`chat/${enc(id)}/watch`, {
    group,
    visible: String(TURNS_SHOWN),
    ...(again ? { again } : {}),
  }) as unknown as LighthouseStream<LighthouseFrame>;

/** Each actor's view as its stream made it last, by its frames' `seq`: what its next patch is taken on (step 36's 3a). */
const lastView = new Map<string, { seq: number; view: Record<string, unknown> }>();
/** How many times a pane read a view whole again, a patch it could not take (each said on the console, and by the
 * stream asked again to the backend's log). */
let readAgain = 0;
export const viewsReadAgain = (): number => readAgain;

/** A frame of the actor's view's stream taken: a view whole, kept; a patch, taken on the view of its base -- or, on
 * any doubt (no such base, one that does not fit), the view read whole again, never a view a whole one would not be. */
function chatFrame(actor: string, f: Followed, frame: LighthouseFrame): void {
  const head = frame.head || {};
  if ("view" in head) {
    lastView.set(actor, { seq: Number(head.seq ?? 0), view: head.view as Record<string, unknown> });
    f.take({ chat: head.view });
    return;
  }
  if (!("patch" in head)) return;
  const p = head.patch as Patch,
    at = lastView.get(actor);
  let view: Record<string, unknown>;
  try {
    if (!at || at.seq !== p.base)
      throw new PatchError(`a patch on view ${p.base}, the view taken ${at ? at.seq : "none"}`);
    view = patched(at.view, p);
  } catch (err) {
    readWhole(actor, f, String((err as Error).message || err));
    return;
  }
  lastView.set(actor, { seq: p.seq, view });
  f.take({ chat: view });
}

/** The actor's view's stream opened again -- its first frame the view whole -- the one before let go of. */
function readWhole(actor: string, f: Followed, why: string): void {
  readAgain++;
  console.warn(`Chat: ${actor}'s view read whole again: ${why}`);
  lastView.delete(actor);
  const old = f.chat;
  const { group, id } = parse(actor);
  f.chat = chatOf(actor, f, chatStream(group, id, why));
  old.close();
}

/** The actor's view's stream `s`, its frames taken while it is the actor's (`f.chat`), its end the actor's. */
function chatOf(actor: string, f: Followed, s: LighthouseStream<LighthouseFrame>): LighthouseStream<LighthouseFrame> {
  s.on((frame) => {
    if (f.chat === s) chatFrame(actor, f, frame);
  });
  void s.done.then((error) => {
    if (f.chat === s) f.ended(error);
  });
  return s;
}
let settling = false,
  drawing = false;

/** The actors followed now, by their keys (for tests). */
export const followedNow = (): string[] => [...followed.keys()];

/** The pane drawn again with what came, once for what came together. */
function drawSoon(): void {
  if (drawing) return;
  drawing = true;
  queueMicrotask(() => {
    drawing = false;
    P().redraw();
  });
}

/** An item of the actor's stream, kept and drawn. */
export function takeItem(actor: string, item: ViewItem): void {
  const data = useChatData.getState();
  if ("actor" in item) {
    const a = item.actor ? { ...item.actor, key: actor } : null; // keyed, as the page's list keys its own
    data.list(actor, a as Actor | null);
  }
  const { harnesses } = item;
  if (harnesses !== undefined) {
    const facts = harnesses && {
      harness_info: harnesses.info ?? {},
      harness_default: harnesses.default ?? "",
      harnesses: harnesses.available,
    };
    // (counted only as they change: every pane is drawn again when they do)
    if (JSON.stringify(facts) !== JSON.stringify(data.harnesses))
      useChatData.setState((st) => ({ harnesses: facts, harnessesSeq: st.harnessesSeq + 1 }));
    if (harnesses) harnessesTo(harnesses);
  }
  if (item.detail) detailTo(actor, item.detail);
  if ("chat" in item) {
    const { group, id } = parse(actor);
    takeChatView(group, id, item.chat);
  }
  drawSoon();
}

/** The actor (its key) followed, if it is not and the page is live. */
export function follow(actor: string): void {
  const page = P();
  if (!followed.has(actor) && page.live()) open(actor);
  settleSoon();
}

function open(actor: string): void {
  const { group, id } = parse(actor);
  lastView.delete(actor); // (a new stream: its first frame whole)
  const f: Followed = {
    actor: lighthouse.system.agents.view(id, { group, actor: true }) as LighthouseStream<ViewItem>,
    chat: null as unknown as LighthouseStream<LighthouseFrame>, // (chatOf's, below)
    detail: null,
    reply: null,
    take: (item) => {
      if (followed.get(actor) !== f) return;
      // the page paused since, or no pane shows the actor now (its panes closed, no draw since): let go of, not drawn
      if (!P().live() || !P().shownActors().includes(actor)) settle();
      else takeItem(actor, item);
    },
    ended: (error) => {
      if (followed.get(actor) !== f) return; // let go of here
      followed.delete(actor);
      closeAll(actor, f); // (its detail kept as it came till it comes again: drawn as it was meanwhile)
      // ended by the platform (gone: restarting), not refused: followed again, if it is still shown
      if (!error || (error as { kind?: string }).kind === "gone")
        setTimeout(() => {
          if (followed.has(actor)) return;
          if (P().live() && P().shownActors().includes(actor)) open(actor);
          else detailTo(actor, null);
        }, AGAIN_MS);
      else detailTo(actor, null);
    },
  };
  followed.set(actor, f);
  f.actor.on(f.take);
  f.chat = chatOf(actor, f, chatStream(group, id));
  void f.actor.done.then(f.ended);
  detailFollowed(actor, f);
  if (lighthouse.has("agents.live_reply")) followReplies(actor, f);
}

function followReplies(actor: string, f: Followed): void {
  const { group, id } = parse(actor);
  const stream = (f.reply = lighthouse.system.agents.liveReply(id, { group }) as LighthouseStream<{
    live_reply?: unknown;
  }>);
  stream.on((item) => {
    if (f.reply === stream && P().live()) takeLiveReply(actor, item.live_reply);
  });
  void stream.done.then((error) => {
    if (f.reply !== stream) return;
    f.reply = null;
    takeLiveReply(actor, null);
    if (!error || (error as { kind?: string }).kind === "gone")
      setTimeout(() => {
        if (followed.get(actor) === f && P().live()) followReplies(actor, f);
      }, AGAIN_MS);
  });
}

/** The actor's detail followed if the frame wants it now, and let go of -- what came of it with it -- if it does not. */
function detailFollowed(actor: string, f: Followed): void {
  const want = detailWanted(actor);
  if (want && !f.detail) {
    const { group, id } = parse(actor);
    const s = lighthouse.system.agents.view(id, { group, detail: true }) as LighthouseStream<ViewItem>;
    f.detail = s;
    s.on((item) => {
      if (f.detail === s) f.take(item);
    });
    void s.done.then((error) => {
      if (f.detail === s) f.ended(error);
    });
  } else if (!want && f.detail) {
    const s = f.detail;
    f.detail = null; // (first: its end is not the actor's)
    s.close();
    detailTo(actor, null);
  }
}

/** Each of the actor's streams closed (its view's last frame forgotten: a stream opened again starts whole). */
function closeAll(actor: string, f: Followed): void {
  lastView.delete(actor);
  const reply = f.reply;
  f.reply = null;
  reply?.close();
  takeLiveReply(actor, null);
  const d = f.detail;
  f.detail = null;
  f.actor.close();
  f.chat.close();
  d?.close();
}

/** The actors no pane shows let go of (every one, the page not live): after the draw that showed the others. */
function settleSoon(): void {
  if (settling) return;
  settling = true;
  queueMicrotask(() => {
    settling = false;
    settle();
  });
}

/** The actors no pane shows let go of, and what came of their detail; of the rest, each one's detail followed or let go
 * of as the frame wants it now. */
export function settle(): void {
  const page = P(),
    shown = new Set(page.live() ? page.shownActors() : []);
  for (const [actor, f] of followed)
    if (!shown.has(actor)) {
      followed.delete(actor);
      closeAll(actor, f);
      detailTo(actor, null);
    } else detailFollowed(actor, f);
}

/** The actor read once now, the page not live (paused): its view and record as they are, after the reader's own action
 * (a message sent, a question answered), as the page reads its home again then. */
export function readOnce(actor: string): Promise<void> {
  if (followed.has(actor)) return Promise.resolve();
  const { group, id } = parse(actor);
  const s = lighthouse.system.agents.view(id, { group, actor: true }) as LighthouseStream<ViewItem>;
  const record = new Promise<void>((done) => {
    s.on((item) => {
      takeItem(actor, item);
      if ("actor" in item) {
        s.close();
        done();
      }
    });
    void s.done.then(() => done());
  });
  const view = lighthouse
    .request(`chat/${enc(id)}`, undefined, { query: { group } })
    .then((v) => takeItem(actor, { chat: v }))
    .catch(() => {});
  return Promise.all([record, view]).then(() => {});
}
