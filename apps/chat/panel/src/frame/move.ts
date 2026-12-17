// THE PANE MOVED by its head -- or, with an app's panel open above the panes, by its files bar's grip (its head there:
// side/PaneActs.tsx) -- as the page moves a panel by its head (its layout's moves.ts). Pressed and dragged, the page
// picks the pane up (ui.move "start") and is told where the pointer goes ("over") and where it is let go ("drop"), its
// own drops placing it -- the drag is this frame's: the pointer it keeps while pressed, wherever it goes over the page
// (a browser's own drag and drop out of a frame is not every browser's to carry, nor a test's to play), followed by the
// kit (lighthouse.ui.followPress) so it ends however the press ends. Esc, the pointer taken away, or a release the frame
// never heard (let go over a native page of the desktop app, outside the window, the keys gone elsewhere) gives it up
// ("end"). Right-clicked, the page's menu of where it can go ("menu", at the press). Not from a button or a box in the
// head.
import { lighthouse } from "../core/features";

const FROM = "#pane-here > .pane-top, .fl-grip";
/** How far (px) the pointer goes, pressed, before the press is a drag. */
const STEP = 4;

const from = (t: EventTarget | null): HTMLElement | null =>
  t instanceof Element ? t.closest<HTMLElement>(FROM) : null;
const busy = (t: EventTarget | null) =>
  t instanceof Element && !!t.closest("button, input, textarea, select, a, [contenteditable]");
const move = (what: string, at?: { x: number; y: number; alt?: boolean }): Promise<boolean> =>
  lighthouse.system.ui.move(what, at).catch(() => false);

/** The press that may become a drag: its pointer, where it began, what it pressed; `moving`, a drag now -- its press
 * followed then, `unfollow` its end. */
let press: {
  id: number;
  x: number;
  y: number;
  node: HTMLElement;
  moving: boolean;
  unfollow: () => void;
} | null = null;

/** The drag over (dropped, or given up): the pointer let go, and the click its release makes taken. */
function over(dropped: boolean): void {
  const p = press;
  press = null;
  if (!p?.moving) return;
  p.unfollow(); // (the pointer let go)
  if (!dropped) return;
  const take = (ev: MouseEvent) => {
    ev.stopPropagation();
    ev.preventDefault();
  };
  document.addEventListener("click", take, { capture: true, once: true });
  setTimeout(() => document.removeEventListener("click", take, true), 0);
}

/** The drag given up: the page told, the pointer let go. */
function giveUp(): void {
  if (press?.moving) void move("end");
  over(false);
}

/** Its head's presses and right-clicks told the page, from now on. */
export function start(): void {
  // (a browser's own drag of the head -- of a picture in it -- would take the pointer away: none)
  document.addEventListener("dragstart", (ev) => {
    if (from(ev.target)) ev.preventDefault();
  });
  document.addEventListener(
    "pointerdown",
    (ev) => {
      const node = from(ev.target);
      if (ev.button !== 0 || !ev.isPrimary || !node || busy(ev.target)) return;
      press = { id: ev.pointerId, x: ev.clientX, y: ev.clientY, node, moving: false, unfollow: () => {} };
    },
    true,
  );
  document.addEventListener(
    "pointermove",
    (ev) => {
      const p = press;
      if (!p || ev.pointerId !== p.id || p.moving) return; // (a drag's moves: its follower's)
      if (!(ev.buttons & 1)) return void (press = null); // (let go where the frame never heard it: no drag)
      if (Math.hypot(ev.clientX - p.x, ev.clientY - p.y) < STEP) return;
      p.moving = true;
      // (the pointer this frame's while pressed, over the page too; its moves and its end the follower's to tell)
      p.unfollow = lighthouse.ui.followPress(p.node, ev, {
        move: (e) => {
          e.preventDefault(); // (no text picked on the way)
          void move("over", { x: e.clientX, y: e.clientY, alt: e.altKey });
        },
        end: (up) => {
          if (press !== p) return;
          if (!up) return giveUp(); // (cancelled, or let go where the frame never heard it)
          void move("drop", { x: up.clientX, y: up.clientY, alt: up.altKey });
          over(true);
        },
      });
      void move("start").then((ok) => {
        if (!ok && press === p) over(false); // nowhere it can go: no drag
      });
      ev.preventDefault(); // (no text picked on the way)
      void move("over", { x: ev.clientX, y: ev.clientY, alt: ev.altKey });
    },
    true,
  );
  // (a press let go, or cancelled, before it was a drag: none; a drag's release, its follower's)
  const unpressed = (ev: PointerEvent) => {
    if (ev.pointerId === press?.id && !press.moving) press = null;
  };
  document.addEventListener("pointerup", unpressed, true);
  document.addEventListener("pointercancel", unpressed, true);
  document.addEventListener(
    "keydown",
    (ev) => {
      if (ev.key !== "Escape" || !press?.moving) return;
      ev.preventDefault();
      ev.stopPropagation(); // (the drag's: not the pane's too)
      giveUp();
    },
    true,
  );
  document.addEventListener("contextmenu", (ev) => {
    if (!from(ev.target) || busy(ev.target)) return;
    ev.preventDefault();
    void move("menu", { x: ev.clientX, y: ev.clientY });
  });
}
