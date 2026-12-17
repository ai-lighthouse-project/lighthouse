// DRAGGING an actor's row -- every selected one's, if it is selected -- or a folder's line, onto a folder's line (into
// it) or the list's head (to its top): `listDrag`, what is dragged -- items of one group, or a folder (drag-rules.ts
// says what it may do). A drop only files: no one's group changes by it (step 35). The list and the rail draw each row by its key, so the row dragged stays the same element as they are drawn
// again meanwhile; over when it says (dragend) -- its own listener, so said even by a row drawn elsewhere
// meanwhile (a folder opened round it) -- or a drop anywhere. A folder held over for DROP_OPEN_MS opens. The rail's
// actors are dragged so too, onto its names (modes.ts's railDragged: the folders it leaves out shown while one is).
import { ITEM_DRAG, ITEM_TYPE } from "../frame/contributions";
import { key } from "@lighthouse/ui/home/keys";
import { cardHide } from "./hover-card";
import * as DR from "./drag-rules";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import { fileItems, moveFolder } from "./folders";
import type { AnyDrag } from "./host";
import { L } from "./link";
import { clearPicks, CTX, picked, picks, renderAgents } from "./list";
import { railDragged } from "./modes";
import { taskItems, taskOf } from "./tasks";
import type { Actor, Gatherer } from "./types";

/** What is dragged, and what the drag has done meanwhile: the rail's folders shown for it, a folder about to open, its
 * task offered to the work area (features/layout/work-area.ts). */
export interface ListDrag extends DR.Drag {
  revealed: boolean;
  spring: ReturnType<typeof setTimeout> | undefined;
  offered?: boolean;
}
export let listDrag: ListDrag | null = null;
const DROP_OPEN_MS = 700;
/** What the rules read of the page now (read when asked: the modules of the list load each other in a ring). */
export const RULES: DR.Rules = {
  get ctx() {
    return CTX;
  },
};
const evOf = (ev: AnyDrag) => ev as globalThis.DragEvent;

/** Items `cs` of group `g` dragged, or folder `f`. */
export function startDrag(ev: AnyDrag, g: Gatherer | null, what: { cs?: string[]; folder?: number }): void {
  if (listDrag) endDrag();
  const e = evOf(ev);
  const target = e.target instanceof Element ? e.target : null;
  listDrag = {
    g: g ? g.name : "",
    cs: what.cs || null,
    folder: what.folder ?? null,
    revealed: false,
    spring: undefined,
  };
  const from = e.currentTarget instanceof Element ? e.currentTarget : target;
  if (from) from.addEventListener("dragend", endDrag, { once: true });
  e.dataTransfer!.effectAllowed = "move";
  e.dataTransfer!.setData("text/plain", what.cs ? what.cs.join(",") : `folder:${what.folder}`);
  // (1.4) an actor's row: the actor, for a panel that takes drops (features/apps/drag.ts) -- of several, the first
  const actor = (what.cs || []).find((c) => !c.startsWith("app:"));
  if (actor && g) {
    const a = g.agents.find((x) => x.channel === actor);
    const label = (a && (a.name?.text || a.channel)) || actor;
    e.dataTransfer!.setData(ITEM_TYPE, JSON.stringify({ kind: "actor", channel: actor, group: g.name, label }));
    document.documentElement.setAttribute(ITEM_DRAG, ""); // (its row stops the event: told here, not heard)
  }
  if (what.cs && what.cs.length > 1) {
    // several: said on what is dragged
    const ghost = Object.assign(document.createElement("div"), {
      className: "drag-ghost",
      textContent: `${what.cs.length} ${what.cs.some((c) => c.startsWith("app:")) ? "items" : "agents"}`,
    });
    document.body.append(ghost);
    e.dataTransfer!.setDragImage(ghost, 14, 14);
    setTimeout(() => ghost.remove(), 0);
  }
  markDragged();
  cardHide();
  railDragged();
}
/** What the page drags onto the list (carry.ts: an actor's pane, a screen tab) taken as a drag of the list's own of
 * group `g`'s items `cs`, to be played over it where it is let go. */
export function carriedIn(g: Gatherer, cs: string[]): void {
  if (listDrag) endDrag();
  listDrag = { g: g.name, cs, folder: null, revealed: false, spring: undefined };
}
// what is dragged, shown so -- again after the list, or the rail, is drawn mid-drag (the rail's by their data-card, its
// \u0000 one CSS.escape cannot write)
export function markDragged(): void {
  const d = listDrag;
  if (!d) return;
  const keys = d.cs ? d.cs.map((c) => `${d.g}/${c}`) : [`folder:${d.folder}`];
  for (const k of keys)
    for (const n of document.querySelectorAll(`#agents [data-key="${CSS.escape(k)}"]`)) n.classList.add("dragging");
  const cards = new Set(d.cs ? d.cs.map((c) => key(d.g, c)) : []);
  for (const n of document.querySelectorAll<HTMLElement>("#rail .r-actor[data-card]"))
    if (cards.has(n.dataset.card!)) n.classList.add("dragging");
}
// An actor's row dragged: the selection, if it is in it; else it -- one of a task, the task: all in it, which are in one
// place
export function draggedWith(g: Gatherer, a: Actor): string[] {
  if (picked(g, a) && picks.cs.size > 1) return [...picks.cs];
  const id = taskOf(CTX, a);
  return id === null ? [a.channel] : taskItems(CTX, g, id);
}
export function endDrag(): void {
  const d = listDrag;
  if (!d) return;
  listDrag = null;
  clearTimeout(d.spring);
  for (const n of document.querySelectorAll(":is(#agents, #rail) :is(.dragging, .drop-on)"))
    n.classList.remove("dragging", "drop-on");
  if (d.revealed) renderAgents(); // the rail, its folders shown for the drag: as it was again
  if (d.offered) L.panes.moveEnd(); // over the work area too: its cover put away (features/layout/work-area.ts)
}
const canDrop = (id: number | null) => DR.canDrop(RULES, listDrag, id);
// What is dragged dropped on a line or a name (`ev.currentTarget`): into folder `id` (null: the list's top); `open`,
// what opens when one is held over it -- the list's and the rail's (React's handlers, Boxes.tsx's drops)
export function dropEnter(ev: AnyDrag, id: number | null, open: () => void): void {
  if (!canDrop(id)) return;
  const n = evOf(ev).currentTarget as Element,
    d = listDrag!;
  evOf(ev).preventDefault();
  n.classList.add("drop-on");
  clearTimeout(d.spring);
  d.spring = setTimeout(() => {
    if (listDrag && canDrop(id)) open();
  }, DROP_OPEN_MS);
}
export function dropOver(ev: AnyDrag, id: number | null): void {
  if (!canDrop(id)) return;
  evOf(ev).preventDefault();
  evOf(ev).dataTransfer!.dropEffect = "move";
}
export function dropLeave(ev: AnyDrag): void {
  const n = evOf(ev).currentTarget as Element;
  if (n.contains(evOf(ev).relatedTarget as Node | null)) return;
  n.classList.remove("drop-on");
  if (listDrag) clearTimeout(listDrag.spring);
}
export function dropDone(ev: AnyDrag, id: number | null): void {
  if (!canDrop(id)) return;
  evOf(ev).preventDefault();
  evOf(ev).stopPropagation(); // (a folder's line in the list's head's: not dropped there too)
  const a = DR.dropOf(RULES, listDrag!, id);
  endDrag();
  if (a.do === "folder") void moveFolder(a.folder, a.id);
  else {
    if (a.picks) clearPicks(false);
    void fileItems(a.g, a.items, a.id);
  }
}
/** A folder's line dragged. */
export const dragFolder = (ev: AnyDrag, f: TreeFolder): void => startDrag(ev, null, { folder: f.id });

// What this module did as the page's script ran: a drop anywhere ends a drag, after the line's own
export function start(): void {
  document.addEventListener(
    "drop",
    () => {
      if (listDrag) setTimeout(endDrag, 0);
    },
    true,
  );
}
