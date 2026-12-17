// THE HOVER CARD'S POPUP (the manifest's [panel] popups "card"): the Sidebar's page again in a frame the page places
// beside the list's column -- outside the Sidebar's frame, which is only as wide as the column -- hung from a point on
// the column's right edge, level with the row it is of: below a point at the row's top where the row is in the frame's
// upper half, else above one at its bottom (the page turns it to the other side where there is no room). A popup hangs
// where it opened: another row hovered, the card is a popup anew at that row's place (the page keeps a frame of the
// popup's page loaded and waiting, so one opens at once); the same row's card drawn again, it is handed what it draws
// now, as it stays. What it draws is made here (CardWire: the home as the card reads it -- its group's alone, a folder's
// whole -- and the
// answers to what it asks of the panel), and what the reader does in it comes back the same way (CardSaid): the card
// host's call of that name, its arguments by id, run here as a press on the card in the panel's own page ran it.
import type { LighthousePopup } from "@lighthouse/kit/lighthouse";
import { appItem, key, taskId } from "@lighthouse/ui/home/keys";
import { lighthouse } from "../frame/features";
import { appsFound } from "../frame/apps";
import { appInfo } from "./apps";
import type { CardSaid, CardWire, Keys, WhatWire } from "./card-wire";
import type { CardEdit, CardHost, CardModel, CardWhat } from "./CardParts";
import { folderById } from "./folders";
import { cardGone, cardHovered, cardRelease } from "./hover-card";
import { S } from "./link";
import { CTX } from "./list";
import { type Hung } from "./menu-popup";
import { appTaskOf, taskOf } from "./tasks";
import type { Gatherer } from "./types";

/** The card's width (the page's card's), and its popup's box's edge either side. */
const CARD_W = 300,
  EDGE = 1;
/** A popup's distance from its anchor (the page's: features/apps/popups.ts's GAP). */
const GAP = 6;

/** What the card's page says of it now: whether it is one to use (`live`), the pointer on it, the focus in it, a menu
 * of it open. */
export const cardState = { live: false, hovered: false, focused: false, menu: false };

/** The card asked for: where it hangs (`at`: its row and place), and what it draws. */
let want: {
  at: string;
  anchor: { x: number; y: number; w: number; h: number };
  place: "below" | "above";
  wire: CardWire;
} | null = null;
let popup: LighthousePopup | null = null,
  popupAt = "",
  opening = false;
let host: CardHost | null = null;
/** Where the page placed the card open (its side of its anchor, its height: onPlace). */
let placedAs: { side: "above" | "below"; h: number } | null = null;
/** The card's top left, in the panel's own coordinates, as the page placed it (placePopup: at its anchor's left). */
function cardAt(): { x: number; y: number } | null {
  if (!want || !placedAs) return null;
  const a = want.anchor;
  return { x: a.x, y: placedAs.side === "below" ? a.y + a.h + GAP : a.y - GAP - placedAs.h };
}

/** Whether a card is shown (or opening). */
export const cardShown = (): boolean => !!want;

/** The keys `TabLine` asks of the card, by its kind (Card.tsx's, CardTask.tsx's). */
function tabKeys(w: CardWhat): string[] {
  if (w.kind === "folder") return [];
  const g = w.g.name;
  if (w.kind === "actor") {
    const t = taskOf(CTX, w.a);
    return [key(g, t === null ? w.a.channel : taskId(t))];
  }
  if (w.kind === "task") return [key(g, taskId(w.t.id))];
  const t = appTaskOf(CTX, w.o.id);
  return [key(g, t === null ? appItem(w.o.id) : taskId(t))];
}
const whatWire = (w: CardWhat): WhatWire =>
  w.kind === "actor"
    ? { kind: "actor", a: w.a.channel, shown: w.shown }
    : w.kind === "task"
      ? { kind: "task", t: w.t.id }
      : w.kind === "app"
        ? { kind: "app", o: w.o.id }
        : { kind: "folder", f: w.f.id, live: w.live, opened: [...w.opened], asking: w.asking, here: w.here };

/** What the card's page draws for `m` (`h`, the card's host as the panel has it). */
function wireOf(m: CardModel, live: boolean, label: string | null, h: CardHost): CardWire {
  const w = m.what,
    g = w.g;
  const tabs: CardWire["tabs"] = {};
  for (const k of tabKeys(w)) tabs[k] = h.tabAt(k);
  const f = w.kind === "folder" ? w.f : null;
  const home = S().home!;
  // a folder's card, its tree of every group's actors: the home whole; another's, its group's alone
  const gatherers = f ? home.gatherers : g ? [g] : [];
  return {
    home: { ...home, gatherers },
    g: g ? g.name : "",
    what: whatWire(w),
    edit: m.edit,
    live,
    label,
    snapshot: h.snapshot,
    besideKey: h.besideKey,
    seenAt: CTX.seenAt as Record<string, number>,
    opened: gatherers.flatMap((x) => x.agents.filter((a) => !!a.key && CTX.opened(a)).map((a) => a.key!)),
    apps: g ? CTX.apps(g.name) : [],
    found: appsFound(),
    tabs,
    nameNote: w.kind === "actor" ? h.nameNote(w.g, w.a) : "",
    start: f && g ? h.startInfo(g, f) : null,
    closeAsk: w.kind === "folder" && w.asking && w.live ? h.closeAsk(w.f) : null,
  };
}

/** The card for item `k` of the list or the rail (`from`), its row at `row` in the box at `box` (the panel's own
 * coordinates): opened beside the column there, or -- the same row's, open -- handed what it draws now. */
export function showCard(
  from: string,
  k: string,
  row: DOMRect,
  box: DOMRect,
  m: CardModel,
  live: boolean,
  label: string | null,
  h: CardHost,
): void {
  host = h;
  const wire = wireOf(m, live, label, h);
  const below = row.top + row.height / 2 < innerHeight / 2;
  const anchor = { x: Math.round(box.right + 8), y: Math.round(below ? row.top - GAP : row.bottom + GAP), w: 0, h: 0 };
  const at = `${from} ${k} ${anchor.x} ${anchor.y} ${below}`;
  cardState.live = live;
  want = { at, anchor, place: below ? "below" : "above", wire };
  if (popup && !popup.closed && popupAt === at) return void popup.post(wire);
  open();
}

function open(): void {
  if (opening || !want) return;
  const w = want;
  opening = true;
  lighthouse.ui
    .popup("card", { anchor: w.anchor, place: w.place, width: CARD_W + 2 * EDGE, height: [40, 1600], close: "press" })
    .then(
      (got) => {
        opening = false;
        popup = got;
        popupAt = w.at;
        cardState.hovered = cardState.focused = cardState.menu = false;
        placedAs = null;
        // (what the reader did in it runs though an act before it put the card away -- its × hides it, then closes
        // the app -- as long as the page has not closed it; what it says of the pointer and the focus, only while
        // it is the card)
        got.onMessage((m) => {
          if (popup === got || (!got.closed && "act" in (m as object))) said(m as CardSaid);
        });
        got.onPlace((p) => {
          if (popup === got) placedAs = { side: p.side, h: p.h };
        });
        got.onClose(() => {
          if (popup !== got) return;
          popup = null;
          popupAt = "";
          if (opening || !want) return; // (closed for the next, or put away here)
          want = null; // the page's: Esc, a press away, another popup opened, the panel out of sight
          cardGone();
        });
        if (!want) return got.close();
        if (want.at !== w.at) return open(); // (another row's meanwhile: that one)
        got.post(want.wire);
      },
      (e: unknown) => {
        opening = false;
        want = null;
        cardGone();
        console.error(`the hover card: ${(e as Error).message || e}`);
      },
    );
}

/** The card put away. */
export function cardShut(): void {
  want = null;
  const p = popup;
  popup = null;
  popupAt = "";
  cardState.hovered = cardState.focused = cardState.menu = false;
  p?.close();
}

/** A press's keys, as the card's host calls take an event. */
const evOf = (k: Keys | undefined) =>
  ({
    altKey: !!k?.alt,
    shiftKey: !!k?.shift,
    ctrlKey: !!k?.ctrl,
    metaKey: !!k?.meta,
    preventDefault() {},
    stopPropagation() {},
  }) as unknown as MouseEvent;
const G = (n: unknown): Gatherer | null => S().home!.gatherers.find((x) => x.name === n) || null;

/** The card's host calls its page makes, run here: each its arguments as the page sent them (a group by its name, an
 * actor by its channel, a folder or a task by its id, an app by its instance's id, a press by its keys). */
const ACTS: Record<string, (h: CardHost, ...a: never[]) => void> = {
  pick: (h, g: string, c: string, k: Keys) => h.pick(g, c, evOf(k)),
  selectApp: (h, g: string, id: string, k: Keys) => {
    const o = appInfo(g, id);
    if (o) h.selectApp(g, o, evOf(k));
  },
  appPanelMenu: (h, g: string, id: string, x: number, y: number) => {
    const o = appInfo(g, id),
      at = cardAt();
    if (!o || !at) return;
    // (the point in the card's page, in the panel's: the card put away after, as its row's right click does)
    h.appPanelMenu(g, o, { ...evOf(undefined), clientX: at.x + EDGE + x, clientY: at.y + EDGE + y } as never);
  },
  closeApp: (h, g: string, id: string) => {
    const o = appInfo(g, id);
    if (o) h.closeApp(g, o);
  },
  setSaved: (h, g: string, c: string, on: boolean) => {
    const a = G(g)?.agents.find((x) => x.channel === c);
    if (a) h.setSaved(g, a, on);
  },
  closeActor: (h, g: string, c: string, how: "close" | "discard") => {
    const gg = G(g),
      a = gg?.agents.find((x) => x.channel === c);
    if (gg && a) h.closeActor(gg, a, how);
  },
  togglePick: (h, g: string, c: string) => {
    const gg = G(g),
      a = gg?.agents.find((x) => x.channel === c);
    if (gg && a) h.togglePick(gg, a);
  },
  cardHide: (h) => h.cardHide(),
  openNotice: (h, g: string, id: string, n: object) => h.openNotice(g, id, n),
  dismissNotice: (h, g: string, id: string, n: object) => h.dismissNotice(g, id, n),
  editIn: (h, e: Omit<CardEdit, "n" | "value">) => h.editIn(e),
  editTyped: (h, v: string) => h.editTyped(v),
  editEnd: (h, keep: boolean) => h.editEnd(keep),
  editBlur: (h, n: number) => h.editBlur({ n } as CardEdit),
  deleteFolder: (h, id: number) => h.deleteFolder(id),
  reopenFolder: (h, id: number) => h.reopenFolder(id),
  pressClose: (h, id: number) => {
    const f = folderById(id);
    if (f) h.pressClose(f);
  },
  setHidden: (h, id: number, hide: boolean) => h.setHidden(id, hide),
  railDrill: (h, at: { f: number }) => h.railDrill(at),
  openInRail: (h, id: number) => h.openInRail(id),
  treeToggle: (h, id: number) => h.treeToggle(id),
  closeGo: (h, id: number) => {
    const f = folderById(id);
    if (f) h.closeGo(f);
  },
  closeCancel: (h) => h.closeCancel(),
  askFocus: (h, which: string) => h.askFocus(which),
  askOut: (h) => h.askOut(null as unknown as FocusEvent),
  // a start button: what it opens hung where the card does (the card gone as it opens: one popup at a time)
  startPress: (h, g: string, id: number | null) => {
    const gg = G(g);
    if (gg) h.startPress(gg, id === null ? null : folderById(id), hungHere());
  },
  // (step 25.3) an agent's executor: the picker of where it runs, hung where the card does
  executorPress: (h, g: string, c: string) => {
    const gg = G(g),
      a = gg?.agents.find((x) => x.channel === c);
    if (gg && a) h.executorPress(gg, a, hungHere());
  },
};
/** Where a popup opened from the card hangs: where the card does. */
const hungHere = (): Hung =>
  want
    ? { anchor: { ...want.anchor }, place: want.place }
    : { anchor: { x: innerWidth, y: 0, w: 0, h: 0 }, place: "below" };

/** What the reader did in the card. */
function said(m: CardSaid): void {
  if ("hover" in m) {
    cardState.hovered = m.hover;
    cardHovered(m.hover);
  } else if ("focus" in m) cardState.focused = m.focus;
  else if ("menu" in m) {
    cardState.menu = m.menu;
    if (!m.menu) cardRelease();
  } else if ("act" in m && host && ACTS[m.act]) {
    try {
      (ACTS[m.act] as (h: CardHost, ...a: unknown[]) => void)(host, ...(m.args || []));
    } catch (e) {
      console.error(`the hover card's ${m.act}:`, e);
    }
  }
}
