// A PRESS DRAGGED by the page's own handlers (a bar between panels, the list's edge): its moves followed and the drag
// ended ONCE, however it ends. A drag left going keeps its marks -- its cursor over the whole work area, the panels'
// frames letting the pointer by (so nothing in them can be clicked), and in the desktop app the native pages hidden
// under their still pictures -- until the page is loaded again. So it ends on whichever comes first:
// - its release or its cancel (pointerup, pointercancel), heard on the window: wherever they go, the pointer's capture
//   gone or not;
// - its capture lost (lostpointercapture: the element taken out of the page, or another element taking the pointer);
// - the window losing the keys (blur) -- another app in front, or a native page of the desktop app taking them -- not
//   to a frame of this page's;
// - the pointer moved or gone with no button held: its release went elsewhere and the page was never told -- let go over
//   a native page of the desktop app, or outside the window;
// - the desktop app's word that the button went up over one of its native pages (agApp.onReleased: browsers.ts's
//   `onRelease`), which this page's window never hears.
// A panel's own drags, in its frame (a window of its own), are followed the same way by the panel kit
// (lighthouse.ui.followPress: frontend/packages/kit/src/press.js), each panel told that word too (features/apps/host.ts's
// `released`).

/** The drags going on: each one's end. */
const going = new Set<() => void>();
let told = false; // the desktop app asked to tell of its releases

function hearDesktop(): void {
  if (told) return;
  told = true;
  const app = (window as { agApp?: { onReleased?: (cb: () => void) => void } }).agApp;
  app?.onReleased?.(endPressDrags);
}

/** Every drag going on ended (the desktop app's release over a native page). */
export function endPressDrags(): void {
  for (const end of [...going]) end();
}

/** Whether a drag of the page's own is going on. */
export const pressDragging = (): boolean => going.size > 0;

/** The drag of `down`'s pointer from `el`, pressed now: its capture taken on `el` (so its moves and its release come
 * to the page wherever the pointer goes over it), each move with the button held told to `move`, and `end` called once
 * as it ends, as said above. Returns a way to end it from outside. */
export function followPress(
  el: Element,
  down: PointerEvent,
  on: { move: (ev: PointerEvent) => void; end: () => void },
): () => void {
  hearDesktop();
  const id = down.pointerId;
  try {
    el.setPointerCapture(id);
  } catch {
    // (the pointer no longer pressed: its first move ends the drag)
  }
  let over = false;
  const mine = (ev: PointerEvent) => ev.pointerId === id;
  const moved = (ev: PointerEvent) => {
    if (!mine(ev)) return;
    // (no button held: let go where the page wasn't told)
    if (!(ev.buttons & 1)) end();
    else on.move(ev);
  };
  const released = (ev: PointerEvent) => {
    if (mine(ev)) end();
  };
  const left = (ev: PointerEvent) => {
    if (mine(ev) && ev.relatedTarget === null && !(ev.buttons & 1)) end(); // out of the window, not held
  };
  const blurred = () =>
    setTimeout(() => {
      // (the keys gone into a frame of this page's: the page still has them, the drag goes on)
      if (!document.hasFocus() || !(document.activeElement instanceof HTMLIFrameElement)) end();
    }, 0);
  const watch: [string, EventListener][] = [
    ["pointermove", moved as EventListener],
    ["pointerup", released as EventListener],
    ["pointercancel", released as EventListener],
    ["lostpointercapture", released as EventListener],
    ["pointerout", left as EventListener],
  ];
  function end(): void {
    if (over) return;
    over = true;
    going.delete(end);
    for (const [k, f] of watch) window.removeEventListener(k, f, true);
    window.removeEventListener("blur", blurred);
    try {
      if (el.hasPointerCapture(id)) el.releasePointerCapture(id);
    } catch {
      // (gone)
    }
    on.end();
  }
  for (const [k, f] of watch) window.addEventListener(k, f, true);
  window.addEventListener("blur", blurred);
  going.add(end);
  return end;
}
