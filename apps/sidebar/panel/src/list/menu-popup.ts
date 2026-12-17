// A MENU OF THE LIST'S -- a row's "+" and "⋯", what apps offer on an actor's row, the selection bar's Move to… -- as a
// popup of the Sidebar's own ("menu", the manifest's [panel] popups): the panel's page again in a frame the page places
// below the button it hangs from, outside the Sidebar's frame, which is only as wide as the list's column (a menu in it
// would be cut off at its edge). Its items drawn from what is handed it here (MenuWire), the one chosen handed back (its
// index) and run here as the list's own menus ran it, given the button; a new agent's line's Browse… asking here for a
// folder's folders (StartBoxList: answered by listing.ts). Closed as the page closes a popup -- Esc, a press
// away -- or here, by a press on its button again, or once the item chosen has run. One at a time: another popup of
// the Sidebar's (a menu, the hover card) opened closes it.
import type { LighthousePopup } from "@lighthouse/kit/lighthouse";
import { lighthouse } from "../frame/features";
import type { AgentPicked, ItemWire, MenuSaid, MenuWire, StartBoxList } from "./card-wire";
import { answerList } from "./listing";
import type { MenuInfo } from "./host";

/** The menu's width (the list's drop-downs': 250 to 380 wide by what they say -- a popup's is set as it opens). */
export const MENU_WIDTH = 300;

/** A node as markup, for the menu's page to draw it again (the list's own marks and icons: an image, a stroke). */
export function htmlOf(node: Node | null | undefined): string {
  if (!node) return "";
  const box = document.createElement("span");
  box.append(node.cloneNode(true));
  return box.innerHTML;
}

/** What a menu's page draws of `m` (its items' marks, else their icon by `icon`). */
export function menuWire(m: MenuInfo, icon: (name: string, size: number) => Node): MenuWire {
  return {
    head: m.head,
    title: m.title ?? null,
    sub: m.sub ?? null,
    items: m.items.map((it): ItemWire =>
      it.sep
        ? { sep: true }
        : {
            html: htmlOf(it.mark || icon(it.icon || "app", 16)),
            text: it.text,
            note: it.note ?? null,
            depth: it.depth || 0,
            ...(it.small ? { small: true } : {}),
            ...(it.picks ? { picks: it.picks } : {}),
            ...(it.acts?.length
              ? { acts: it.acts.map((a) => ({ html: htmlOf(icon(a.icon, 14)), label: a.label })) }
              : {}),
          },
    ),
  };
}

/** Where a popup hangs from: `el`'s box, in the panel's own coordinates. */
export const rectOf = (el: Element) => {
  const r = el.getBoundingClientRect();
  return { x: r.left, y: r.top, w: r.width, h: r.height };
};
/** A place a popup hangs from that is no button of the panel's -- the hover card's anchor, a press in the card (its
 * page's) opening it, the card gone as it opens -- and the side it opens on. */
export interface Hung {
  anchor: { x: number; y: number; w: number; h: number };
  place: "below" | "above";
}
/** What a popup hangs from: a button of the panel's (below it), or a place (Hung). */
export type HungFrom = HTMLElement | Hung;
export const buttonOf = (at: HungFrom): HTMLElement | null => (at instanceof HTMLElement ? at : null);
export const hungAt = (at: HungFrom): Hung => (at instanceof HTMLElement ? { anchor: rectOf(at), place: "below" } : at);

/** The menu open now, by its button. */
let shown: { button: HTMLElement | null; close: () => void } | null = null;
/** Whether `button`'s menu is open. */
export const menuOpenFrom = (button: HTMLElement | null): boolean => !!shown && !!button && shown.button === button;
/** Whether a menu of the Sidebar's is open now. */
export const menuShown = (): boolean => !!shown;

/** Menu `wire` opened below `at` (a button, or a place), `run(i, picked)` running the item chosen (a new agent's line:
 * what its drop-downs said); `done(why)` once it closes -- "chose", or the page's word: "esc", "away", "closed"
 * (another popup opened), "gone" -> what closes it from here. */
export function openMenu(
  at: HungFrom,
  wire: MenuWire,
  run: (i: number, picked?: AgentPicked, act?: number) => void,
  done: (why: string) => void,
): () => void {
  shown?.close();
  const button = buttonOf(at),
    hung = hungAt(at);
  let popup: LighthousePopup | null = null,
    over = false;
  const finish = (why: string) => {
    if (over) return;
    over = true;
    if (shown === me) shown = null;
    popup?.close();
    done(why);
  };
  const me = { button, close: () => finish("closed") };
  shown = me;
  lighthouse.ui
    .popup("menu", { anchor: hung.anchor, place: hung.place, width: MENU_WIDTH, height: [40, 640], close: "press" })
    .then(
      (got) => {
        popup = got;
        if (over) return got.close();
        got.onClose((why) => finish(String(why || "closed")));
        got.onMessage((m) => {
          const asks = m as Partial<StartBoxList>; // (a line's Where's Browse…: a folder's folders asked here)
          if (asks.list && typeof asks.list === "object") return answerList(got, asks.list);
          const said = m as MenuSaid;
          if (typeof said.chose !== "number") return;
          finish("chose");
          run(said.chose, said.picked, said.act);
        });
        got.post(wire);
      },
      (e: unknown) => {
        console.error(`the list's menu: ${(e as Error).message || e}`);
        finish("gone");
      },
    );
  return me.close;
}

/** The panel's keys taken back from a popup that had them (Esc closed it): `el` focused again. */
export function focusBack(el: HTMLElement | null): void {
  if (!el || !el.isConnected) return;
  void lighthouse.ui
    .requestFocus()
    .catch(() => {})
    .then(() => el.focus());
}
