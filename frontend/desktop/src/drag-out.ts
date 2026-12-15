// A DRAG OUT OF A WINDOW, IN THE APP (DESIGN.md, step 29.2; drags.ts settles what it follows): while a pane, an item's
// row or a screen tab is dragged in a platform's window (its preload's agApp.dragOut, as the drag starts), a SNAPSHOT
// of it -- that part of the page pictured, a Browser's native page over it pictured too (browsers.ts's picturesIn); else
// a plain box named after it -- in a window of its own: no frame, never in front of the keys, the mouse going through
// it, made the first time the pointer is out of the window the drag came from (none for a drag that stays in it), out of
// sight while the pointer is back over that window, and under the pointer, the point held kept under it, while it is
// out. The part of the page is pictured as the drag starts, before the page marks the drag over it. The first time it is
// out, the window the drag would open is loaded out of sight
// (`prepare`: main.ts's), so that let go there, it is shown at once where the snapshot is. Whatever way the drag ends
// -- let go (the page's agApp.dragOutEnd, after any window it opened), given up (Esc, back inside), the window it came
// from closed, hidden or no longer in front, the button seen let go in that window with the page saying nothing of it
// (drags.ts's letGoBy: its mouse events, its frames' too), or followed too long -- `end` stops the following and closes
// the snapshot: at once, or once the window shown in its place is up. Since 29.3 the window is a whole Lighthouse: it
// goes around the snapshot's place, as much of it around what was dragged as the window it came from has (`place`); and
// while a tab is over another window's tabs' bar, which would take it, the snapshot is out of sight (`covered`).
import { app, BrowserWindow, nativeTheme, screen, type NativeImage } from "electron";
import { Follower, keptOn, letGoBy, type DragAsk, type MouseSeen, type Point } from "./drags.ts";
import { grownBy, opening, type Bounds } from "./windows.ts";

/** A native page of the window's, pictured: where it is in the window's content (its points), as a data URL. */
export type Picture = Bounds & { url: string };

export interface DragHooks {
  /** the native pages of the window shown within `rect` (its content's points), pictured */
  pictures: (rect: Bounds) => Promise<Picture[]>;
  /** the pointer out of the window for the first time: the window the drag would open loaded out of sight, its
   * content at `place` */
  prepare: (place: Bounds) => void;
  /** the following over by itself: the window it came from gone, or followed too long */
  gone: () => void;
}

const OPACITY = 0.92; // the snapshot's: what is under it seen a little, as it is carried
const SHOWN_THEN = 150; // ms the snapshot stays over the window shown in its place: that window surely drawn by then
const JPEG = 88; // the pictures' quality: a whole screen's picture taken and carried in a moment
const PICTURED = 1000; // ms the page waits, at most, for its part to be pictured

/** The snapshot's page: its pictures (or its name) drawn by `draw`, as its content is laid out on the screen. */
const PAGE = `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;overflow:hidden;background:transparent}
#c{position:absolute;inset:0;border-radius:10px;overflow:hidden;box-sizing:border-box;border:1px solid rgba(128,128,128,.4)}
#c img{position:absolute;display:block}
#c .name{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
font:500 14px -apple-system,BlinkMacSystemFont,system-ui,sans-serif;opacity:.7}
</style></head><body><div id="c"></div><script>
function draw(d){const c=document.getElementById("c");c.style.background=d.dark?"#1b1b1d":"#fafafa";
c.style.color=d.dark?"#e8e8ea":"#1b1b1d";
const img=(url,x,y,w,h)=>{const i=new Image();i.src=url;i.style.left=x+"%";i.style.top=y+"%";i.style.width=w+"%";
i.style.height=h+"%";c.append(i)};
if(d.base)img(d.base,0,0,100,100);else{const n=document.createElement("div");n.className="name";n.textContent=d.name;c.append(n)}
for(const p of d.pieces)img(p.url,p.x/d.w*100,p.y/d.h*100,p.width/d.w*100,p.height/d.h*100)}
</script></body></html>`)}`;

/** Where the system's pointer is -- or, played by a test (a test can't move the system's: e2e/page.ts), where
 * `app.agPointer` says (none: over the window the drag came from). */
function pointer(): Point | null {
  const played = (app as { agPointer?: () => Point | null }).agPointer;
  return played ? played() : screen.getCursorScreenPoint();
}
const jpeg = (img: NativeImage): string => `data:image/jpeg;base64,${img.toJPEG(JPEG).toString("base64")}`;
const zoomOf = (w: BrowserWindow): number => {
  const z = w.isDestroyed() ? 1 : w.webContents.getZoomFactor();
  return Number.isFinite(z) && z > 0 ? z : 1;
};

/** A drag out of window `source` (module doc), followed from now till `end`. */
export class DragOut {
  private snap: BrowserWindow | null = null;
  private drawn: Promise<void> = Promise.resolve();
  private readonly shot: ReturnType<DragOut["shoot"]>;
  private readonly size: { width: number; height: number };
  private readonly follower: Follower;
  private prepared = false;
  private shown = false; // (wanted in sight: the pointer out)
  private hid = false; // (29.3: another window's tabs' bar under the pointer, to take it)
  private over = false;
  private readonly blurred = () => this.hooks.gone();
  // (its button let go, as the window's mouse events say: the page's own word of it may never come)
  private readonly mouse = (_e: unknown, m: MouseSeen) => letGoBy(m) && this.follower.letGo();
  readonly ask: DragAsk;
  readonly source: BrowserWindow;
  private readonly hooks: DragHooks;
  /** Once the part of the page dragged is pictured (PICTURED at most): the page may draw its marks over it from then. */
  readonly pictured: Promise<void>;

  constructor(ask: DragAsk, source: BrowserWindow, hooks: DragHooks) {
    this.ask = ask;
    this.source = source;
    this.hooks = hooks;
    const z = zoomOf(source);
    const size = (this.size = {
      width: Math.max(1, Math.round(ask.size.w * z)),
      height: Math.max(1, Math.round(ask.size.h * z)),
    });
    const shot = (this.shot = this.shoot(z));
    this.pictured = Promise.race([shot.then(() => {}), new Promise<void>((r) => setTimeout(r, PICTURED))]);
    this.follower = new Follower({ x: ask.hold.x * z, y: ask.hold.y * z }, size, {
      cursor: pointer,
      source: () => (source.isDestroyed() || !source.isVisible() ? null : source.getContentBounds()),
      out: (place) => this.out(place),
      back: () => this.back(),
      gone: () => this.hooks.gone(),
    });
    source.once("blur", this.blurred); // (no longer in front: another app's, or a window of the app's own)
    source.webContents.on("before-mouse-event", this.mouse);
    this.follower.start();
  }

  /** Where the window the drag would open goes, let go now: around the snapshot's place (what is dragged there, the
   * window's list and bars around it), as a window of its own opens on the snapshot's display -- none while the pointer
   * is over the window it came from. */
  place(): Bounds | null {
    const at = this.follower.outside ? this.follower.place : null;
    if (!at) return null;
    const middle = { x: Math.round(at.x + at.width / 2), y: Math.round(at.y + at.height / 2) };
    const area = screen.getDisplayNearestPoint(middle).workArea;
    return keptOn(opening(grownBy(at, this.ask.around, zoomOf(this.source)), area), area);
  }

  /** (29.3) Another window's tabs' bar, which would take what is dragged, under the pointer (`on`), or no longer: the
   * snapshot out of sight meanwhile. */
  covered(on: boolean): void {
    if (this.over || this.hid === on) return;
    this.hid = on;
    const snap = this.snap;
    if (!snap || snap.isDestroyed()) return;
    if (on) {
      if (snap.isVisible()) snap.hide();
    } else if (this.shown) void this.drawn.then(() => this.shown && !this.hid && !snap.isDestroyed() && snap.showInactive());
  }

  /** The drag over (module doc): no longer followed, its snapshot closed -- at once, or once `shown` (the window shown
   * in its place) is up, the snapshot held where it is meanwhile. */
  end(shown?: Promise<void>): void {
    this.over = true;
    this.follower.stop();
    if (!this.source.isDestroyed()) {
      this.source.removeListener("blur", this.blurred);
      this.source.webContents.removeListener("before-mouse-event", this.mouse);
    }
    const snap = this.snap,
      held = this.shown;
    this.snap = null;
    this.shown = false;
    if (!snap || snap.isDestroyed()) return;
    if (!shown || !held) return snap.destroy();
    void shown.then(() => setTimeout(() => !snap.isDestroyed() && snap.destroy(), SHOWN_THEN));
  }

  // the snapshot's window, made the first time it is wanted: its pictures drawn in it as its page loads
  private snapWindow(): BrowserWindow {
    if (this.snap) return this.snap;
    const snap = (this.snap = new BrowserWindow({
      ...this.size,
      show: false,
      frame: false,
      transparent: true,
      hasShadow: true,
      focusable: false,
      skipTaskbar: true,
      resizable: false,
      movable: false,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      alwaysOnTop: true,
      webPreferences: { sandbox: true, contextIsolation: true, backgroundThrottling: false },
    }));
    snap.setIgnoreMouseEvents(true);
    snap.setOpacity(OPACITY);
    this.drawn = this.draw(snap, this.shot);
    return snap;
  }

  // the pointer out: the snapshot under it (and the window it would open loaded, the first time)
  private out(place: Bounds): void {
    if (this.over) return;
    if (!this.prepared) {
      this.prepared = true;
      this.hooks.prepare(this.place() ?? place);
    }
    const snap = this.snapWindow();
    if (snap.isDestroyed()) return;
    snap.setBounds(place);
    if (this.shown) return;
    this.shown = true;
    // (in sight once drawn: never an empty frame first -- nor over another window's bar taking it)
    void this.drawn.then(() => {
      if (this.shown && !this.hid && this.snap === snap && !snap.isDestroyed() && !snap.isVisible()) snap.showInactive();
    });
  }
  // the pointer back over the window it came from: the snapshot put away
  private back(): void {
    this.shown = false;
    if (this.snap && !this.snap.isDestroyed() && this.snap.isVisible()) this.snap.hide();
  }

  // the part of the page dragged pictured -- a Browser's pages in it too: where it is in the window, and its pictures
  private async shoot(z: number): Promise<{ rect: Bounds; base: string | null; pieces: Picture[] }> {
    const shot = this.ask.shot;
    let base: string | null = null;
    let pieces: Picture[] = [];
    let rect: Bounds = { x: 0, y: 0, width: 1, height: 1 };
    if (shot && !this.source.isDestroyed()) {
      rect = {
        x: Math.round(shot.x * z),
        y: Math.round(shot.y * z),
        width: Math.max(1, Math.round(shot.w * z)),
        height: Math.max(1, Math.round(shot.h * z)),
      };
      const [img, pics] = await Promise.all([
        this.source.webContents.capturePage(rect).catch(() => null),
        this.hooks.pictures(rect).catch(() => [] as Picture[]),
      ]);
      if (img && !img.isEmpty()) base = jpeg(img);
      pieces = pics.map((p) => ({ ...p, x: p.x - rect.x, y: p.y - rect.y }));
    }
    return { rect, base, pieces };
  }
  // ...drawn in the snapshot `snap`, as its page loads
  private async draw(snap: BrowserWindow, shot: ReturnType<DragOut["shoot"]>): Promise<void> {
    const loaded = snap.loadURL(PAGE).catch(() => {});
    const { rect, base, pieces } = await shot;
    await loaded;
    if (snap.isDestroyed()) return;
    const d = {
      base,
      pieces: base ? pieces : [],
      name: this.ask.spec.name || "",
      dark: nativeTheme.shouldUseDarkColors,
      w: rect.width,
      h: rect.height,
    };
    await snap.webContents.executeJavaScript(`draw(${JSON.stringify(d)})`).catch(() => {});
  }
}
