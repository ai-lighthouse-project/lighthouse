// The conversation, at the right of the Chat view: each of the user's messages a turn, and under it the agent's (Turn).
// The latest turns are drawn, with earlier ones loaded a few at a time as the reader scrolls past the top (pull.ts).
// The previous two answered turns stay open while the latest is running. Once it ends, the older of those two folds,
// unless the reader's setting or choice keeps it open. The server's view (view.ts) supplies the turn's state.
//
// React Virtuoso's scroller is the conversation (.fl-talk), each turn has an item box (.fl-item), the header (.fl-top)
// counts the turns not drawn, and the footer (.fl-foot) shows the avatar. An opening takes the same item before and
// after the harness records it. The list shows the turns in sight and OVERSCAN_PX above and below them, leaving a
// conversation of a few screens whole, so the browser's find reads all of it; a longer one only around where the reader
// is. Each item draws its turn from the feed (TurnItem), so a draw of the page changes the turns in place, and the list
// itself only as turns come or are pulled in. Those pulled in are put before the first (firstItemIndex: the first one's
// number), the reader's place kept (pull.ts's drawnAbove, to the pixel); a turn picked, or the end, is brought into view
// at once where it is drawn, by scrollToIndex where it is not. Not its followOutput: it follows the end by its own
// at-bottom, which a turn growing turns false and its next draw acts on -- undoing a turn kept in place by a click
// (keepTurn) -- where the end is followed by the reader's last scroll (follow.ts), as each turn's box and the footer
// change size: a turn added, a reply streaming in, a turn growing in, alike.
import {
  createContext,
  memo,
  use,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from "react";
import { Virtuoso, type ItemProps, type VirtuosoHandle } from "react-virtuoso";
import { plural } from "@galaxia/ui/format";
import { Measured, OVERSCAN_PX, holdHeight } from "@galaxia/ui/lists";
import { TurnBoundary } from "./Boundary";
import { Bubble } from "./Bubble";
import { PAGE, fetchEarlier, isStub, loadedAfter, reservedHeight } from "./earlier";
import { useChat } from "./context";
import { followContent, followEnd, placeAt, placed, unfollow } from "./follow";
import { OpenedTurn } from "./Pending";
import { drawn, drawnAt, holdTurn, keepHeld, reachedTop } from "./pull";
import { TURNS_SHOWN, foldsOf, onPage, shownOf } from "./store";
import { Turn, type TurnPlace } from "./Turn";
import type { ChatFeed, Opening, Turn as TurnData } from "./types";
import { AT_WORK, currentOf, nowWords, openingOf, turnsOf, WORKING } from "./view";
import { atOnce, sameSaid, useHeld, type Said } from "./hold";
import { Done, Status } from "./Working";

/** The most turns put on the page as the list is made, before it has measured its box: all of an ordinary one. */
const DRAWN_AT_FIRST = 60;
/** Above each turn, in its item box (files-view.css's .fl-item): a turn picked is brought to its own top, not its box's. */
const TURN_GAP = 2;

/** What each part of the list reads of this draw, beside the feed (ChatContext): where each turn is, and the list's own. */
interface Drawing {
  placeOf: (t: TurnData) => TurnPlace;
  /** the first turn of the list's, and the first on the page: the same but for the frame after earlier turns are pulled
   * in, which Virtuoso puts on the page on the next */
  first: number;
  firstDrawn: number;
  setFirstDrawn: (n: number) => void;
  opening: Opening | null;
  interrupting: boolean;
}
const DrawingContext = createContext<Drawing | null>(null);
const useDrawing = () => use(DrawingContext)!;

export function Turns({ talkRef, interrupting }: { talkRef: RefObject<HTMLDivElement | null>; interrupting: boolean }) {
  const { feed, folds } = useChat();
  const turns = turnsOf(feed),
    cur = currentOf(feed),
    opening = openingOf(feed),
    lastStored = turns.length - 1,
    last = opening ? turns.length : lastStored;
  // the first turn drawn (the mount's, as the page drew it; the latest few until it has)
  const first = Math.min(folds.first ?? Math.max(0, turns.length - TURNS_SHOWN), last);
  const latestStored = turns[lastStored];
  const latestAtWork = cur?.turn === lastStored && AT_WORK.has(cur.state);
  // A message, thought or call qualifies a turn, including one read by its header alone. The current turn counts
  // once it ends, and stays counted if the agent later wakes up in that same turn.
  const answered = turns.filter(
    (t) => (!latestAtWork || t !== latestStored) && ((t.replies || []).length || t.calls || t.replied),
  );
  const cutoff = answered.at(-2)?.n ?? 0;
  const row = latestStored?.row_id;
  const [foldedThrough, setFoldedThrough] = useState({ n: lastStored, row, cutoff, work: latestAtWork, moved: 0 });
  const sameTurn = foldedThrough.n === lastStored && foldedThrough.row === row;
  const foldsAt = sameTurn ? Math.max(foldedThrough.cutoff, cutoff) : cutoff;
  // the folds moved on under the reader -- the latest turn ended, or another came -- and not as the turns were read:
  // counted, so a turn then due to fold is left whole while it is in sight (Turn.tsx)
  const watched = (sameTurn && foldedThrough.work && !latestAtWork) || lastStored === foldedThrough.n + 1;
  const moved = foldedThrough.moved + (watched && foldsAt > foldedThrough.cutoff ? 1 : 0);
  if (!sameTurn || foldedThrough.cutoff !== foldsAt || foldedThrough.work !== latestAtWork)
    setFoldedThrough({ n: lastStored, row, cutoff: foldsAt, work: latestAtWork, moved });
  // what the lines under the latest turn say -- at work (asking: what it asks shows, not the actor at work), what it
  // does, the call it runs -- each kept a while once shown, the turn's end too (hold.ts)
  const atWork = !opening && !!latestStored && cur?.state === "working";
  const words = atWork ? nowWords(cur, latestStored, interrupting) : "";
  const runs = atWork && words === WORKING && latestStored.last?.running ? latestStored.last : null;
  const said = useHeld<Said>(
    { turn: lastStored, live: atWork, now: words, call: runs, ci: runs ? (latestStored.calls || 0) - 1 : -1 },
    sameSaid,
    (shown, next) => atOnce(shown, next, cur?.state === "done", interrupting),
  );
  const placeOf = (t: TurnData): TurnPlace => {
    const latest = t.n === lastStored && !opening;
    const live = latest && said.live;
    return {
      live,
      done: latest && !live && (cur?.state === "done" || cur?.state === "stopped"),
      folds: foldsAt,
      moved,
      opened: !!opening,
      began: live ? (t.began ?? t.at ?? undefined) : undefined,
      // a call under way is drawn above, as the turn's latest call: the line under it only says the agent works
      now: live ? said.now : "",
      call: live ? said.call : null,
      callAt: live ? said.ci : -1,
      failing: live ? (cur?.failing ?? null) : null,
      stopped: t.stopped || (latest && cur?.state === "stopped" ? (cur.stopped ?? null) : null),
    };
  };
  // the list's items: the turns' numbers, the same array until turns come or are pulled in
  const items = useMemo(() => Array.from({ length: last - first + 1 }, (_, i) => first + i), [first, last]);
  const [firstDrawn, setFirstDrawn] = useState(first);
  const list = useRef<VirtuosoHandle>(null);
  const at = useRef({ first, last });
  useLayoutEffect(() => {
    at.current = { first, last };
  });
  useShown(feed, talkRef, list, at);
  useSent(feed, talkRef, list, last);
  // the same from draw to draw: Virtuoso takes another as its scroller made again. Kept where the reader has it (follow.ts):
  // a turn not drawn brought where it was, as a turn picked is (toTurn)
  const key = feed.key;
  const [talk, setTalk] = useState<HTMLDivElement | null>(null);
  const scroller = useCallback(
    (n: HTMLElement | Window | null) => {
      if (!(n instanceof HTMLDivElement)) return;
      followEnd((talkRef.current = n), key, (turn, y) => bringTurn(n, list.current, turn, y, at.current.first));
      holdHeight(n); // (Safari's: @galaxia/ui's lists.tsx)
      setTalk(n); // (what is pinned over its top reads it: Pinned)
    },
    [talkRef, key],
  );
  return (
    <DrawingContext value={{ placeOf, first, firstDrawn, setFirstDrawn, opening, interrupting }}>
      <Pinned talk={talk} go={(n) => talk && toTurn(talk, list.current, n, at.current.first)} />
      <Measured>
        <Virtuoso
          ref={list}
          scrollerRef={scroller}
          className="fl-talk fl-list"
          tabIndex={undefined} // no tab stop of its own, as the box had none
          data={items}
          firstItemIndex={first}
          computeItemKey={keyOf}
          itemContent={turnItem}
          initialItemCount={items.length <= DRAWN_AT_FIRST ? items.length : 0}
          increaseViewportBy={OVERSCAN_PX}
          atTopStateChange={reachedTop}
          components={PARTS}
        />
      </Measured>
    </DrawingContext>
  );
}

/** How much of a turn is left under the conversation's top for its message to be pinned there still. */
const PIN_LEFT_PX = 56;

/** The turn the reader is in with its own message scrolled out above the conversation's top (`talk`): the first drawn
 * whole that crosses the top, enough of it left below; none while its message, or a turn's start, is in sight there. */
export function pinnedTurn(talk: HTMLElement): number | null {
  const top = talk.getBoundingClientRect().top;
  for (const t of talk.querySelectorAll<HTMLElement>(".fl-item > .fl-turn:not(.folded)")) {
    const r = t.getBoundingClientRect();
    if (r.bottom <= top + PIN_LEFT_PX) continue;
    const head = t.querySelector<HTMLElement>(":scope > .fl-head");
    if (r.top >= top || !head || head.getBoundingClientRect().bottom > top) return null;
    return Number(t.id.slice("fl-turn-".length));
  }
  return null;
}

/** Over the conversation's top, taking no room of it: the message of the turn the reader is in, once its own is scrolled
 * out above (pinnedTurn) -- cut to two lines; a click brings the turn's start (`go`). Read as the reader scrolls and as
 * the box changes size, once a frame. */
function Pinned({ talk, go }: { talk: HTMLDivElement | null; go: (n: number) => void }) {
  const { feed } = useChat();
  const [n, setN] = useState<number | null>(null);
  useEffect(() => {
    if (!talk) return;
    let frame = 0;
    const read = () => {
      frame = 0;
      setN(pinnedTurn(talk));
    };
    const ask = () => {
      frame ||= requestAnimationFrame(read);
    };
    talk.addEventListener("scroll", ask, { passive: true });
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(ask);
    sized?.observe(talk);
    ask();
    return () => {
      talk.removeEventListener("scroll", ask);
      sized?.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [talk]);
  const t = n === null ? undefined : turnsOf(feed)[n];
  return (
    <div className="fl-pin-at">
      {t && !isStub(t) ? (
        <div className="fl-pin" data-turn={t.n}>
          <Bubble
            text={t.text}
            kind={t.kind}
            sender={t.sender}
            head
            button
            title="Go to this turn's start"
            onClick={() => go(t.n)}
          />
        </div>
      ) : null}
    </div>
  );
}

/** A turn, an item of the list: drawn from the feed by its number, as the feed changes (the list's items do not). */
const TurnItem = memo(function TurnItem({ n }: { n: number }) {
  const { feed } = useChat();
  const { placeOf, first, setFirstDrawn, opening, interrupting } = useDrawing();
  useLayoutEffect(() => drawnAt(n), [n]); // a turn pulled in or picked: the one held put where it is to be (pull.ts)
  useLayoutEffect(() => {
    if (n === first) setFirstDrawn(n);
  }, [n, first, setFirstDrawn]);
  const turns = turnsOf(feed),
    t = turns[n];
  if (!t) return opening && n === turns.length ? <OpenedTurn o={opening} n={n} interrupting={interrupting} /> : null;
  if (isStub(t))
    return <Fetching key={feed.view?.history_revision} actor={feed.key} n={n} to={loadedAfter(turns, n)} />;
  return (
    <TurnBoundary n={t.n} of={t}>
      <Turn t={t} place={placeOf(t)} />
    </TurnBoundary>
  );
});
const turnItem = (_: number, n: number) => <TurnItem n={n} />;

/** A turn not fetched yet (earlier.ts: the view has the latest alone), drawn: loading, its page asked for. */
function Fetching({ actor, n, to }: { actor: string; n: number; to: number }) {
  useLayoutEffect(() => {
    void fetchEarlier(actor, Math.min(n, to - PAGE), to);
  }, [actor, n, to]);
  const h = reservedHeight(actor, n); // (drawn whole before a new revision: its place held as it is read again)
  return (
    <div className="fl-earlier" id={`fl-turn-${n}`} style={h ? { minHeight: h } : undefined}>
      Loading…
    </div>
  );
}
const keyOf = (_: number, n: number) => n;

/** Above the turns: how many earlier ones are not drawn -- said as the first turn is on the page, not a frame before. */
function Top() {
  const { firstDrawn } = useDrawing();
  useLayoutEffect(keepHeld); // the count gone as the first turn came: the turn held put back (pull.ts)
  return (
    <div className="fl-top">
      {firstDrawn ? (
        <div className="fl-earlier">{`${plural(firstDrawn, "earlier turn")} · scroll up for more`}</div>
      ) : null}
    </div>
  );
}

/** Keep one status below the list as an opening becomes a stored turn. */
function Foot() {
  const { feed } = useChat();
  const { placeOf, opening, interrupting } = useDrawing();
  const t = turnsOf(feed).at(-1);
  const place = t && placeOf(t);
  const openingLive = !!opening && !opening.stopped && !opening.unseen && currentOf(feed)?.state !== "asking";
  let status = null;
  if (openingLive || place?.live) {
    const now = openingLive ? nowWords(null, null, interrupting) : (place?.now ?? "");
    status = <Status work={openingLive ? null : t?.work} now={now} />;
  } else if (t && place?.done) {
    status = <Done t={t} />;
  }
  return (
    <div className="fl-foot" ref={watched}>
      {status}
    </div>
  );
}

/** A turn's item box: Virtuoso's, with its class. */
function Item({ children, style, ...at }: ItemProps<number>) {
  return (
    <div
      className="fl-item"
      style={style}
      data-index={at["data-index"]}
      data-item-index={at["data-item-index"]}
      data-known-size={at["data-known-size"]}
      ref={watched}
    >
      {children}
    </div>
  );
}

/** A part of the list -- a turn's box, the footer -- watched as it changes size: the conversation kept at its end, if the
 * reader is there (follow.ts). */
function watched(part: HTMLDivElement | null) {
  const talk = part?.closest<HTMLElement>(".fl-talk");
  if (!part || !talk) return;
  followContent(talk, part);
  return () => unfollow(talk, [part]);
}

const PARTS = { Header: Top, Footer: Foot, Item };

/** The reader put at the end: at once where the last turn is drawn, else as Virtuoso reckons it. */
function toEnd(talk: HTMLElement, list: VirtuosoHandle | null, last: number) {
  placeAt(talk, { end: true });
  if (talk.querySelector(`#fl-turn-${last}`) || !list) {
    talk.scrollTop = talk.scrollHeight;
    placed(talk);
  } else list.scrollToIndex({ index: "LAST", align: "end" });
}

/** Turn `n` put at the top: at once where it is drawn, else as Virtuoso reckons it -- and held there as it is drawn. */
function toTurn(talk: HTMLElement, list: VirtuosoHandle | null, n: number, first: number) {
  const turn = talk.querySelector(`#fl-turn-${n}`);
  if (turn || !list) {
    if (turn) talk.scrollTop += turn.getBoundingClientRect().top - talk.getBoundingClientRect().top;
    placed(talk);
  } else {
    placeAt(talk, { end: false, turn: n, y: 0 });
    bringTurn(talk, list, n, 0, first);
  }
}

/** Turn `n` brought `y` below the top where it is not drawn, as Virtuoso reckons it -- and held there as it is drawn. */
function bringTurn(talk: HTMLElement, list: VirtuosoHandle | null, n: number, y: number, first: number) {
  if (!list || n < first) return;
  holdTurn(talk, n, y);
  list.scrollToIndex({ index: n - first, align: "start", offset: TURN_GAP - y });
}

/** The turn shown brought into view, once each time one is shown: the latest at its end, one picked at its top -- on the
 * frame after the draw, once the page has put the frame where it goes. The latest is shown once, whichever turn it is:
 * a turn come after it is followed where the reader is at the end (follow.ts), and moves nothing where they are not. */
function useShown(
  feed: ChatFeed,
  talkRef: RefObject<HTMLDivElement | null>,
  list: RefObject<VirtuosoHandle | null>,
  at: RefObject<{ first: number; last: number }>,
) {
  useLayoutEffect(() => {
    const shown = shownOf(feed.key, feed.picked),
      folds = foldsOf(feed.key);
    const mine = () => onPage(feed.key); // its frame on the page
    if (folds.getState().shown === shown || !mine()) return;
    requestAnimationFrame(() => {
      if (folds.getState().shown === shown || !mine()) return; // already (keepTurn: kept where the reader had it)
      const talk = talkRef.current,
        p = (drawn.get(feed.key) ?? feed).picked,
        { first, last } = at.current;
      if (!talk?.isConnected || (p !== null && p < first)) return; // not drawn yet
      folds.getState().setShown(shown);
      if (p === null) toEnd(talk, list.current, last);
      else toTurn(talk, list.current, p, first);
    });
  });
}

/** A message sent from here: shown at the end, wherever the reader was. */
function useSent(
  feed: ChatFeed,
  talkRef: RefObject<HTMLDivElement | null>,
  list: RefObject<VirtuosoHandle | null>,
  last: number,
) {
  const sent = feed.mine.length,
    before = useRef(sent);
  useLayoutEffect(() => {
    const n = talkRef.current;
    if (n?.isConnected && sent > before.current) toEnd(n, list.current, last);
    before.current = sent;
  }, [talkRef, list, last, sent]);
}
