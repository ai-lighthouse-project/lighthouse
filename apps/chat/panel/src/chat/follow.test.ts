// The conversation kept where the reader has it: at its end as its box changes size and as what it holds grows, if they
// had it there; further up, the same turn at the same place -- as the box is resized, hidden and shown, taken from the
// page and put back, or made again for its actor -- whatever scrolls the browser and the list make as it is.
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { END_PX, LEAVE_PX, followContent, followEnd, isAtEnd, placeAt, placeOf, placed, unfollow } from "./follow";

// jsdom lays nothing out: each box's sizes set by hand, its turns laid out from their heights (taller as the box is
// narrower), and its size changes told by hand
let told: ((seen: ResizeObserverEntry[]) => void) | null = null;
beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(cb: (seen: ResizeObserverEntry[]) => void) {
        told = cb;
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});
afterAll(() => vi.unstubAllGlobals());

const TURNS = 10;
type Box = HTMLDivElement & {
  /** its height and width now -- told, as a ResizeObserver would; or not (`tell` false: a frame laying nothing out) */
  sized: (h: number, w?: number, tell?: boolean) => void;
  /** what it holds grown by `by`, its own size the same */
  grows: (by: number) => void;
  scrolled: (top: number) => void;
  /** turn `n`'s top, below the box's top */
  yOf: (n: number) => number;
};
let made = 0;
/** A box of TURNS turns, each 200 high at 800 wide (taller as it is narrower), 500 high: actor `key`'s. */
function box(key = `g\0a${++made}`): Box {
  const n = document.createElement("div") as Box;
  let h = 500,
    w = 800,
    extra = 0,
    top = 0;
  const turnH = () => Math.round((200 * 800) / w);
  const all = () => TURNS * turnH() + extra;
  const shown = () => n.isConnected && h > 0;
  Object.defineProperty(n, "clientHeight", { get: () => (shown() ? h : 0) });
  Object.defineProperty(n, "clientWidth", { get: () => (shown() ? w : 0) });
  Object.defineProperty(n, "scrollHeight", { get: () => (shown() ? all() : 0) });
  Object.defineProperty(n, "scrollTop", {
    get: () => top,
    set: (v: number) => (top = Math.max(0, Math.min(v, all() - h))),
  });
  n.getBoundingClientRect = () => ({ top: 100 }) as DOMRect;
  for (let i = 0; i < TURNS; i++) {
    const item = n.appendChild(document.createElement("div"));
    item.className = "fl-item";
    const t = item.appendChild(document.createElement("div"));
    t.id = `fl-turn-${i}`;
    t.getBoundingClientRect = () =>
      ({ top: 100 + i * turnH() - top, bottom: 100 + (i + 1) * turnH() - top }) as DOMRect;
  }
  n.yOf = (i) => i * turnH() - top;
  n.sized = (to, wide = w, tell = true) => {
    h = to;
    w = wide;
    if (tell) told!([{ target: n } as unknown as ResizeObserverEntry]);
  };
  n.grows = (by) => (extra += by);
  n.scrolled = (at) => {
    n.scrollTop = at;
    n.dispatchEvent(new Event("scroll"));
  };
  document.body.append(n);
  followEnd(n, key);
  n.sized(500); // (its first size told)
  return n;
}
let n: Box;
beforeEach(() => {
  document.body.innerHTML = "";
  n = box();
});

describe("at its end", () => {
  it("is kept there as its box gets shorter or narrower", () => {
    n.scrolled(1500); // at its end (2000 - 500)
    n.sized(300);
    expect(n.scrollTop).toBe(1700);
    n.sized(300, 400); // narrower: the same turns, taller
    expect(n.scrollTop).toBe(3700);
    expect(isAtEnd(n)).toBe(true);
  });

  it("counts a reader near the end as at it", () => {
    n.scrolled(1500 - END_PX + 1);
    n.sized(300);
    expect(n.scrollTop).toBe(1700);
  });

  it("is there again when its box, hidden, is shown -- or, taken from the page, is put back", () => {
    n.scrolled(1500);
    n.sized(0); // a file shown beside it in a narrow window
    n.sized(500);
    expect(n.scrollTop).toBe(1500);
    n.remove(); // another actor shown in its pane
    n.sized(500);
    document.body.append(n);
    n.scrollTop = 0; // (a box put back on the page starts at its top)
    n.sized(500);
    expect(n.scrollTop).toBe(1500);
  });
});

describe("further up", () => {
  it("keeps the turn at its top where it was as its box gets narrower: by the turn, not the pixels", () => {
    n.scrolled(650); // turn 3 at -50
    n.sized(500, 400); // each turn twice as high
    expect(n.yOf(3)).toBe(-50);
    expect(n.scrollTop).toBe(1250);
  });

  it("is where the reader left it when its box is shown again, or put back on the page", () => {
    n.scrolled(650);
    n.sized(0);
    n.sized(500);
    expect(n.yOf(3)).toBe(-50);
    n.remove();
    n.sized(500);
    document.body.append(n);
    n.scrollTop = 0;
    n.sized(500);
    expect(n.yOf(3)).toBe(-50);
  });

  it("is where the reader left it when its frame, shown again, passes through another size first", () => {
    n.scrolled(650);
    // its frame hidden, laying nothing out (its box not told), shown at a passing size -- laid out so, the browser and
    // the list moving what is in sight, before its window's resize is told -- then back at its own size, moved again as
    // it is laid out: no change of its box's to tell, but its window's
    n.sized(150, 20, false);
    n.scrolled(4000);
    window.dispatchEvent(new Event("resize"));
    n.sized(500, 800, false);
    n.scrolled(400);
    window.dispatchEvent(new Event("resize"));
    expect(n.yOf(3)).toBe(-50);
    expect(placeOf(`g\0a${made}`)).toEqual({ end: false, turn: 3, y: -50 });
  });

  it("is not moved by a scroll of the box laid out at a size it was not told, but by one at its size", () => {
    n.scrolled(650);
    n.sized(400, 800, false); // (shorter: its size not told yet)
    n.scrolled(300);
    n.sized(400); // told now: put back
    expect(n.yOf(3)).toBe(-50);
    n.scrolled(900); // the reader's, or the browser's find
    n.sized(500);
    expect(n.yOf(4)).toBe(-100);
  });

  it("is where the reader left it in a box made again for its agent", () => {
    const key = "g\0again";
    const a = box(key);
    a.scrolled(650);
    unfollow(a);
    a.remove();
    const b = box(key); // ("Loading…" between: its box made anew)
    expect(b.yOf(3)).toBe(-50);
    expect(placeOf(key)).toEqual({ end: false, turn: 3, y: -50 });
  });

  it("is where Chat put it, though no scroll said so", () => {
    n.scrolled(1500);
    n.scrollTop = 400; // a message kept in place (keepTurn), a turn picked brought to its top
    placed(n);
    n.sized(300);
    expect(n.scrollTop).toBe(400);
  });

  it("is where Chat is putting it, before it is there", () => {
    n.scrolled(650);
    placeAt(n, { end: true }); // the latest, brought into view by the list
    n.sized(300);
    expect(n.scrollTop).toBe(1700);
  });
});

describe("followContent", () => {
  /** A part of what the box holds -- a turn's item box, the list's footer -- that grows: told by hand, as the box is. */
  function part(): [HTMLElement, (by: number) => void] {
    const p = document.createElement("div");
    n.append(p);
    followContent(n, p);
    return [p, (by) => (n.grows(by), told!([{ target: p } as unknown as ResizeObserverEntry]))];
  }

  it("keeps a box read to its end at its end as what it holds grows: a reply streaming in, a turn added", () => {
    const [, grew] = part();
    n.scrolled(1500);
    grew(300);
    expect(n.scrollTop).toBe(1800);
    expect(isAtEnd(n)).toBe(true);
  });

  it("keeps it at its end though a scroll there is told after what it holds grew; a scroll up takes it from there", () => {
    const [p, grew] = part();
    n.scrolled(1500);
    n.remove(); // its tab left
    n.sized(500);
    document.body.append(n); // and shown again, turns come since...
    n.scrollTop = 0;
    n.sized(500); // ...put at its end
    expect(n.scrollTop).toBe(1500);
    n.grows(300); // and before that scroll is told, the turns come drawn below; then their size
    n.dispatchEvent(new Event("scroll"));
    told!([{ target: p } as unknown as ResizeObserverEntry]);
    expect(n.scrollTop).toBe(1800);
    expect(isAtEnd(n)).toBe(true);
    n.grows(300); // a reply streaming in, the reader scrolling up as it does
    n.scrolled(1750);
    grew(0);
    expect(n.scrollTop).toBe(1750);
    expect(isAtEnd(n)).toBe(false);
  });

  it("takes a box from its end by a small scroll up: what grows below after does not bring it back", () => {
    const [, grew] = part();
    n.scrolled(1500);
    n.scrolled(1500 - LEAVE_PX - 6); // the reader up a little, well within END_PX of the end
    for (const by of [20, 20, 20]) {
      grew(by); // a reply streaming in
      expect(n.scrollTop).toBe(1490);
    }
    expect(isAtEnd(n)).toBe(false);
    n.scrolled(1560 - END_PX + 1); // and down again, near the end (1560 now): at it
    grew(100);
    expect(n.scrollTop).toBe(1660);
    expect(isAtEnd(n)).toBe(true);
  });

  it("keeps a box at its end through a scroll up that ends there, or barely off it", () => {
    const [, grew] = part();
    n.scrolled(1500);
    n.grows(-100); // what it holds shorter below: the browser's scroll up, to the end (1400)
    n.scrolled(1500);
    expect(n.scrollTop).toBe(1400);
    n.scrolled(1400 - LEAVE_PX + 1); // a fraction of a pixel off the end, or a jolt of the trackpad
    grew(200);
    expect(n.scrollTop).toBe(1600);
    expect(isAtEnd(n)).toBe(true);
  });

  it("leaves a box read further up, or put elsewhere by Chat, where it is", () => {
    const [, grew] = part();
    n.scrolled(700);
    grew(300);
    expect(n.scrollTop).toBe(700);
    n.scrolled(1500);
    n.scrollTop = 900; // a turn kept in place as it was folded (keepTurn)
    placed(n);
    grew(300);
    expect(n.scrollTop).toBe(900);
  });

  it("keeps a turn where Chat holds it through Chat's own scroll, told after: put back as far as it goes, not at the end", () => {
    const [, grew] = part();
    n.grows(-40);
    n.sized(1990); // what it holds all in sight (1960)
    const hold = { end: false, turn: 5, y: 1000 } as const;
    placeAt(n, hold); // a message held where it is as its turn opens (keepTurn), read meanwhile
    n.sized(1990, 780); // narrower, its files opened beside it: the turn 25 lower, and 20 to scroll
    expect(n.scrollTop).toBe(20); // put back as far as it goes: 5 below where it was, within END_PX of the end
    n.dispatchEvent(new Event("scroll")); // that scroll, told the frame after
    expect(placeOf(`g\0a${made}`)).toEqual(hold);
    grew(300); // the turn read and drawn whole: not the end followed
    expect(n.scrollTop).toBe(20);
    expect(n.yOf(5)).toBe(1005);
  });

  it("watches a part no more once let go of, the box itself still", () => {
    const [p, grew] = part();
    n.scrolled(1500);
    unfollow(n, [p]);
    grew(300);
    expect(n.scrollTop).toBe(1500);
    n.sized(300);
    expect(n.scrollTop).toBe(2000);
  });
});
