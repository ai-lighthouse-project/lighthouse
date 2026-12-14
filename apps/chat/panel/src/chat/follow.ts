// The conversation kept where the reader has it, whatever happens to its box: at its end, or with the turn at its top
// where it was -- as the box changes size (the window made shorter or narrower, the files and commands opened beside
// it, the message box grown with what is typed), is hidden and shown again (its pane out of sight while another screen
// tab shows, a file shown beside it in a narrow window), or is taken from the page and put back (another actor shown in
// its pane, its pane minimized: the box is kept, and a box put back on the page starts at its top). The page follows
// the end only when it draws (frame/place.ts's keepingPlace), and a size change is no draw; and a box made smaller keeps
// its top where it was, so its end would go out of sight under the message box. And kept at its end as what it holds
// grows by itself -- a reply streaming in, a turn growing in, the actor done under it -- which react-virtuoso follows
// only for a turn added (Turns.tsx's followOutput): what it holds is watched too (`followContent`), and its end followed
// in the same frame, before it is painted cut off.
//
// The place is the reader's, each actor's its own (`places`): where they scrolled to -- at its end if within END_PX of
// it, as keepingPlace has it, else the first turn whose bottom is in sight and how far below the box's top that turn's
// top is -- or where Chat itself put it (`placed`, `placeAt`: the end, a turn picked brought to its top, a message kept
// where it was as its turn folded). A turn, not a number of pixels: put back, its box's width and what is drawn above it
// may have changed. Put back as the box is sized: shown, put back on the page, resized. Only a scroll of a box laid out
// at the size it was last told moves it -- not those the browser and react-virtuoso make as the box is hidden, shown at
// a passing size or put back on the page, before its size is told: the place would be taken from where they left it.
// Nor Chat's own, told where Chat put the box (`seen`): no reader moved it, and the place Chat had stays. Measured as it
// is told, a place the box could not quite be put at would be taken for another -- a turn held where it was as it is
// opened (pull.ts's keepTurn), its files making the box narrower, put back as far as the box scrolls, a few pixels: its
// end, within END_PX of it -- and what Chat held let go of, the turn going up from under the reader as it grows.
// And at its end, only a scroll up takes it from there: a scroll is told on the frame after it is made, and what the
// box holds may have grown below by then (a turn drawn, a reply streaming in) -- followed as its size is told, after
// the scroll -- so measured as it is told, a scroll Chat made to the end, or the browser's, would be off it by what came.
// A scroll up takes it from there once it is more than LEAVE_PX from the end, not END_PX: a reader who scrolls up a
// little, to read what is just above, is not put back at the end by the next thing that grows below -- each growth did,
// and their next bit of scrolling took them up again, the conversation jumping up and down under them as a reply
// streamed in. A scroll down to within END_PX of the end puts it there again.
export const END_PX = 40;
/** At its end, how far from it a scroll up leaves it: not none, as at the end the browser's scroll position can be a
 * fraction of a pixel off it (more at a zoom); and the browser's own scroll up, as what the box holds gets shorter
 * below, puts it at the end exactly, so keeps it there. */
export const LEAVE_PX = 4;

/** Where the reader is in a conversation: at its end; or turn `turn`'s top `y` pixels below the box's top (above it: less
 * than 0); or, no turn drawn in it (the actor waving hello), scrolled `y` pixels down. */
export type Place = { end: true } | { end: false; turn: number | null; y: number };

const places = new Map<string, Place>(); // each actor's, by its key
interface Box {
  key: string;
  /** the size it was last told, laid out (null: hidden, or taken from the page) */
  size: string | null;
  /** turn `n` brought `y` below the top where it is not drawn (Turns.tsx: react-virtuoso's scrollToIndex) */
  bring: ((n: number, y: number) => void) | null;
  /** its scrollTop as last seen: at its last scroll told, or where Chat last put it */
  top: number;
}
const boxes = new WeakMap<Element, Box>();
const listened = new WeakSet<Element>();
const holds = new WeakMap<Element, HTMLElement>(); // a part of what a box holds, watched: its box
let sizes: ResizeObserver | null = null;

const atEnd = (n: HTMLElement, within = END_PX) => n.scrollHeight - n.scrollTop - n.clientHeight < within;
const sizeOf = (n: HTMLElement) => (n.isConnected && n.clientHeight ? `${n.clientWidth}x${n.clientHeight}` : null);
const turnOf = (n: HTMLElement, turn: number) => n.querySelector<HTMLElement>(`:scope .fl-item > #fl-turn-${turn}`);

/** Where the reader is in `n` now, as laid out: at its end if within `within` of it. */
function measure(n: HTMLElement, within = END_PX): Place {
  if (atEnd(n, within)) return { end: true };
  const top = n.getBoundingClientRect().top;
  for (const t of n.querySelectorAll<HTMLElement>(":scope .fl-item > [id^='fl-turn-']")) {
    const r = t.getBoundingClientRect();
    if (r.bottom > top + 1) return { end: false, turn: Number(t.id.slice(8)), y: Math.round(r.top - top) };
  }
  return { end: false, turn: null, y: n.scrollTop };
}

/** `n` put at `place`, if it is laid out -- brought there where its turn is not drawn. */
function putAt(n: HTMLElement, place: Place): void {
  if (!sizeOf(n)) return;
  if (place.end) n.scrollTop = n.scrollHeight;
  else if (place.turn === null) n.scrollTop = place.y;
  else {
    const t = turnOf(n, place.turn);
    if (t) n.scrollTop += t.getBoundingClientRect().top - n.getBoundingClientRect().top - place.y;
    else boxes.get(n)?.bring?.(place.turn, place.y);
  }
  seen(n);
}

/** `n`'s scrollTop seen where Chat has put it. */
function seen(n: HTMLElement) {
  const b = boxes.get(n);
  if (b) b.top = n.scrollTop;
}

function scrolled(n: HTMLElement) {
  const b = boxes.get(n);
  if (!b || n.scrollTop === b.top) return; // (where Chat put it: its own scroll, told now)
  const up = n.scrollTop < b.top;
  b.top = n.scrollTop;
  // in a box laid out at the size it was last told (one shown, put back or resized just now is put back as its size's
  // change is told, which comes after its scroll); at its end, scrolled up from it -- by more than LEAVE_PX
  if (b.size && sizeOf(n) === b.size && (up || !places.get(b.key)?.end))
    places.set(b.key, measure(n, up ? LEAVE_PX : END_PX));
}

function resized(seen: ResizeObserverEntry[]) {
  for (const { target } of seen) {
    const box = holds.get(target);
    if (box)
      keepEnd(box); // what it holds grew or shrank
    else sized(target as HTMLElement);
  }
}

/** Box `n` laid out at the size it has now: put at its place, if that size is another than it was last told -- or,
 * `again`, whatever it is. Hidden, or taken from the page: its place kept as it is till it is shown. */
function sized(n: HTMLElement, again = false) {
  const b = boxes.get(n);
  if (!b) return;
  const size = sizeOf(n);
  if (size === b.size && !again) return;
  b.size = size;
  const place = places.get(b.key);
  if (size && place) putAt(n, place);
}

// The frame's window resized: each box put at its place again, whether or not its own size is another now. A frame put
// out of sight (its pane's tab left) lays nothing out, so its boxes are not told they are hidden, nor, shown again, that
// they are not; and as it is shown its window may pass through another size first -- a frame drawn before its pane is
// placed -- that the browser lays its boxes out at, moving what is in sight, then back to the size its boxes were told.
const live = new Set<WeakRef<HTMLElement>>();
function windowResized() {
  for (const r of live) {
    const n = r.deref();
    if (n) sized(n, true);
    else live.delete(r);
  }
}

/** Where Chat has just put `node` -- the end, a turn brought into view, a message kept where it was -- as a scroll the
 * reader made would say. */
export function placed(node: HTMLElement): void {
  const b = boxes.get(node);
  if (b && sizeOf(node)) places.set(b.key, measure(node));
  seen(node);
}

/** Where Chat is putting `node` -- the end, a turn at a place -- before it is there: react-virtuoso brings it. */
export function placeAt(node: HTMLElement, place: Place): void {
  const b = boxes.get(node);
  if (b) places.set(b.key, place);
}

/** `node` put with turn `turn` at its top -- brought there by the list where the turn is not drawn -- and kept there. */
export function toTurnIn(node: HTMLElement, turn: number): void {
  const place: Place = { end: false, turn, y: 0 };
  placeAt(node, place);
  putAt(node, place);
}

/** The place kept for actor `key` (null: none yet -- not shown in this frame). */
export const placeOf = (key: string): Place | null => places.get(key) ?? null;

/** Whether `node` is at its end, as the reader or Chat last put it. */
export const isAtEnd = (node: HTMLElement | null): boolean => {
  const b = node && boxes.get(node);
  return !!b && !!places.get(b.key)?.end;
};

/** `node` at its end again, if it was put there: what it holds has grown since. */
export function keepEnd(node: HTMLElement): void {
  if (!sizeOf(node) || !isAtEnd(node)) return;
  node.scrollTop = node.scrollHeight;
  seen(node);
}

/** `node`, actor `key`'s conversation, kept where the reader has it (`bring`: a turn of it not drawn brought into view
 * by the list) -- put there as it is sized, and kept at its end, if they had it there, as what it holds grows. As it is
 * made, and again once followed no longer. */
export function followEnd(node: HTMLElement, key: string, bring: Box["bring"] = null): void {
  const b = boxes.get(node);
  if (b) Object.assign(b, { key, bring });
  else boxes.set(node, { key, size: null, bring, top: node.scrollTop }); // (put at its place, if it has one, once sized)
  if (!listened.has(node)) {
    listened.add(node);
    node.addEventListener("scroll", () => scrolled(node), { passive: true });
    live.add(new WeakRef(node));
  }
  if (typeof ResizeObserver === "undefined") return; // (jsdom, as Bubble.tsx's)
  watch().observe(node);
}

/** The boxes' and their parts' sizes watched, and the frame's window's: from the first box on. */
function watch(): ResizeObserver {
  if (sizes) return sizes;
  sizes = new ResizeObserver(resized);
  window.addEventListener("resize", windowResized);
  return sizes;
}

/** `box` kept at its end as `part` of what it holds changes size, if it was there. */
export function followContent(box: HTMLElement, part: Element): void {
  if (typeof ResizeObserver === "undefined") return;
  holds.set(part, box);
  watch().observe(part);
}

/** `node` no longer followed -- or, given `parts`, those parts of what it holds alone: its conversation let go of
 * (Talk.tsx), a turn's box taken from the list (Turns.tsx). Its actor's place is kept: a box made for it again is put
 * there. */
export function unfollow(node: HTMLElement, parts: Element[] = []): void {
  if (!parts.length) {
    sizes?.unobserve(node);
    boxes.delete(node);
  }
  for (const p of parts) {
    sizes?.unobserve(p);
    holds.delete(p);
  }
}
