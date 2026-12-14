// DRAGGING BETWEEN APPS AND THE PAGE (protocol 1.4: ui.drag, the `drop` handler; the interface's README, "Slots and
// dragging"). A panel starts a drag with ui.drag(item, x, y) while a press is held: its kit hands the page the pointer
// as it moves (`_drag`, the panel's own coordinates: the press keeps the pointer's events in its frame) and as it is let
// go or given up (`_drag_end`). The page draws the item's label under the pointer and marks where it would go -- a
// panel that takes drops (its `drop` handler registered: the kit says so, `_drops`), never the one it came from; else
// the page itself, for what the page takes -- and, let go, gives it there: to the panel's `drop` (through the platform,
// over its own connection: its answer whether it took it), or to the page (an actor shown, a link or a file opened, as
// a click would: PaneHooks' `dropOnPage`) -- or, a drag the page carries as one of its own (PaneHooks' `carry`: a row of
// the Sidebar's, played over the page as a row of its own list is), there. The page's own drags (an actor's row of the list: HTML5's, carrying
// ITEM_TYPE) reach a panel's `drop` the same way (host.ts: its frame let through while one goes).
import { createElement } from "react";
import { ITEM_DRAG, ITEM_TYPE } from "../../core/features/contributions";
import { hold, madeNode, PAGE, type Held } from "../../core/ui/FrameHost";
import type { AppPane } from "./host";

export { ITEM_TYPE };

/** What is dragged: {kind, label?, ...}, as ui.drag names it. */
export type DragItem = Record<string, unknown> & { kind: string; label?: string };
/** The kinds the page itself takes, dropped on it. */
export const PAGE_KINDS = ["actor", "link", "file"];
/** Every app's pane open on the page (host.ts adds each), where a drag may go. */
export const openPanes = new Set<AppPane>();

type Target = { pane: AppPane } | { page: true } | null;
interface Dragging {
  from: AppPane;
  item: DragItem;
  ghost: HTMLElement;
  over: Target;
  /** carried by the page as a drag of its own (its panel's hooks' `carry`: a row of the Sidebar's) */
  carried: boolean;
}
let dragging: Dragging | null = null;

/** Whether a drag of the page's own (the pointer's, from a panel) is going on. */
export const isDragging = (): boolean => !!dragging;

const labelOf = (item: DragItem): string =>
  String(item.label || item.text || item.href || item.path || item.channel || item.kind).slice(0, 80);

// THE DRAG'S LABEL under the pointer: React's (the frame host's, at the page's own level), made as a drag starts and
// gone as it ends; where it is, set on it as the pointer moves (dragMove)
let label: Held | null = null;
function drawLabel(text: string | null): HTMLElement | null {
  label?.release();
  label = null;
  if (text === null) return null;
  const got: { node?: HTMLElement } = {};
  label = hold(
    PAGE,
    createElement("div", { className: "drag-label", ref: (e: HTMLElement | null) => void (e && (got.node = e)) }, text),
  );
  return got.node || null;
}

/** Where a point of the page (its own coordinates) would take what is dragged from `from`. */
export function targetAt(x: number, y: number, item: DragItem, from: AppPane | null): Target {
  for (const el of document.elementsFromPoint(x, y)) {
    if (el.closest(".drag-label")) continue;
    if (el instanceof HTMLIFrameElement) {
      const pane = [...openPanes].find((p) => p.frame === el);
      return pane && pane !== from && pane.takesDrops ? { pane } : null;
    }
    const node = el.closest(".app-pane");
    if (node) {
      const pane = [...openPanes].find((p) => p.node === node);
      return pane && pane !== from && pane.takesDrops ? { pane } : null;
    }
    return PAGE_KINDS.includes(item.kind) ? { page: true } : null;
  }
  return null;
}

function mark(t: Target): void {
  for (const p of openPanes) p.node.classList.toggle("drop-here", !!t && "pane" in t && t.pane === p);
  document.documentElement.toggleAttribute("data-drop-page", !!t && "page" in t);
}

const onFrame = (p: AppPane, x: number, y: number): [number, number] => {
  const r = p.frame.getBoundingClientRect();
  return [r.left + x, r.top + y];
};

/** (1.25) An agent's item ("actor") naming it both ways, `agent` and `channel` (its name before), whichever it was
 * given -- as the page's own say it (moves.ts). Error: the two name different agents. */
export function agentNamed(item: DragItem): DragItem {
  if (item.kind !== "actor") return item;
  const channel = typeof item.channel === "string" ? item.channel : "";
  const agent = typeof item.agent === "string" ? item.agent : "";
  if (channel && agent && channel !== agent) throw new Error("ui.drag: an agent's item naming two agents");
  return { ...item, channel: channel || agent, agent: channel || agent };
}

/** A panel's ui.drag: the drag started, from where the press is (`x`, `y`: the panel's own). */
export function dragStart(from: AppPane, a: Record<string, unknown>): { started: true } {
  const given = a.item as DragItem;
  if (!given || typeof given !== "object" || typeof given.kind !== "string" || !given.kind)
    throw new Error("ui.drag: an item, {kind, ...}");
  const item = agentNamed(given);
  if (dragging) dragDone(null);
  const ghost = madeNode(drawLabel(labelOf(item)), "the drag's label");
  dragging = { from, item, ghost, over: null, carried: false };
  document.documentElement.setAttribute("data-panel-drag", "");
  const [x, y] = onFrame(from, Number(a.x) || 0, Number(a.y) || 0);
  dragging.carried = !!from.hooks.carry?.("start", item, x, y, from);
  dragMove(from, a);
  return { started: true };
}

/** The pointer moved, in the panel's own coordinates: the label under it, where it would go marked. */
export function dragMove(from: AppPane, a: Record<string, unknown>): null {
  if (!dragging || dragging.from !== from) return null;
  const [x, y] = onFrame(from, Number(a.x) || 0, Number(a.y) || 0);
  dragging.ghost.style.transform = `translate(${Math.round(x + 12)}px, ${Math.round(y + 14)}px)`;
  if (dragging.carried) {
    from.hooks.carry!("over", dragging.item, x, y, from);
    return null;
  }
  dragging.over = targetAt(x, y, dragging.item, from);
  mark(dragging.over);
  return null;
}

function dragDone(d: Dragging | null): void {
  const was = d || dragging;
  if (!d && was?.carried) was.from.hooks.carry?.("end", was.item, 0, 0, was.from); // (another drag begun: this one given up)
  if (was) drawLabel(null);
  dragging = null;
  mark(null);
  document.documentElement.removeAttribute("data-panel-drag");
}

/** The press let go (`cancel`: the drag given up -- Esc, the pointer lost): given where it is -> {dropped, on}. */
export async function dragEnd(from: AppPane, a: Record<string, unknown>): Promise<{ dropped: boolean; on?: string }> {
  const d = dragging;
  if (!d || d.from !== from) return { dropped: false };
  if (a.x !== undefined && a.y !== undefined) dragMove(from, a);
  const over = d.over;
  dragDone(d);
  if (d.carried) {
    const [x, y] = onFrame(from, Number(a.x) || 0, Number(a.y) || 0);
    const took = from.hooks.carry!(a.cancel ? "end" : "drop", d.item, x, y, from);
    return took ? { dropped: true, on: "page" } : { dropped: false };
  }
  if (a.cancel || !over) return { dropped: false };
  const [x, y] = onFrame(from, Number(a.x) || 0, Number(a.y) || 0);
  return give(over, d.item, x, y, from);
}

/** `item` given to `over`, let go at the page's (`x`, `y`) -> {dropped, on}. */
export async function give(
  over: Target,
  item: DragItem,
  x: number,
  y: number,
  from: AppPane | null,
): Promise<{ dropped: boolean; on?: string }> {
  if (!over) return { dropped: false };
  if ("pane" in over) {
    const r = over.pane.frame.getBoundingClientRect();
    const took = await over.pane.drop(item, x - r.left, y - r.top).catch(() => false);
    return took ? { dropped: true, on: over.pane.app.name } : { dropped: false };
  }
  const took = from ? await Promise.resolve(from.hooks.dropOnPage?.(item, from)).catch(() => false) : false;
  return took ? { dropped: true, on: "page" } : { dropped: false };
}

/** The panel that takes drops under a point of the page, for the page's own drags: the one whose frame holds it -- of
 * the side slot's alone, the drag says so (ITEM_DRAG "side": a pane's or a tab's, the Sidebar's to take). */
function paneUnder(x: number, y: number): AppPane | null {
  const side = document.documentElement.getAttribute(ITEM_DRAG) === "side";
  for (const p of openPanes) {
    if (!p.takesDrops || !p.node.isConnected || p.node.closest("[hidden]")) continue;
    if (side && p.app.slot !== "side") continue;
    const r = p.frame.getBoundingClientRect();
    if (r.width && r.height && x >= r.left && x < r.right && y >= r.top && y < r.bottom) return p;
  }
  return null;
}

// The page's own HTML5 drags carrying an item (the list's actor rows, which mark the root so as they start, ITEM_DRAG:
// their rows stop the event): while one goes, the frames of panels that take drops let it through (apps.css), and over
// one of them -- whatever the page draws over the work area meanwhile (a task offered beside the others) -- it is that
// panel's: heard first, here (capture), and handed to it where it is let go (host.ts's `drop`). Over as it ends.
if (typeof document !== "undefined") {
  const over = (ev: DragEvent): AppPane | null =>
    document.documentElement.hasAttribute(ITEM_DRAG) && ev.dataTransfer?.types.includes(ITEM_TYPE)
      ? paneUnder(ev.clientX, ev.clientY)
      : null;
  for (const kind of ["dragenter", "dragover"] as const)
    document.addEventListener(
      kind,
      (ev) => {
        const p = over(ev);
        mark(p ? { pane: p } : null);
        if (!p) return;
        ev.preventDefault();
        ev.stopPropagation();
      },
      true,
    );
  document.addEventListener(
    "drop",
    (ev) => {
      const p = over(ev);
      if (!p) return;
      ev.preventDefault();
      ev.stopPropagation();
      let item: DragItem | null = null;
      try {
        item = JSON.parse(ev.dataTransfer!.getData(ITEM_TYPE)) as DragItem;
      } catch {
        /* not one: nothing handed */
      }
      const r = p.frame.getBoundingClientRect();
      if (item && typeof item.kind === "string") void p.drop(item, ev.clientX - r.left, ev.clientY - r.top);
    },
    true,
  );
  for (const kind of ["dragend", "drop"] as const)
    document.addEventListener(
      kind,
      () => {
        document.documentElement.removeAttribute(ITEM_DRAG);
        if (!dragging) mark(null);
      },
      true,
    );
}
