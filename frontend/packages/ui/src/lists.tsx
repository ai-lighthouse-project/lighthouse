// What the platform's long lists share -- Chat's turns (features/chat/Turns.tsx) and History's rows
// (features/history/HistoryView.tsx), each laid out by react-virtuoso: how much of a list is on the page, its box held
// at its height for Safari (holdHeight), and, for jsdom's tests, which lay nothing out, the sizes it takes in place of
// measuring them.
import type { ReactNode } from "react";
import { VirtuosoMockContext, type VirtuosoMockContextValue } from "react-virtuoso";

/** How far above and below what is in sight a list puts its items on the page. The browser's find reads only what is
 * there: a few screens each way, so an ordinary conversation or history is there whole, and a long one around where
 * the reader is. */
export const OVERSCAN_PX = 4000;

/** What a list takes its box's and each item's height to be in place of measuring them: none on the page (it
 * measures); jsdom's tests set them. */
export const sizesForTests: { now: VirtuosoMockContextValue | undefined } = { now: undefined };

/** A list's sizes: measured, or the tests' (`sizesForTests`). */
export function Measured({ children }: { children: ReactNode }) {
  return <VirtuosoMockContext value={sizesForTests.now}>{children}</VirtuosoMockContext>;
}

/**
 * `scroller` (a list's box: Virtuoso's scrollerRef) held at least as tall as what it holds was when last laid out: a
 * box of its own in it (base.css's .list-hold), out of sight, that high from its top -- set again as what it holds
 * changes size.
 *
 * For Safari: inside a size query container -- every pane is one, and Chat -- WebKit lays the page out once before it
 * has resolved the style of the container's descendants, with the nodes taken out already gone but those put in, and
 * their new styles, not yet there (https://bugs.webkit.org/show_bug.cgi?id=328099, fixed in WebKit's 326257@main). As
 * Virtuoso puts other items on the page -- the reader gone far down, or Latest -- that layout has the box short by the
 * items taken from its top, and the box's scroll position is cut back to fit: the reader left that far above where
 * they went, the end out of reach. Held, the box is never short; in step with what it holds, it is never taller.
 */
export function holdHeight(scroller: HTMLElement): void {
  if (held.has(scroller) || typeof ResizeObserver === "undefined") return; // (jsdom)
  const content = scroller.querySelector<HTMLElement>(":scope > [data-viewport-type]"); // Virtuoso's, holding the list
  if (!content) return;
  const hold = scroller.appendChild(document.createElement("div"));
  hold.className = "list-hold";
  hold.setAttribute("aria-hidden", "true");
  const again = () => {
    hold.style.height = `${content.scrollHeight}px`;
  };
  const sizes = new ResizeObserver(again);
  for (const part of content.children) sizes.observe(part); // its header, its items' list, its footer
  held.set(scroller, again);
}
const held = new WeakMap<HTMLElement, () => void>();

/** `scroller`'s hold (holdHeight) set to what it holds now. For a change made within a frame's ResizeObserver
 * callbacks (Chat's Eased.tsx easing a turn's rows): the browser tells the hold's observer of no list or item whose size
 * changed again in that frame, so the hold, and the box's scroll height with it, would stay at what they held before
 * for a frame. */
export function holdAgain(scroller: HTMLElement): void {
  held.get(scroller)?.();
}
