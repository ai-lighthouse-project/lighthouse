// Selecting the History's rows, as text is selected (HistoryView.tsx says how): the list's presses, and the keys while
// it is on the page. While a drag goes on only what is selected changes; the panel follows once it ends -- however it
// ends: the press, once it moves, followed by the kit (lighthouse.ui.followPress), so a release the frame never hears (let
// go over a native page of the desktop app, outside the window) ends it too.
import { useEffect, useRef, type MouseEvent, type RefObject } from "react";
import { lighthouse } from "../core/features";
import { select, toggleOpen, useHistStore } from "./store";
import { nodeOfKey, rangeOf, withRows, type HNode, type Selection } from "./tree";

interface Drag {
  from: string;
  anchor: string;
  base: Selection;
  at: string | null;
  moved: boolean;
  add: boolean;
  extend: boolean;
  wasOn: boolean;
  x: number;
  y: number;
}

export interface Selecting {
  list: RefObject<HTMLDivElement | null>;
  /** the rows' keys, in order */
  flat: string[];
  byId: ReadonlyMap<string, HNode>;
  /** what ⌘A selects */
  tops: HNode[];
  /** a record is being made: the panel stays */
  making: boolean;
}

// whether a key pressed on `t` is the History in `list`'s: pressed in its pane, or elsewhere with its pane in focus (none
// in focus: the page's own pane, #pane-here)
function keysOf(list: Element, t: Element | null): boolean {
  const pane = list.closest(".pane"),
    at = t?.closest?.(".pane") ?? null;
  if (!pane || at) return !pane || at === pane;
  const focused = document.querySelector(".pane.focused");
  return focused ? focused === pane : pane.id === "pane-here";
}

/** what a press on starts no selection: a row's twisty, its whole text (to select words in), a link, a button */
const OWN = ".h-tw, .h-full, a, button";
const EDGE = 36;
/** How far (px) the pointer goes, pressed, before the press is a drag. */
const STEP = 4;

export function useSelecting(now: Selecting) {
  const st = useHistStore();
  const at = useRef(now);
  useEffect(() => {
    at.current = now;
  });
  const drag = useRef<Drag | null>(null);
  /** The drag's press followed, once it moved: its end. */
  const follow = useRef<(() => void) | null>(null);

  const to = (k: string) => {
    const d = drag.current;
    if (!d || k === d.at) return;
    d.at = k;
    if (k !== d.from) d.moved = true;
    const { flat, byId } = at.current;
    st.setState({ sel: withRows(rangeOf(flat, d.anchor, k, byId), d.base, byId) });
  };
  const rowAt = (x: number, y: number) => {
    const under = document.elementFromPoint(x, y);
    return (under?.closest?.(".hist .h-list .h-row") as HTMLElement | null) ?? null;
  };
  // near the list's top or bottom edge, it scrolls, and the drag goes on
  const scrolling = () => {
    const d = drag.current,
      list = at.current.list.current;
    if (!d) return;
    if (list) {
      const r = list.getBoundingClientRect();
      const by = d.y < r.top + EDGE ? d.y - (r.top + EDGE) : d.y > r.bottom - EDGE ? d.y - (r.bottom - EDGE) : 0;
      if (by) {
        list.scrollTop += Math.max(-24, Math.min(24, by / 2));
        const row = rowAt(d.x, Math.max(r.top + 2, Math.min(r.bottom - 2, d.y)));
        if (row) to(row.dataset.key!);
      }
    }
    requestAnimationFrame(scrolling);
  };
  const moved = (ev: { clientX: number; clientY: number }) => {
    const d = drag.current;
    if (!d) return;
    d.x = ev.clientX;
    d.y = ev.clientY;
    const row = rowAt(ev.clientX, ev.clientY);
    if (row) to(row.dataset.key!);
  };
  // the press moved a few pixels, its button held: a drag, followed from here -- the pointer kept on the list, each move
  // told, its end however it goes (a click, a double-click, barely moved, its own: ends at its mouseup, on its row)
  const pressMoved = (ev: PointerEvent) => {
    const d = drag.current,
      list = at.current.list.current;
    if (!d || follow.current || !list) return;
    if (!(ev.buttons & 1)) return up(); // (let go where the frame never heard it)
    if (Math.hypot(ev.clientX - d.x, ev.clientY - d.y) < STEP) return;
    follow.current = lighthouse.ui.followPress(list, ev, { move: moved, end: () => up() });
    moved(ev);
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    document.removeEventListener("pointermove", pressMoved, true);
    document.removeEventListener("mouseup", up);
    const stop = follow.current;
    follow.current = null;
    stop?.(); // (its press let go)
    if (!d) return;
    let sel = st.getState().sel;
    if (d.add && d.wasOn && !d.moved) {
      // ⌘-click on a selected row: out of the selection
      const n = nodeOfKey(at.current.byId, d.from),
        out = new Map(sel);
      if (n) for (const r of n.rows) out.delete(r);
      sel = out;
    }
    select(st, sel, at.current.making, d.extend ? undefined : d.from);
  };

  // Esc clears what is selected, ⌘A selects every row listed: while the list is on the page, not typed in a box -- the
  // keys of its pane's (pressed in it, or the pane in focus; none in focus, the page's own)
  useEffect(() => {
    const keys = (ev: KeyboardEvent) => {
      const list = at.current.list.current,
        t = ev.target as Element | null;
      if (!list || !list.isConnected || t?.closest?.("input, textarea, select, [contenteditable]")) return;
      if (!keysOf(list, t)) return;
      const { sel } = st.getState();
      if (ev.key === "Escape" && sel.size) {
        ev.preventDefault();
        select(st, new Map(), at.current.making);
      } else if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "a" && at.current.tops.length) {
        ev.preventDefault();
        select(st, withRows(at.current.tops, new Map(), at.current.byId), at.current.making);
      }
    };
    document.addEventListener("keydown", keys);
    return () => document.removeEventListener("keydown", keys);
  }, [st]);

  return {
    onMouseDown(ev: MouseEvent<HTMLDivElement>) {
      if (ev.button !== 0) return;
      const t = ev.target as Element,
        row = t.closest(".h-row") as HTMLElement | null;
      const { sel, last } = st.getState();
      if (!row) {
        // below the rows
        if (!t.closest("button, a") && sel.size) select(st, new Map(), at.current.making);
        return;
      }
      if (t.closest(OWN)) return;
      ev.preventDefault(); // no text selected as the rows are
      const k = row.dataset.key!,
        add = ev.metaKey || ev.ctrlKey,
        extend = ev.shiftKey && !!last && at.current.flat.includes(last);
      drag.current = {
        from: k,
        anchor: extend ? last! : k,
        base: add || extend ? new Map(sel) : new Map(),
        at: null,
        moved: false,
        add,
        extend,
        wasOn: row.classList.contains("on"),
        x: ev.clientX,
        y: ev.clientY,
      };
      if (!(add && drag.current.wasOn)) to(k); // a ⌘-click on a selected row: taken out, on release
      document.addEventListener("pointermove", pressMoved, true);
      document.addEventListener("mouseup", up);
      requestAnimationFrame(scrolling);
    },
    onDoubleClick(ev: MouseEvent<HTMLDivElement>) {
      const t = ev.target as Element,
        row = t.closest(".h-row") as HTMLElement | null;
      if (row && !t.closest(OWN)) toggleOpen(st, row.dataset.key!.replace(/\/h$/, ""));
    },
  };
}
