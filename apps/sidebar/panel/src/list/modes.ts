// ------------------------------------------------------------------ the list folded, in the Sidebar's frame
// The list's shape: "list"; or folded to a rail ("folded"), the actors at work or wanting the reader as their avatars --
// the Sidebar's panel's mode, the rail its "compact" one: its fold button asks the page for it (ui.set_mode: the
// column's width is the page's), drawn so at once, and the page's word (ui.mode) has the last say, kept by the page.
// Hidden, sliding out, every actor full screen: the page's, around the frame.
import { lighthouse } from "../frame/features";
import * as prefs from "../page/prefs";
import { cardDraw, cardHide, cardsDrawn, hover, start as startCard } from "./hover-card";
import { listDrag, markDragged } from "./drag";
import { isOpenFolder, toggleFolder } from "./folders";
import type { ListButtonsInfo } from "./host";
import { S } from "./link";
import { CTX, listView, renderAgents } from "./list";
import { LIST_HOST } from "./list-host";
import { folderKey } from "./model";
import { drawListButtons as drawButtonsIn, drawRail, loadRail, railReady } from "./modes-mount";
import type { RailHost } from "./Rail";
import { buildRail, type RailAt } from "./rail-model";
import type { Totals } from "./groups";

type Mode = ListButtonsInfo["mode"];
export let listMode: Mode = "list";
export function setListMode(to: string | null | undefined, keep = true): void {
  let mode = to as Mode;
  if (!["list", "folded"].includes(mode)) mode = "list";
  const was = listMode;
  listMode = mode;
  document.documentElement.classList.toggle("list-folded", mode === "folded");
  drawListButtons();
  if (keep && mode !== was) void lighthouse.ui.setMode(mode === "folded" ? "compact" : "whole").catch(() => {});
  if (S().home && mode !== was) renderAgents();
}
// its buttons (ListButtons.tsx), as the list is: folded (or open again), and hidden (or kept open); none over the whole
// page -- at the list's head, and over the rail; and every actor over the whole page (or back), in the top bar
export const listButtonsInfo = (): ListButtonsInfo => ({ mode: listMode, hidden: false, pane: true });
function drawListButtons() {
  drawButtonsIn(document.getElementById("list-btns")!, listButtonsInfo(), LIST_HOST);
}
// (hidden, and sliding out: the page's, around the frame)
export function setListHidden(): void {}
// The list in the shape it is in: the rail drawn from the home (the list itself is drawn all the same).
export function renderFolded(): void {
  if (listMode === "folded") renderRail();
  if (hover.from === "rail" && listMode !== "folded") cardHide();
}
// The rail: the list, small (Rail.tsx, from rail-model.ts's model), one tree from its top as the list's: its folders
// folded to their names and counts, or open in place -- hovered, a folder's card has its buttons (CardFolder.tsx); its
// saved and closed lines, as the reader checks at its foot (railShow); its actors' tiles. A double-click on a folder's
// name shows only it (railDrill). Dragged (every selected one with it) onto a folder's name, the name drilled into or a
// step of the path over it, an actor is filed there (railDragged).
// The rail drilled into a folder: only the tree from there, under "Up" and "Root". `railAt`: {f} (a folder's id), or
// null: the list's top. Kept across reloads; gone (the folder deleted): the top.
export const RAIL_AT_KEY = "ag-platform-rail-at";
const readAt = (): RailAt | null => {
  const v = prefs.json(RAIL_AT_KEY) as { at?: RailAt } | null;
  return v && v.at && typeof v.at.f === "number" ? { f: v.at.f } : null;
};
export let railAt: RailAt | null = readAt();
let railMoved = false; // stepped in or out: the rail drawn from its top
export const sameAt = (x: RailAt | null, y: RailAt | null): boolean => (!x && !y) || (!!x && !!y && x.f === y.f);
function railGo(at: RailAt | null) {
  railAt = at;
  railMoved = true;
  prefs.keep(RAIL_AT_KEY, { at: railAt });
  cardHide();
  renderRail();
}
export const railDrill = (at: RailAt): void => {
  if (!sameAt(at, railAt)) railGo(at);
};
// In the page's top bar, beside its logo, whatever shape the list is in: every actor not in a hidden folder, counted by
// what they do (Totals.tsx draws them; `t`, groups.ts's totals, the list's view-model's). The whole home's, wherever the
// list or the rail is, so what needs the reader elsewhere still shows.
export const drawTotals = (t: Totals): void => void t; // (the top bar's: the page's)
// The rail shows only what the reader checks at its foot, over every gatherer and drilled in alike, kept in this
// browser, each unchecked at first: "folders" -- unchecked, only the folders with an actor not closed in them, at any
// depth; "saved", "closed" -- their lines (unchecked, none: only those of them open in a pane, in view).
const RAIL_SHOW_KEY = "ag-platform-rail-show";
const railShow = (() => {
  const v = { folders: false, saved: false, closed: false };
  const k = (prefs.json(RAIL_SHOW_KEY) || {}) as Record<string, unknown>;
  for (const n of Object.keys(v) as (keyof typeof v)[]) v[n] = k[n] === true;
  return v;
})();
function setRailShow(what: keyof typeof railShow, on: boolean) {
  railShow[what] = on;
  prefs.keep(RAIL_SHOW_KEY, railShow);
  renderRail();
}
// A busy folder (an actor not closed in it) is open in the rail unless the reader folded it there (busyFolded, kept in
// this browser) -- forgotten once it is busy no more, so it opens again the next time; any other folder open or not as
// the list has it.
export const BUSY_FOLDED_KEY = "ag-platform-rail-busy-folded";
const busyFolded = new Set((prefs.list(BUSY_FOLDED_KEY) as string[] | null) || []);
const keepBusyFolded = () => prefs.keep(BUSY_FOLDED_KEY, [...busyFolded]);
/** What carry-over.ts rewrote of the rail's in this browser, read again. */
export function railReread(): void {
  railAt = readAt();
  busyFolded.clear();
  for (const k of (prefs.list(BUSY_FOLDED_KEY) as string[] | null) || []) busyFolded.add(k);
}
const railOpen = (id: number, busy: boolean) => (busy ? !busyFolded.has(folderKey(id)) : isOpenFolder(id));
function railFold(id: number, busy: boolean) {
  if (!busy) return toggleFolder(id);
  const k = folderKey(id);
  if (busyFolded.has(k)) busyFolded.delete(k);
  else busyFolded.add(k);
  keepBusyFolded();
  renderAgents();
}
// what the rail calls of the page (Rail.tsx's RailHost): the list's own, and the rail's
let railHost: RailHost | null = null;
const RAIL_HOST = (): RailHost =>
  (railHost ??= {
    ...LIST_HOST,
    ctx: CTX,
    railGo,
    railDrill,
    railFold,
    setRailShow,
    railSpring: (id, busy) => {
      if (!railOpen(id, busy)) railFold(id, busy);
    },
  });
function renderRail() {
  if (!railReady()) return void loadRail().then(() => listMode === "folded" && renderRail()); // (its chunk, first)
  const rail = document.getElementById("rail")!;
  const m = buildRail(CTX, listView(), {
    show: { ...railShow },
    busyFolded,
    at: railAt,
    dragging: !!listDrag,
  });
  if (m.forget.length) {
    for (const k of m.forget) busyFolded.delete(k); // busy no more
    keepBusyFolded();
  }
  drawRail(rail, m, RAIL_HOST());
  cardsDrawn(); // (a pointer at rest over it: no card for what is under it now, till it moves)
  const list = rail.querySelector(".r-actors");
  if (railMoved && list) {
    list.scrollTop = 0;
    list.scrollLeft = 0;
  }
  railMoved = false;
  markDragged(); // drawn mid-drag: what is dragged, still shown as it
  if (hover.from === "rail") cardDraw();
}
// An actor dragged from the rail (drag.ts's startDrag): the rail drawn again with every folder -- those the foot's
// "folders" leaves out too, folded -- so it can be dropped in one (rail-model.ts's `dragging`); as it was once
// the drag is over (endDrag, `revealed`). Drawn next, not now: the browser takes what is dragged's picture first.
export function railDragged(): void {
  if (listMode !== "folded" || railShow.folders) return;
  setTimeout(() => {
    if (!listDrag || listMode !== "folded") return;
    listDrag.revealed = true;
    renderRail();
  }, 0);
}
// An actor selected: the page's (layout.show, layout.follow) -- nothing of the Sidebar's.
export async function select(g: string, c: string): Promise<void> {
  void [g, c];
}
// What this module did as the panel's script ran: the rows' hover card; the shape as the page says it (ui.mode).
export function start(): void {
  startCard(); // the rows' hover card (hover-card.ts)
  lighthouse.ui.mode((m) => setListMode(m === "compact" ? "folded" : "list", false));
}
// What the old page's modules import of these from here, as they did: the hover card (card.ts)
export { cardDraw, cardRelease, hover } from "./hover-card";
