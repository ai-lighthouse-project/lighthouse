// A WINDOW SHOWN ONCE DRAWN (DESIGN.md, step 29.5): a window made out of sight -- a page's own dragged out, another
// machine's Lighthouse -- is shown once its page says it is drawn (its preload's agApp.windowDrawn: what it starts with
// laid out, its panels in sight drawn), so none of the page's start is seen, each stage drawn over the last. A page's own
// asked for from a menu or a link is shown at once, its page covered, and uncovered then (29.7: main.ts's shownCovered).
// A page that never says so (another machine's Lighthouse before 29.5, a note of the app's own) is shown DRAWN_WAIT after
// it first painted; one that never paints, READY_WAIT after it was made. main.ts's shownDrawn shows it so.

/** ms a window made out of sight has at most before it is shown anyway */
export const READY_WAIT = 3000;
/** ms a window made out of sight has, once its page has first painted, for the page to say it is drawn */
export const DRAWN_WAIT = 1200;

/** What is waited on of a window: its first paint (Electron's 'ready-to-show'), whether it is gone. */
export interface Painting {
  once(event: "ready-to-show", fn: () => void): unknown;
  off(event: "ready-to-show", fn: () => void): unknown;
  isDestroyed(): boolean;
}
/** What its page has said, as main.ts keeps it: drawn already; painted already; and, while it is waited on, what is told
 * as it says it is drawn. */
export interface Said {
  drawn?: boolean;
  ready?: boolean;
  whenDrawn?: (() => void) | null;
}

/** `show` -- once -- as window `w` is drawn: its page saying so (`said.whenDrawn` called), DRAWN_WAIT after its first
 * paint, READY_WAIT at most -> once it is shown, or gone (not shown). */
export function whenDrawn(w: Painting, said: Said, show: () => void): Promise<void> {
  return new Promise((resolve) => {
    let done = false;
    let late: ReturnType<typeof setTimeout> | undefined;
    const painted = () => {
      if (!done) late = setTimeout(go, DRAWN_WAIT);
    };
    const go = () => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      clearTimeout(late);
      said.whenDrawn = null;
      w.off("ready-to-show", painted);
      if (!w.isDestroyed()) show();
      resolve();
    };
    const timer = setTimeout(go, READY_WAIT);
    if (said.drawn) return go();
    said.whenDrawn = go;
    if (said.ready) painted();
    else w.once("ready-to-show", painted);
  });
}
