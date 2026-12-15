// SOMETHING DRAGGED OUT OF ITS WINDOW, AS CHROME'S TAB IS (DESIGN.md, step 29.2): what drag-out.ts follows, settled
// here -- what the page says of the drag (`dragAskOf`: what it would open, the part of the page to picture, where the
// pointer holds it, how big its window would be), and the following itself (`Follower`): the pointer looked at every
// FOLLOW_MS -- back inside the window it came from, the snapshot put away (`back`); outside, the snapshot under it, the
// point held kept under the pointer (`out`) -- till the drag ends, or what it came from is gone (`gone`: that window
// closed, hidden or no longer in front), or MAX_FOLLOW has gone by. Its button seen let go (`letGoBy`: a mouse event of
// that window's saying so), the snapshot is no longer shown anew nor moved, and the following is over LET_GO_WAIT later
// unless the page ended the drag first: a drag whose page never says it ended (its release unheard, what was dragged
// redrawn under it) left a snapshot coming up whenever the pointer went out of the window, nothing held, for minutes.
// No Electron here: the pointer, the window and the snapshot are told by what makes it (drag-out.ts).
import { aroundOf, windowSpecOf, type Around, type Bounds, type WindowSpec } from "./windows.ts";

export type Point = { x: number; y: number };
export type Size = { width: number; height: number };
/** A rectangle of a page's, in its own pixels (its viewport's), as the page says it. */
export type PageRect = { x: number; y: number; w: number; h: number };

/** What a page says of a drag that may end in a window of its own (its preload's agApp.dragOut): the window's `spec`;
 * `shot`, the part of the page to picture under the pointer (none: a plain box, named); `hold`, where the pointer holds
 * what is dragged, from its top left; `size`, its size; `around`, how much of the window would be around it (29.3: its
 * list, its bars -- as much as the window it comes from has) -- all in the page's pixels. */
export interface DragAsk {
  spec: WindowSpec;
  shot: PageRect | null;
  hold: Point;
  size: { w: number; h: number };
  around: Around;
}

/** ms between two looks at the pointer: a frame's */
export const FOLLOW_MS = 16;
/** ms a drag is followed at most: one whose end never came (its page gone quiet) is given up */
export const MAX_FOLLOW = 5 * 60_000;
/** ms a drag is followed once its button is seen let go: time for its page to open the window it was let go for (that
 * window shown where the snapshot is) and say it ended, as it does at once */
export const LET_GO_WAIT = 1000;

/** A mouse event of a window's, as Electron's before-mouse-event gives it: its type and its button alone (Electron's
 * conversion of it carries no modifiers: shell/common/gin_converters/blink_converter.cc). */
export type MouseSeen = { type: string; button?: string };
/** Whether mouse event `m` says the main button is let go: its release, or a move with it not held. On macOS a move
 * says whether it is held -- pressed and dragged, AppKit's LeftMouseDragged comes to the view pressed, outside the
 * window too ("left"); let go, its MouseMoved ("none") -- and a page's own drag of the browser's (HTML5's: a screen
 * tab's) has AppKit's drag session take every event till it ends. A leave says nothing: it carries no button, held or
 * not (and while a press drags, Chromium's BaseView holds it back till the release). Nor does a press, the wheel, or
 * another button's release. */
export function letGoBy(m: MouseSeen): boolean {
  if (m.type === "mouseUp") return m.button === "left";
  return m.type === "mouseMove" && m.button !== "left";
}
const MAX_PX = 20_000; // a page's pixels, at most, in any one measure

const num = (v: unknown, lo = -MAX_PX): number | null =>
  typeof v === "number" && Number.isFinite(v) && v >= lo && v <= MAX_PX ? v : null;

/** `raw` as a drag's ask, if it is one (each part checked: it came from the page). */
export function dragAskOf(raw: unknown): DragAsk | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const spec = windowSpecOf(r.spec);
  const hold = r.hold as Record<string, unknown> | null | undefined,
    size = r.size as Record<string, unknown> | null | undefined,
    shot = r.shot as Record<string, unknown> | null | undefined;
  const hx = num(hold?.x),
    hy = num(hold?.y),
    w = num(size?.w, 1),
    h = num(size?.h, 1);
  if (!spec || hx === null || hy === null || w === null || h === null) return null;
  let rect: PageRect | null = null;
  if (shot) {
    const sx = num(shot.x),
      sy = num(shot.y),
      sw = num(shot.w, 1),
      sh = num(shot.h, 1);
    if (sx === null || sy === null || sw === null || sh === null) return null;
    rect = { x: sx, y: sy, w: sw, h: sh };
  }
  return { spec, shot: rect, hold: { x: hx, y: hy }, size: { w, h }, around: aroundOf(r.around) };
}

/** Whether point `p` is in `b`. */
export const within = (b: Bounds, p: Point): boolean =>
  p.x >= b.x && p.y >= b.y && p.x < b.x + b.width && p.y < b.y + b.height;

/** Where content of `size` goes with the pointer at `cursor` holding it at `hold` (from its top left): all in the
 * screen's points. */
export const heldAt = (cursor: Point, hold: Point, size: Size): Bounds => ({
  x: Math.round(cursor.x - hold.x),
  y: Math.round(cursor.y - hold.y),
  width: Math.round(size.width),
  height: Math.round(size.height),
});

/** `b` kept whole on `area` (a display's work area), as far as it fits. */
export function keptOn(b: Bounds, area: Bounds): Bounds {
  const width = Math.min(b.width, area.width),
    height = Math.min(b.height, area.height);
  return {
    x: Math.max(area.x, Math.min(b.x, area.x + area.width - width)),
    y: Math.max(area.y, Math.min(b.y, area.y + area.height - height)),
    width,
    height,
  };
}

const same = (a: Bounds | null, b: Bounds): boolean =>
  !!a && a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;

/** What a Follower is told by, and tells. */
export interface Follows {
  /** where the pointer is, on the screen -- none: over the window the drag came from, as far as can be told (a test's
   * pointer, played: e2e/page.ts) */
  cursor: () => Point | null;
  /** the window the drag came from, on the screen -- none: closed, hidden, or no longer in front */
  source: () => Bounds | null;
  /** the pointer outside that window: the snapshot at `place` (where its content would go) */
  out: (place: Bounds) => void;
  /** the pointer back inside it: the snapshot put away */
  back: () => void;
  /** what it came from gone, or followed too long: the drag's following over */
  gone: () => void;
}

/** A drag followed (module doc): `hold` and `size` in the screen's points. */
export class Follower {
  /** whether the pointer is out of the window the drag came from */
  outside = false;
  /** where the snapshot was last put (its content's place), while outside */
  place: Bounds | null = null;
  private timer: ReturnType<typeof setInterval> | null = null;
  private began = 0;
  private over = false;
  private letGoAt: number | null = null; // when its button was seen let go
  private readonly hold: Point;
  private readonly size: Size;
  private readonly f: Follows;
  private readonly now: () => number;

  constructor(hold: Point, size: Size, f: Follows, now: () => number = Date.now) {
    this.hold = hold;
    this.size = size;
    this.f = f;
    this.now = now;
  }

  /** Followed from now on, every `every` ms. */
  start(every = FOLLOW_MS): void {
    if (this.timer || this.over) return;
    this.began = this.now();
    this.timer = setInterval(() => this.tick(), every);
    this.tick();
  }

  /** Its button seen let go (module doc): from now on the snapshot stays as it is -- where it was let go, or out of
   * sight -- and the following ends LET_GO_WAIT later, unless stopped first. */
  letGo(): void {
    if (this.over || this.letGoAt !== null) return;
    this.letGoAt = this.now();
  }

  /** One look at the pointer. */
  tick(): void {
    if (this.over) return;
    const from = this.f.source(),
      now = this.now();
    if (!from || now - this.began > MAX_FOLLOW || (this.letGoAt !== null && now - this.letGoAt > LET_GO_WAIT)) {
      this.stop();
      this.f.gone();
      return;
    }
    if (this.letGoAt !== null) return; // (let go: nothing carried any more)
    const at = this.f.cursor();
    if (!at || within(from, at)) {
      if (!this.outside) return;
      this.outside = false;
      this.f.back();
      return;
    }
    this.outside = true;
    const place = heldAt(at, this.hold, this.size);
    if (same(this.place, place)) return;
    this.place = place;
    this.f.out(place);
  }

  /** No longer followed (its timer stopped): once. */
  stop(): void {
    this.over = true;
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  /** Whether it is still followed. */
  get following(): boolean {
    return !this.over;
  }
}
