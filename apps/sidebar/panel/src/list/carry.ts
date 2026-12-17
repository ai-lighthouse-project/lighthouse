// DRAGGING IN THE SIDEBAR'S FRAME is the pointer's own, not the browser's drag and drop -- which no browser carries out
// of a frame to the page around it as the page's own (Firefox none at all; Chrome none across origins, as the Sidebar's
// is). A press on what the list drags (`data-carry`: a row, a folder's line, a tile of the rail) moved
// a few pixels picks it up: its own drag started (its dragstart, as the list's views handle it: drag.ts's startDrag),
// and played over the frame as the browser's would be -- its events sent to what is under the pointer, so the list's
// drops take it as they took the browser's (into a folder, the list's top, a task) -- and over the page
// as a drag of the Sidebar's (ui.drag): its label under the pointer, and a row of actors let go there the page's, as a
// row of its own list is (the work area offering its task beside the ones shown; a panel that takes drops given the
// actor). The press followed by the kit (lighthouse.ui.followPress), so the drag ends however it ends: Esc, the pointer
// taken away, or a release the frame never heard (let go over a native page of the desktop app, outside the window)
// gives it up. And what the page drags onto the Sidebar -- an actor's pane by its
// head, a screen tab -- given it where it is let go (its drop handler, ui.onDrop): played over the frame the same way,
// as the list's own drag of those items, so a folder's line or the list's head takes it as it takes a row.
import { listViews } from "@lighthouse/ui/home/list";
import { parse as parseKey } from "@lighthouse/ui/home/keys";
import { lighthouse } from "../frame/features";
import { carriedIn, draggedWith, endDrag, listDrag } from "./drag";
import { pressOver } from "./pressed";
import { S } from "./link";
import { actorTitle } from "./tasks";
import type { Gatherer } from "./types";

/** How far (px) the pointer goes, pressed, before the press is a drag. */
const STEP = 4;
/** What a press on starts no drag: a box, a row's own buttons. */
const BUSY = "input, textarea, select, [contenteditable], .act, .save-btn, .close-btn, .row-more, .pick, .crew-btn";

/** A DataTransfer of the drag's own (a browser that makes none: one that keeps what is set, as the list reads it). */
function transfer(): DataTransfer {
  try {
    return new DataTransfer();
  } catch {
    const data = new Map<string, string>();
    return {
      dropEffect: "move",
      effectAllowed: "move",
      get types() {
        return [...data.keys()];
      },
      setData: (k: string, v: string) => void data.set(k, v),
      getData: (k: string) => data.get(k) || "",
      clearData: () => data.clear(),
      setDragImage: () => {},
      files: [] as unknown as FileList,
      items: [] as unknown as DataTransferItemList,
    } as unknown as DataTransfer;
  }
}

/** A drag event of `type` sent to `on` at (x, y), carrying `data` -> whether what is there took it (its default
 * prevented: it may go there, or it went). */
function fire(type: string, on: Element, x: number, y: number, data: DataTransfer, related: Element | null): boolean {
  const init = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, relatedTarget: related };
  const ev =
    typeof DragEvent === "function" ? new DragEvent(type, { ...init, dataTransfer: data }) : new MouseEvent(type, init);
  if ((ev as DragEvent).dataTransfer !== data) Object.defineProperty(ev, "dataTransfer", { value: data }); // (WebKit's)
  on.dispatchEvent(ev);
  return ev.defaultPrevented;
}

/** A drag played over the frame: where it is now, whether what is there may take it. */
interface Over {
  data: DataTransfer;
  at: Element | null;
  takes: boolean;
}
/** The pointer at (x, y): what is under it told the drag left, came, is over it. Out of the frame, nothing under it. */
function overAt(o: Over, x: number, y: number): void {
  const inside = x >= 0 && y >= 0 && x < innerWidth && y < innerHeight;
  const under = inside ? document.elementFromPoint(x, y) : null;
  if (under !== o.at) {
    if (o.at) fire("dragleave", o.at, x, y, o.data, under);
    if (under) fire("dragenter", under, x, y, o.data, o.at);
    o.at = under;
  }
  o.takes = !!under && fire("dragover", under, x, y, o.data, null);
}
/** Let go at (x, y): dropped on what is under it, if it takes it -> whether it did. */
function dropAt(o: Over, x: number, y: number): boolean {
  overAt(o, x, y);
  if (o.at && o.takes) return fire("drop", o.at, x, y, o.data, null);
  if (o.at) fire("dragleave", o.at, x, y, o.data, null);
  return false;
}

/** The press that may become a drag: its pointer, where it began, what it pressed; once moving, the drag played, its
 * press followed (`unfollow`: its end). */
let press: {
  id: number;
  x: number;
  y: number;
  node: HTMLElement;
  moving: boolean;
  over: Over;
  unfollow: () => void;
} | null = null;

/** What the page is told is dragged: a row's actors and apps (their group's: the page carries it as its list's row), a
 * folder, groups -- each its label under the pointer. */
function itemOf(): Record<string, unknown> | null {
  const d = listDrag;
  if (!d) return null;
  const g = S().home?.gatherers.find((x) => x.name === d.g);
  if (d.cs) {
    const actor = d.cs.find((c) => !c.startsWith("app:"));
    const a = actor && g ? g.agents.find((x) => x.channel === actor) : null;
    const label =
      d.cs.length > 1
        ? `${d.cs.length} ${d.cs.some((c) => c.startsWith("app:")) ? "items" : "agents"}`
        : a
          ? actorTitle(a)
          : d.cs[0];
    return { kind: "sidebar.row", group: d.g, items: [...d.cs], ...(actor ? { channel: actor } : {}), label };
  }
  return { kind: "sidebar.folder", folder: d.folder, label: "Folder" };
}

/** The drag over: the pointer let go, its click taken (a drag is no press on what it began on). */
function over(dropped: boolean): void {
  const p = press;
  press = null;
  document.body.classList.remove("carrying");
  if (!p?.moving) return;
  p.unfollow(); // (the pointer let go)
  if (p.node.isConnected) fire("dragend", p.node, p.x, p.y, p.over.data, null);
  if (listDrag) endDrag();
  if (!dropped) return;
  const take = (ev: MouseEvent) => {
    ev.stopPropagation();
    ev.preventDefault();
  };
  document.addEventListener("click", take, { capture: true, once: true });
  setTimeout(() => document.removeEventListener("click", take, true), 0);
}

/** A drag begun at `ev` (its press moved): picked up as the list picks it up (its dragstart), its label given the
 * page. */
function begin(ev: PointerEvent): void {
  const p = press!,
    x = ev.clientX,
    y = ev.clientY;
  p.moving = true;
  // (the pointer this frame's while pressed, over the page too -- the kit's own drag keeps it there: ui.drag)
  p.unfollow = lighthouse.ui.followPress(p.node, ev, {
    move: (e) => {
      e.preventDefault(); // (no text picked on the way)
      overAt(p.over, e.clientX, e.clientY);
    },
    end: (up) => {
      if (press !== p) return;
      if (up) dropAt(p.over, up.clientX, up.clientY); // (out of the frame: the page's, as the kit tells it)
      over(!!up); // (none: cancelled, or let go where the frame never heard it -- given up)
    },
  });
  document.body.classList.add("carrying");
  document.getSelection()?.removeAllRanges();
  fire("dragstart", p.node, x, y, p.over.data, null);
  pressOver(); // (picked up from what was pressed: what came meanwhile drawn now -- pressed.ts)
  const item = itemOf();
  if (!item) return over(false); // (nothing picked up)
  overAt(p.over, x, y);
  void lighthouse.ui
    .drag(item as never, x, y)
    .then(() => {
      if (press === p && p.moving) over(false); // ended by the page before the pointer was let go: given up (Esc)
    })
    .catch(() => {});
}

/** What the page drags onto the Sidebar, let go at (x, y): an actor (its pane by its head), a screen tab (its tasks'
 * items, by group: a drag is one group's items) -> whether the list took it, as it takes a row of its own there. */
function dropped(item: Record<string, unknown>, x: number, y: number): boolean {
  const home = S().home;
  if (!home) return false;
  const named = (n: string): Gatherer | undefined => home.gatherers.find((g) => g.name === n);
  const tries: [Gatherer, string[]][] = [];
  if (item.kind === "actor" && typeof item.channel === "string") {
    const g = named(String(item.group || "")),
      a = g?.agents.find((x) => x.channel === item.channel);
    if (g && a) tries.push([g, draggedWith(g, a)]);
  } else if (item.kind === "lighthouse.tab" && Array.isArray(item.tasks)) {
    const by = new Map<string, string[]>();
    for (const k of (item.tasks as unknown[]).map((t) => parseKey(String(t)))) {
      const g = named(k.group);
      if (!g || !k.id) continue;
      const n = /^t(\d+)$/.exec(k.id);
      const t = listViews(home).tasks;
      const items = !n ? [k.id] : t ? Object.keys(t.tasked).filter((c) => t.tasked[c] === Number(n[1])) : [];
      by.set(g.name, [...(by.get(g.name) || []), ...items]);
    }
    for (const [gname, cs] of by) if (cs.length) tries.push([named(gname)!, cs]);
  }
  for (const [g, cs] of tries) {
    carriedIn(g, cs);
    const took = dropAt({ data: transfer(), at: null, takes: false }, x, y);
    if (listDrag) endDrag();
    if (took) return true;
  }
  return false;
}

/** The frame's presses and moves followed from now on; what the page drags onto it taken. */
export function start(): void {
  document.addEventListener(
    "pointerdown",
    (ev) => {
      const t = ev.target instanceof Element ? ev.target : null;
      const node = t?.closest<HTMLElement>("[data-carry]");
      if (ev.button !== 0 || !ev.isPrimary || !node || t!.closest(BUSY)) return;
      press = {
        id: ev.pointerId,
        x: ev.clientX,
        y: ev.clientY,
        node,
        moving: false,
        over: { data: transfer(), at: null, takes: false },
        unfollow: () => {},
      };
    },
    true,
  );
  document.addEventListener(
    "pointermove",
    (ev) => {
      const p = press;
      if (!p || ev.pointerId !== p.id || p.moving) return; // (a drag's moves: its follower's)
      if (!(ev.buttons & 1)) return over(false); // (let go where the frame never heard it: no drag)
      if (Math.hypot(ev.clientX - p.x, ev.clientY - p.y) < STEP) return;
      begin(ev);
    },
    true,
  );
  // (a press let go, or cancelled, before it was a drag: none; a drag's release, its follower's)
  const unpressed = (ev: PointerEvent) => {
    if (ev.pointerId === press?.id && !press.moving) over(false);
  };
  document.addEventListener("pointerup", unpressed, true);
  document.addEventListener("pointercancel", unpressed, true);
  lighthouse.ui.onDrop((item, x, y) => dropped(item as Record<string, unknown>, x, y));
}
