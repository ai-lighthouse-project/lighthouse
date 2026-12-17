// THE APP OUT OF THE USER'S WAY, for its end-to-end tests (DESIGN.md, "Its end-to-end tests, out of sight"). With
// LIGHTHOUSE_DESKTOP_UNSEEN=1 in its environment -- e2e/apps.ts gives it to every app a test starts, unless the run sets
// LIGHTHOUSE_E2E_FRONT=1 -- the app never comes in front of the app the user is in, so its tests run while the user works
// on the same Mac, and several runs side by side don't take the front from one another:
//   - no Dock icon, and never the active app (macOS's "accessory" policy);
//   - its windows shown without activating it, transparent and letting the pointer through, above other apps' windows
//     (a window another covers gets no new sizes: Chromium's occlusion holds them back) -- by show() as by
//     showInactive();
//   - which of its windows is in front kept here, since the OS gives the keys to no window of an app that isn't active:
//     the one last shown or focused (show(), focus(), or a 'focus' a test emits), until it is blurred, hidden, minimized
//     or closed. isFocused() and BrowserWindow.getFocusedWindow() read it, and 'focus' and 'blur' are emitted as it
//     changes, as the OS's are; a window come in front gives its page the keys, unless one of its pages has them;
//   - app.focus() and app.show() do nothing;
//   - the user's own pointer reaches none of its pages: macOS still gives a window's pages the moves, leaves and wheel
//     turns of a pointer over it, even one transparent and letting clicks through, so the user at work under it would
//     hover, scroll, or end a test's held button. A mouse event at the system's pointer is the user's, and is dropped
//     before the page or the app hears of it; a test's own, played (page.mouse, sendInputEvent), is elsewhere.
// It puts its own functions in place of Electron's (BaseWindow's show, showInactive, focus, blur and isFocused;
// BrowserWindow.getFocusedWindow; the app's focus and show), so the app and its tests call Electron as ever. Without the
// variable, `unseen()` does nothing: every call is Electron's own.
import { app, BaseWindow, BrowserWindow, screen, type WebContents, type WebContentsView } from "electron";

export const UNSEEN = process.env.LIGHTHOUSE_DESKTOP_UNSEEN === "1";

let front: BaseWindow | null = null; // the window in front, as this module keeps it
const followed = new WeakSet<BaseWindow>();

/** Out of sight and out of the pointer's way, above other apps' windows (not yet shown: shown by `showInactive`). */
function aside(w: BaseWindow): void {
  w.setOpacity(0);
  w.setIgnoreMouseEvents(true);
  w.setAlwaysOnTop(true, "floating");
}

/** `w` in front: the one before it told 'blur', `w` told 'focus'. */
function toFront(w: BaseWindow): void {
  if (front === w || w.isDestroyed()) return;
  const was = front;
  front = w;
  if (was && !was.isDestroyed()) was.emit("blur");
  w.emit("focus");
}

/** No window in front, if `w` was: told 'blur'. */
function offFront(w: BaseWindow): void {
  if (front !== w) return;
  front = null;
  if (!w.isDestroyed()) w.emit("blur");
}

/** `w`'s coming in front and leaving it followed, by what is emitted on it too (a test's 'focus' or 'blur'). */
function follow(w: BaseWindow): void {
  if (followed.has(w)) return;
  followed.add(w);
  // (a 'focus' emitted by a test: the one in front before told 'blur' first, as the OS does; toFront's own finds
  // `front` is `w` already)
  w.on("focus", () => {
    if (front === w) return;
    const was = front;
    front = w;
    if (was && !was.isDestroyed()) was.emit("blur");
  });
  w.on("blur", () => {
    if (front === w) front = null;
  });
  w.on("hide", () => offFront(w));
  w.on("minimize", () => offFront(w));
  w.on("closed", () => {
    if (front === w) front = null;
  });
}

/** The keys to `w`'s page, as the OS gives them to the page a window shows as it comes in front -- unless a page of it
 * (its own, or a native page over it: a Browser's) has them already. */
function keysTo(w: BaseWindow): void {
  if (!(w instanceof BrowserWindow) || w.isDestroyed()) return;
  const pages = w.contentView.children.map((v) => (v as WebContentsView).webContents).filter((wc) => wc && !wc.isDestroyed());
  if (!w.webContents.isFocused() && !pages.some((wc) => wc.isFocused())) w.webContents.focus();
}

/** Whether mouse event `m` is the user's, not a test's: at the system's pointer (within its rounding to a point). */
function users(m: Electron.MouseInputEvent): boolean {
  if (typeof m.globalX !== "number" || typeof m.globalY !== "number") return false;
  const at = screen.getCursorScreenPoint();
  return Math.abs(m.globalX - at.x) < 2 && Math.abs(m.globalY - at.y) < 2;
}

/** `wc`'s mouse events from the user's own pointer dropped: kept from its page, and from the app's listeners. */
function deafToUser(wc: WebContents): void {
  const emit = wc.emit;
  wc.emit = function (this: WebContents, name: string | symbol, ...args: unknown[]) {
    if (name === "before-mouse-event" && users(args[1] as Electron.MouseInputEvent)) {
      (args[0] as Electron.Event).preventDefault();
      return true;
    }
    return emit.call(this, name, ...args);
  } as typeof wc.emit;
}

/** The app out of the user's way, if LIGHTHOUSE_DESKTOP_UNSEEN=1 (module doc): called first, before any window is made. */
export function unseen(): void {
  if (!UNSEEN) return;
  if (process.platform === "darwin") app.setActivationPolicy("accessory");
  const base = BaseWindow.prototype;
  const showInactive = base.showInactive;
  app.on("web-contents-created", (_e, wc) => deafToUser(wc)); // (every page: a window's own, a Browser's)
  // every window aside as it is made (made hidden: the app's own with show: false while UNSEEN, main.ts)
  app.on("browser-window-created", (_e, w) => {
    follow(w);
    aside(w);
  });
  base.showInactive = function (this: BaseWindow) {
    follow(this);
    aside(this); // (again: a window may set its own opacity, as a drag's snapshot does)
    showInactive.call(this);
  };
  // (in front once what is under way is done, as the OS's 'focus' comes: after the window made is followed)
  base.show = function (this: BaseWindow) {
    this.showInactive();
    setTimeout(() => {
      if (this.isDestroyed() || !this.isVisible()) return;
      toFront(this);
      keysTo(this);
    }, 0);
  };
  base.focus = function (this: BaseWindow) {
    if (!this.isVisible()) this.showInactive();
    toFront(this);
    keysTo(this);
  };
  base.blur = function (this: BaseWindow) {
    offFront(this);
  };
  base.isFocused = function (this: BaseWindow) {
    return front === this;
  };
  BrowserWindow.getFocusedWindow = () =>
    front instanceof BrowserWindow && !front.isDestroyed() ? front : null;
  app.focus = () => {};
  app.show = () => {};
}
