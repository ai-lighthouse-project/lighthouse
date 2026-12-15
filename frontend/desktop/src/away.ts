// The app's main window put out of sight and shown again (main.ts's openHome: on a Mac, closed is hidden). Plain Node,
// no Electron, so it is tested on its own (test/away.test.ts).
//
// A window in full screen is taken out of it before it is hidden: hidden in full screen, macOS keeps its Space -- black,
// nothing in it, one more "Lighthouse" in Mission Control that no click opens -- and the user is left looking at it. Shown
// again, it goes back to full screen, as it was.
//
// Leaving full screen takes macOS a while, and the window may be asked for again, or closed again, meanwhile: what is
// wanted of it then is only kept (`want`), and done once it is out ('leave-full-screen') -- hidden, or back in full
// screen, whichever was asked last.

/** What of a window is used here (Electron's BrowserWindow has it all). */
export type Hidable = {
  isDestroyed(): boolean;
  isFullScreen(): boolean;
  setFullScreen(full: boolean): void;
  hide(): void;
  show(): void;
  once(event: "leave-full-screen", then: () => void): unknown;
};

/** A window put away: whether it was in full screen; whether it is still leaving it, and what is wanted of it once out. */
type Kept = { full: boolean; leaving: boolean; want: "away" | "shown" };
const kept = new WeakMap<Hidable, Kept>();

/** `w` out of sight: at once, or -- in full screen -- once it is out of it. */
export function putAway(w: Hidable): void {
  const was = kept.get(w);
  if (was?.leaving) return void (was.want = "away"); // (on its way out already: hidden as it is out)
  if (!w.isFullScreen()) {
    kept.set(w, { full: false, leaving: false, want: "away" });
    return void w.hide();
  }
  const k: Kept = { full: true, leaving: true, want: "away" };
  kept.set(w, k);
  w.once("leave-full-screen", () => {
    k.leaving = false;
    if (w.isDestroyed()) return; // (the app quit meanwhile)
    if (k.want === "away") return void w.hide(); // (kept: shown again, it goes back to full screen)
    kept.delete(w); // asked for again meanwhile: in sight still, back as it was
    w.setFullScreen(true);
  });
  w.setFullScreen(false);
}

/** `w` in sight again, in full screen if it was as it was put away. */
export function putBack(w: Hidable): void {
  const k = kept.get(w);
  if (k?.leaving) {
    k.want = "shown"; // (still in sight, leaving full screen: back in it once out)
    return void w.show();
  }
  kept.delete(w);
  w.show();
  if (k?.full && !w.isFullScreen()) w.setFullScreen(true);
}
