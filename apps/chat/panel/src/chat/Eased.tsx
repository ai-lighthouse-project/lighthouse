// The latest turn's rows above the lines saying it works, eased as what they hold changes height -- a message, a thought
// or a command come, a reply growing as it streams in, steps folded behind a + as more come -- rather than at once: the
// conversation, kept at its end (follow.ts), glides up by what came, and the lines under the turn stay where they are,
// where they jumped by a row's height in one frame. Laid out as it is (its height its own: its rows' margins as they
// were), it takes the room it took before the change at first -- a margin under it, less what came (what came hidden
// under it meanwhile) or more what went -- and that margin goes to none over EASE_MS. At once where its width changed
// (the pane resized: what it holds laid out anew), where it was out of sight, and under reduced motion. Other turns: as
// they are.
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { holdAgain } from "@lighthouse/ui/lists";
import { keepEnd } from "./follow";

export const EASE_MS = 220;
const EASING = "cubic-bezier(.4, 0, .2, 1)";

const clip = (x: number) => `inset(-100vh -100vw ${Math.max(0, -x)}px -100vw)`;

/** Its margin under it, `m` (less than 0: what came, hidden), to none: the room it takes eased to what it holds. Put
 * there at once, in the frame the change is laid out in -- an animation begun as a size is told is under way only from
 * the next, and that frame would show what came in full, the conversation a row lower for it -- the animation taking
 * over from there. */
function ease(box: HTMLElement, m: number): Animation {
  box.style.marginBottom = `${m}px`;
  box.style.clipPath = clip(m);
  const run = box.animate(
    [
      { marginBottom: `${m}px`, clipPath: clip(m) },
      { marginBottom: "0px", clipPath: clip(0) },
    ],
    { duration: EASE_MS, easing: EASING },
  );
  const off = () => {
    box.style.marginBottom = "";
    box.style.clipPath = "";
  };
  // under way: the animation's values over the element's own (its keyframes win over them), which go -- unless a later
  // change has put its own there meanwhile (cancelled: this one never under way)
  run.ready.then(off, () => {});
  return run;
}

export function Eased({ on, children }: { on: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const box = ref.current;
    if (!on || !box || typeof ResizeObserver === "undefined" || typeof box.animate !== "function") return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    let was: { w: number; h: number } | null = null,
      run: Animation | null = null;
    const sized = () => {
      const size = box.getBoundingClientRect();
      if (!size.width && !size.height) return void (was = null); // out of sight: taken as it is when shown again
      const now = { w: size.width, h: size.height };
      const by = was && was.w === now.w ? now.h - was.h : 0;
      was = now;
      if (Math.abs(by) < 0.5) return;
      // where the margin is now, mid-way through an earlier change: from there, less what came
      const at = run ? parseFloat(getComputedStyle(box).marginBottom) || 0 : 0;
      run?.cancel();
      const r = (run = ease(box, at - by));
      // and its turn clipped at its bottom meanwhile: what came, hidden under the margin, reaching past the turn by more
      // than the lines under it are tall, is not counted as the conversation's height -- it would be kept at its end
      // by all of it at once, the easing not seen
      const turn = box.parentElement;
      if (turn) turn.style.overflowY = "clip";
      r.onfinish = () => {
        if (run !== r) return;
        run = null;
        if (turn) turn.style.overflowY = "";
      };
      // its margin put on within this frame's observers, after the conversation's own: its box's hold, and its end if
      // the reader is there, taken again from the eased height -- else they keep the height before the margin for a
      // frame, the conversation drawn a row up (or down) and then back
      const talk = box.closest<HTMLElement>(".fl-talk");
      if (talk) {
        holdAgain(talk);
        keepEnd(talk);
      }
    };
    const sizes = new ResizeObserver(sized);
    sizes.observe(box);
    return () => {
      sizes.disconnect();
      run?.cancel();
      box.style.marginBottom = "";
      box.style.clipPath = "";
      if (box.parentElement) box.parentElement.style.overflowY = "";
    };
  }, [on]);
  return (
    <div ref={ref} className="fl-eased">
      {children}
    </div>
  );
}
