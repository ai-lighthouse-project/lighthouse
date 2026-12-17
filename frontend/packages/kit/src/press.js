// A PRESS FOLLOWED (protocol 1.4: lighthouse.ui.followPress; lighthouse.js's "FOLLOWING A PRESS"), as the page follows its own
// (the compositor's core/page/press-drag.ts): a press the panel's own handlers drag -- a bar, a row picked up, its own
// drag of the kit's (ui.drag) -- its moves told and its end told once, however it ends. The panel is a frame of the
// page's, with a window of its own: a release that goes where the frame never hears it leaves a drag waiting on its
// pointerup going for good. So it ends on whichever comes first:
// - its release or its cancel (pointerup, pointercancel), heard on the frame's window: the pointer's capture taken on
//   the element pressed, so they come here wherever the pointer goes over the page;
// - its capture lost (lostpointercapture on that element: taken out of the page, or another taking the pointer);
// - the frame's window losing the keys (blur) -- another app in front, the page's own, a native page of the desktop
//   app -- not to a frame of the panel's;
// - the pointer moved, or gone out of the window, with no button held: its release went elsewhere;
// - the page's word that the button went up where the frame never heard it (`released`): over a native page of the
//   desktop app (the page's agApp.onReleased).
// Its end is told the release (the pointerup) where there was one, else null: let go somewhere the panel never saw, or
// given up.

/** The presses followed now: each one's pointer, the element holding it, its end. */
const going = new Set();

/** Every press followed ended, none released here: the page's word that the button went up elsewhere. */
export function endPresses() {
  for (const p of [...going]) p.end(null);
}

/** The element a followed press of pointer `id` holds the pointer on, if one does: what a drag of the kit's from that
 * press keeps it on too (taken by another, the press would lose it, and end). */
export function holding(id) {
  for (const p of going) if (p.id === id) return p.el;
  return null;
}

/** Press `ev` (its pointerdown, or a pointermove while it is held) followed from `el`, as said above: `on.move(ev)` at
 * each move with the button held, `on.end(up)` once -> a way to end it now (its end told null). */
export function followPress(el, ev, on) {
  if (!el || typeof el !== "object") throw new TypeError("ui.followPress: the element pressed, please");
  if (!ev || typeof ev.pointerId !== "number") throw new TypeError("ui.followPress: the press's pointer event, please");
  if (!on || typeof on.end !== "function") throw new TypeError("ui.followPress: {move?, end}, please");
  return followPointer(el, ev.pointerId, on);
}

/** Pointer `id`'s press followed from `el` (null: whichever pointer's -- a drag of the kit's with no press seen). */
export function followPointer(el, id, on) {
  // (another press followed holds the pointer on `el` already: its to let go, not this one's)
  const shared = [...going].some((p) => p.id === id && p.el === el);
  try {
    if (id !== null) el.setPointerCapture(id);
  } catch {
    /* the pointer no longer pressed (its next move ends it), or none to take here */
  }
  let over = false;
  const mine = (e) => id === null || e.pointerId === id;
  const moved = (e) => {
    if (!mine(e)) return;
    if (!(e.buttons & 1))
      end(null); // (no button held: let go where the frame wasn't told)
    else if (on.move) on.move(e);
  };
  const released = (e) => {
    if (mine(e)) end(e.type === "pointerup" ? e : null);
  };
  const lost = (e) => {
    if (mine(e) && e.target === el) end(null);
  };
  const left = (e) => {
    if (mine(e) && e.relatedTarget === null && !(e.buttons & 1)) end(null); // out of the window, not held
  };
  const blurred = () =>
    setTimeout(() => {
      // (the keys gone into a frame of the panel's own: the window still has them, the drag goes on)
      if (!document.hasFocus() || !(document.activeElement instanceof HTMLIFrameElement)) end(null);
    }, 0);
  const watch = [
    ["pointermove", moved],
    ["pointerup", released],
    ["pointercancel", released],
    ["lostpointercapture", lost],
    ["pointerout", left],
  ];
  const self = { id, el, end };
  function end(up) {
    if (over) return;
    over = true;
    going.delete(self);
    for (const [k, f] of watch) window.removeEventListener(k, f, true);
    window.removeEventListener("blur", blurred);
    try {
      if (!shared && id !== null && el.hasPointerCapture(id)) el.releasePointerCapture(id);
    } catch {
      /* gone */
    }
    on.end(up);
  }
  for (const [k, f] of watch) window.addEventListener(k, f, true);
  window.addEventListener("blur", blurred);
  going.add(self);
  return () => end(null);
}
