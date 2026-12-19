// THE HOVER CARD an actor shows while hovered, in the rail or the list (or in focus from the keys): its avatar and name,
// its gatherer and harness, its directory, its status, when it last did something and its size, what it was last asked
// (under its name, if it has one), its recap, what runs in the background -- a task's, an app's and a folder's too
// (Card.tsx draws it). A popup of the Sidebar's own (card-popup.ts: the frame is only as wide as
// the list's column), beside the rail or the list, level with the actor. It waits a moment the first time
// (HOVER_WAIT), then follows the pointer from actor to actor at once; none over an actor's own buttons, which say what
// they do. Kept by where it came from and the actor's key (data-card): the rail or the list drawn again under it, the
// card is said again from the new data, at the actor's new place. A pointer at rest brings up no card for what was drawn
// under it since (`pointer`: a task an app joined, its row in the actor's place) until it moves. Where there is no
// hovering (a touch screen), the actor's title says it instead.
import { parse as parseKey } from "@lighthouse/ui/home/keys";
import { appInfo } from "./apps";
import { cardShut, cardShown, cardState, showCard } from "./card-popup";
import type { CardEdit, CardHost, CardWhat } from "./CardParts";
import {
  deleteFolder,
  dropFolderClosing,
  folderById,
  folderClosing,
  nameFolder,
  pressClose,
  reopenFolder,
  setFolderClosing,
  closeFolder,
  showFolder,
} from "./folders";
import { L, S, snap } from "./link";
import { startsIn } from "./folder-groups";
import { CTX, renderAgents, setHidden, tabAt } from "./list";
import { LIST_HOST } from "./list-host";
import { menuShown } from "./menu-popup";
import { listMode, railAt, railDrill, sameAt } from "./modes";
import { itemNamed, nameItem } from "./naming";
import { boxShown } from "./start-popup";
import { isAppItem, APP_ITEM } from "./task-acts";
import { actorTitle, appTitle, taskById, taskName } from "./tasks";
import { executorOf } from "@lighthouse/ui/home/executors";
import { appNamed } from "../frame/apps";
import { openExecutorBox } from "../frame/executors";

export const HOVERS = matchMedia("(hover: hover)");
const HOVER_WAIT = 250,
  CARD_ON_THE_WAY = 250;
type From = "rail" | "agents";
export const hover = {
  from: null as From | null,
  key: null as string | null,
  shown: false,
  timer: undefined as ReturnType<typeof setTimeout> | undefined,
  keys: false,
};
// A POINTER AT REST, the list or the rail drawn again under it: the element now under it -- a task's row where its actor's
// was, an app having joined the task -- is told so (Chromium's pointerover with no move), and would bring up a live card
// over what was just opened (the app's panel, its native page hidden under the card), held there by a pointer that never
// moved -- or never left as the frame saw it (the desktop app's tests, its window out of sight: no pointerleave). So a card
// for another item than the one shown waits for the pointer to move in the box (`held`), as no card comes back over what
// a click opened till it does; the pointer moving there since the last draw (`moved`), shown as ever. Firefox tells
// nothing of a row moved under a pointer at rest -- the rows slide to their places by transforms (slide.ts), which it
// never hit-tests again -- so once they have, what is under the pointer where it was last seen in the box (`at`) is
// asked of the box itself, and taken as that pointerover would be (`drawn`: the latest draw's ask alone).
const pointer = {
  moved: false,
  held: null as { from: From; key: string } | null,
  at: null as { from: From; x: number; y: number } | null,
  drawn: 0,
};
/** The item a pointer over `t` would show the card of: none over an actor's own buttons, which say what they do. */
function itemAt(t: Element | null): string | null {
  const at = t && t.closest<HTMLElement>("[data-card]");
  return at && !t!.closest(".save-btn, .close-btn, .f-acts, .pick") ? at.dataset.card! : null;
}
/** Item `k` come under the pointer in `from`: at rest since the last draw, the card shown put away and `k`'s held till
 * the pointer moves; else its card, as ever. */
function cameUnder(from: From, k: string | null): void {
  pointer.held = null;
  if (k && !pointer.moved && !(k === hover.key && from === hover.from)) {
    pointer.held = { from, key: k }; // (drawn under a pointer at rest: its card once the pointer moves)
    // (DESIGN.md 44.8) and the card shown put away: its item is no longer under the pointer -- the list moved under
    // it (an app's row come into the Apps part above), the row it was of drawn elsewhere, not gone
    if (hover.shown) cardHide();
    return;
  }
  hoverTo(from, k);
}
/** The list or the rail drawn again (list.ts, modes.ts): the pointer at rest over it, till it moves -- and what is under
 * it once its rows have slid (slideList, just after), unless the pointer has moved or left since, or the card is the
 * keys'. */
export function cardsDrawn(): void {
  pointer.moved = false;
  const at = pointer.at,
    drawn = ++pointer.drawn;
  if (!at) return;
  const still = () => drawn === pointer.drawn && !pointer.moved && pointer.at === at && !hover.keys;
  requestAnimationFrame(() => {
    const box = document.getElementById(at.from);
    const sliding = (box ? box.getAnimations({ subtree: true }) : []).filter((a) =>
      Number.isFinite(Number(a.effect?.getComputedTiming().endTime)),
    );
    void Promise.all(sliding.map((a) => a.finished.catch(() => {}))).then(() =>
      requestAnimationFrame(() => {
        if (still()) cameUnder(at.from, itemAt(document.elementFromPoint(at.x, at.y)));
      }),
    );
  });
}
const HOVER_FROM: Record<From, () => boolean> = {
  rail: () => listMode === "folded",
  agents: () => listMode === "list",
};
function hoverTo(from: From | null, k: string | null) {
  clearTimeout(hover.timer);
  if (!k) {
    hover.timer = setTimeout(cardLetGo, cardLive() ? 300 : 120);
    return;
  }
  if (k === hover.key && from === hover.from && hover.shown) return;
  const go = () => {
    if (menuShown() || boxShown()) return; // (a menu or a box of the Sidebar's open: no card in its place)
    hover.from = from;
    hover.key = k;
    hover.shown = true;
    cardDraw();
  };
  // a live card shown: the pointer, on its way to it, may cross another item -- switched only once it lingers there
  // (CARD_ON_THE_WAY), the card's own pointerenter keeping it
  if (hover.shown && cardLive()) hover.timer = setTimeout(go, CARD_ON_THE_WAY);
  else if (hover.shown) go();
  else hover.timer = setTimeout(go, HOVER_WAIT);
}
// Put away -- by a click on what it says, too: the rows and tiles under a pointer at rest stay the same elements as
// they are drawn again, so no card comes back over what the click opened until the pointer moves
export function cardHide(): void {
  clearTimeout(hover.timer);
  hover.from = null;
  hover.key = null;
  hover.shown = false;
  cardEdit = null;
  dropFolderClosing("card");
  cardShut();
}
/** The card's popup closed by the page (Esc, a press away, another popup of the Sidebar's opened): put away so. */
export function cardGone(): void {
  clearTimeout(hover.timer);
  hover.from = null;
  hover.key = null;
  hover.shown = false;
  cardEdit = null;
  dropFolderClosing("card");
}
// A LIVE card -- a folder's, in the rail; a task's or an app's -- is one to use, not only read: the pointer may go onto
// it, and it stays while the pointer, a menu opened from it, or its name box is on it, or something starts (cardLetGo);
// its buttons do what the list's do on the folder's line, its name box names there (cardEdit), and a click on one of
// its actors shows it.
const cardLive = () => cardShown() && cardState.live;
function cardLetGo() {
  if (cardLive() && S().starting) {
    hover.timer = setTimeout(cardLetGo, 300); // what it started: its answer, first
    return;
  }
  // (what the card's page says: the pointer on it, the focus in its name box or its question, its menu open)
  if (cardLive() && (cardState.hovered || ((cardEdit || folderClosing) && cardState.focused) || cardState.menu)) return;
  cardHide();
}
/** The pointer onto the card (its page's word): kept; off a live one, let go of a moment later. */
export function cardHovered(on: boolean): void {
  if (on) clearTimeout(hover.timer);
  else if (cardLive()) hoverTo(hover.from, null);
}
// a menu opened from the card closed: the card let go of too, once the pointer is not on it
export function cardRelease(): void {
  if (cardLive() && !cardState.hovered) hoverTo(hover.from, null);
}
export function cardDraw(): void {
  const box = hover.from && document.getElementById(hover.from);
  const at = box && [...box.querySelectorAll<HTMLElement>("[data-card]")].find((n) => n.dataset.card === hover.key);
  const { group: gname, id: channel } = parseKey(hover.key);
  const c = channel || "";
  // a folder's by its id alone (a folder is no group's: step 35); the rest by their group
  const f = /^folder:\d+$/.test(c) ? folderById(Number(c.slice(7))) : null;
  const g = f ? null : S().home!.gatherers.find((x) => x.name === gname),
    a = g && g.agents.find((x) => x.channel === channel);
  const t = g && !a && /^task:\d+$/.test(c) ? taskById(CTX, Number(c.slice(5))) : null;
  const o = g && !a && isAppItem(c) ? appInfo(g.name, c.slice(APP_ITEM.length)) : null;
  if (!box || !at || !(f || (g && (a || t || o))) || !HOVER_FROM[hover.from!]()) {
    cardHide();
    return;
  }
  // a task's: in the list too -- but one shown by the keys (a row in focus) only read: its buttons are the pointer's;
  // an agent's too (step 25.3: its Chat and its executor, each a button)
  const live = !snap() && !hover.keys && (!!a || !!t || !!o || (hover.from === "rail" && !!f));
  const label = !live
    ? null
    : a
      ? `The agent ${actorTitle(a)}`
      : t
        ? `The task ${taskName(CTX, g!, t)}`
        : o
          ? `The app ${appTitle(o)}`
          : `The folder ${f!.name}`;
  if (cardOpen.key !== hover.key) cardOpen = { key: hover.key, ids: new Set() }; // another card: its tree as it starts
  const asking = !!f && !!folderClosing && folderClosing.from === "card" && folderClosing.id === f.id;
  const what: CardWhat = f
    ? {
        kind: "folder",
        g: startsIn(CTX, f.id),
        f,
        live,
        opened: cardOpen.ids,
        asking,
        here: sameAt(railAt, { f: f.id }),
      }
    : t
      ? { kind: "task", g: g!, t }
      : o
        ? { kind: "app", g: g!, o }
        : {
            kind: "actor",
            g: g!,
            a: a!,
            shown: hover.from === "agents" && L.panes.isAt(L.panes.focusedActor(), g!.name, a!.channel),
          };
  showCard(
    hover.from!,
    hover.key!,
    at.getBoundingClientRect(),
    box.getBoundingClientRect(),
    { what, edit: cardEdit && cardEdit.key === hover.key ? cardEdit : null },
    live,
    label,
    CARD_HOST(),
  );
}
// What is in a card (Card.tsx, CardFolder.tsx): an actor's, a task's and an app's -- live in the list and the rail:
// their items each a button, an app's notifications -- a folder's (live in the rail: its buttons as its line's in the
// list, its tree opened in place by a click, `cardOpen`, for as long as the card shows that folder). What a press on it
// does is the page's (CARD_HOST).
let cardOpen = { key: null as string | null, ids: new Set<number>() };
// The card's name box: a folder named or made (`cardEdit`: {id -- null, made in `parent` -- parent}), or a task or an
// app ({g, item}: naming.ts's itemNamed), as the list's own box does,
// which is out of sight with the list folded -- in the card it was opened in only (its `key`), each a box of its own
// (`n`). Enter, or leaving it, keeps what is typed; Esc, or nothing typed, leaves it. One a draw takes away (the card is
// another's now: the card's page says so) is not left by the reader: kept, for the card again.
let cardEdit: (CardEdit & { key: string | null }) | null = null,
  cardEdits = 0;
function editInCard(edit: Omit<CardEdit, "n" | "value">) {
  const g = S().home!.gatherers.find((x) => x.name === edit.g);
  const item = edit.item && g ? itemNamed(g, edit.item) : null;
  if (edit.item && !item) return;
  cardEdit = {
    ...edit,
    n: ++cardEdits,
    key: hover.key,
    ...(item ? { kind: item[0], auto: item[3] } : {}),
    value: item
      ? item[2]
      : edit.id !== null && edit.id !== undefined
        ? (folderById(edit.id) || { name: "" }).name || ""
        : "",
  };
  cardDraw(); // its box focused as it opens, all of it selected
}
function endCardEdit(keep: boolean) {
  const e = cardEdit;
  if (!e) return;
  cardEdit = null;
  if (keep && e.item) void nameItem(e.g, e.item, e.value);
  else if (keep) nameFolder(e.id ?? null, e.parent ?? null, e.value);
  if (cardShown()) cardDraw();
}
// what a card calls of the page (Card.tsx's CardHost)
let cardHost: CardHost | null = null;
const CARD_HOST = (): CardHost =>
  (cardHost ??= {
    ...LIST_HOST,
    ctx: CTX,
    tabAt,
    cwdOf: (a) => L.panes.cwdOf(a),
    tilde: (p) => L.code.tildePath(p, S().home!.home_dir),
    actorLogo: (a) => L.appActors.actorLogo(a),
    cardHide,
    openNotice: (gname, id, n) => L.notify.openNotice(gname, id, n),
    dismissNotice: (gname, id, n) => L.notify.dismissNotice(gname, id, n),
    startInfo: (g, f) => L.panes.cardStart(g, f),
    startPress: (g, f, button) => L.panes.cardStartPress(g, f, button),
    executor: (g, a) => executorOf(CTX, g.name, a, (app) => !!appNamed(app)?.executor),
    executorPress: (g, a, at) => {
      cardHide(); // (one popup at a time: the picker where the card was)
      if (at) openExecutorBox(g, a, at);
    },
    editIn: editInCard,
    editEnd: endCardEdit,
    editTyped: (v) => {
      if (cardEdit) cardEdit.value = v;
    },
    // (the card's page has said it was the reader leaving it, not a draw taking it away: by its number)
    editBlur: (e) => {
      if (cardEdit && cardEdit.n === e.n) endCardEdit(true);
    },
    deleteFolder: (id) => void deleteFolder(id),
    reopenFolder: (id) => void reopenFolder(id),
    setHidden: (id, hide) => void setHidden(id, hide),
    railDrill,
    pressClose: (f) => pressClose(f, "card", cardDraw),
    openInRail: (id) => {
      showFolder(id, true);
      renderAgents();
    },
    treeToggle: (id) => {
      if (cardOpen.ids.has(id)) cardOpen.ids.delete(id);
      else cardOpen.ids.add(id);
      cardDraw();
    },
    closeGo: (f) => {
      cardHide();
      setFolderClosing(null);
      void closeFolder(f);
    },
    closeCancel: () => {
      dropFolderClosing("card");
      cardDraw();
    },
    // the focus gone from its question (a click elsewhere): taken back, the card let go of once the pointer is off it
    // (the card's page has said whether the focus went elsewhere in the card)
    askOut: () => {
      setTimeout(() => {
        if (!folderClosing || folderClosing.from !== "card" || cardState.focused) return;
        dropFolderClosing("card");
        if (cardLive() && !cardState.hovered) cardHide();
        else cardDraw();
      }, 0);
    },
  });
// What this module did as the page's script ran: the list's and the rail's rows hovered, or in focus from the keys
export function start(): void {
  for (const from of Object.keys(HOVER_FROM) as From[]) {
    const box = document.getElementById(from)!;
    box.addEventListener("pointerover", (ev) => {
      if (ev.pointerType === "touch") return;
      hover.keys = false;
      pointer.at = { from, x: ev.clientX, y: ev.clientY };
      cameUnder(from, itemAt(ev.target as Element));
    });
    box.addEventListener("pointermove", (ev) => {
      if (ev.pointerType === "touch") return;
      pointer.at = { from, x: ev.clientX, y: ev.clientY };
      pointer.moved = true;
      const h = pointer.held;
      if (!h || h.from !== from) return;
      pointer.held = null;
      hover.keys = false;
      hoverTo(from, h.key);
    });
    box.addEventListener("pointerleave", () => {
      pointer.at = null;
      pointer.held = null;
      hoverTo(from, null);
    });
    box.addEventListener("focusin", (ev) => {
      // a row's or a tile's main button, or a name, in focus from the keys
      const t = ev.target as HTMLElement;
      const at = t.closest<HTMLElement>("[data-card]");
      const main = at && (t === at || (t.parentElement === at && t.matches(".a-main, .r-main")));
      if (main && t.matches(":focus-visible")) {
        hover.shown = true;
        hover.keys = true;
        hoverTo(from, at!.dataset.card!);
      }
    });
    box.addEventListener("focusout", () => hoverTo(from, null));
    // the list scrolled under it: put away (a popup hangs where it was opened; the next row hovered, its card)
    box.addEventListener(
      "scroll",
      () => {
        if (hover.shown && hover.from === from) cardHide();
      },
      true,
    );
  }
  addEventListener("resize", () => {
    if (hover.shown) cardDraw();
  });
}
