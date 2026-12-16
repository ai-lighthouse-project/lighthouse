// A START BOX of the list's -- a new actor's directory and the harness it runs on (the rail's card's "+ actor" where no
// directory is known or starting there failed, the list head's "+" for an actor on its own), an app's folder and the
// harness its agent runs on ("+"'s "<app>…") -- as a popup of the Sidebar's own ("start", the manifest's [panel]
// popups): the panel's page again in a frame the page places below the button it hangs from (or the place: the hover
// card's, the card gone as it opens), outside the Sidebar's frame, which is only as wide as the list's column. One at a
// time with the Sidebar's other popups: a box opened from a menu's item takes the menu's place. What it draws is handed
// it here (StartBoxWire); a harness chosen comes back with the directory typed (StartBoxSaid), and is started here --
// the box told it is starting, then closed once it has, or told why not, for another try. Closed as the page closes a
// popup (Esc, a press away), or here: its button pressed again, or started. `rowPop`: what is open, by its button's
// key (the list's "+" says it is expanded by it). Its Browse… asks here for a folder's folders (StartBoxList), the
// popup having no connection of its own: answered from docs.listing (StartBoxListed).
import type { GalaxiaPopup } from "@galaxia/kit/galaxia";
import { listingVia, listVia, type ListFolders } from "@galaxia/ui/FolderBrowser";
import { LOCAL } from "@galaxia/ui/home/executors";
import { galaxia } from "../frame/features";
import type {
  ExecutorBoxSaid,
  ExecutorBoxWire,
  StartBoxList,
  StartBoxListed,
  StartBoxSaid,
  StartBoxTold,
  StartBoxWire,
} from "./card-wire";
import { buttonOf, focusBack, hungAt, type HungFrom } from "./menu-popup";

/** A start box's width (the page's start boxes': 440), its popup's box's edge counted either side. */
export const BOX_WIDTH = 442;

/** What is open of the start pieces: its button's key ("" none), and its button. */
export const rowPop: { key: string; el: HTMLElement | null } = { key: "", el: null };

let shown: { key: string; close: () => void } | null = null;

/** A folder's folders on This Mac, as a start box's Browse… shows them (the Sidebar's docs.listing). */
export const listFolders = listVia((dir, root) => galaxia.docs.listing(dir, root));
/** A folder's folders on `machine` (none, or This Mac: listFolders; another: the platform's machines.listing (a read, under organize), its folders
 * only, nothing placed there) -- what a start box's Browse… walks on the machine it starts on. */
export const listFoldersOn = (machine?: string): ListFolders =>
  !machine || machine === LOCAL ? listFolders : listingVia((dir) => galaxia.system.machines.listing(machine, { dir }));
/** A start box's ask for a folder's folders answered in it. */
function answerList(popup: GalaxiaPopup, { n, dir, machine }: StartBoxList["list"]): void {
  const tell = (listed: StartBoxListed["listed"]) => popup.post({ listed } satisfies StartBoxListed);
  listFoldersOn(machine)(String(dir)).then(
    (got) => tell({ n, got }),
    (e: unknown) => tell({ n, error: String((e as Error)?.message || e) }),
  );
}

/** The start box open, closed. */
/** Whether a start box of the Sidebar's is open now. */
export const boxShown = (): boolean => !!shown;
export function closeBox(): void {
  shown?.close();
}
const watchers = new Set<() => void>();
/** `told` each time what is open of the start pieces changes (popOpen) -- a menu's button (Menus.tsx's), to say it has
 * something open while a box one of its items opened hangs from it. -> what stops it. */
export function watchPop(told: () => void): () => void {
  watchers.add(told);
  return () => {
    watchers.delete(told);
  };
}

/** Something of the start pieces open from `key`'s button (`button`), or none (key ""): told its button. */
export function popOpen(key: string, button: HTMLElement | null): void {
  if (rowPop.el && rowPop.el !== button) rowPop.el.setAttribute("aria-expanded", "false");
  rowPop.key = key;
  rowPop.el = button;
  button?.setAttribute("aria-expanded", key ? "true" : "false");
  for (const told of watchers) told();
}

/** Box `wire` opened from `at`, its key `key`: `go(said)` what the reader's choice starts -- a start box's harness and
 * directory, the executor picker's machine and folder (step 25.3) -- thrown: why not, said in the box; `failed(why)`,
 * said once the box is gone (a start that failed after it closed). */
export function openBox(
  key: string,
  at: HungFrom,
  wire: StartBoxWire | ExecutorBoxWire,
  go: (said: StartBoxSaid | ExecutorBoxSaid) => Promise<unknown>,
  failed: (why: string) => void,
): void {
  shown?.close();
  const button = buttonOf(at),
    hung = hungAt(at);
  let popup: GalaxiaPopup | null = null,
    over = false,
    busy = false;
  const finish = (why: string) => {
    if (over) return;
    over = true;
    if (shown === me) shown = null;
    if (rowPop.key === key) popOpen("", null);
    button?.setAttribute("aria-expanded", "false");
    popup?.close();
    if (why === "esc") focusBack(button); // (the keys the popup's: given back to its button)
  };
  const me = { key, close: () => finish("closed") };
  shown = me;
  popOpen(key, button);
  const tell = (t: StartBoxTold) => popup?.post(t);
  galaxia.ui
    .popup("start", { anchor: hung.anchor, place: hung.place, width: BOX_WIDTH, height: [60, 640], close: "press" })
    .then(
      (got) => {
        popup = got;
        if (over) return got.close();
        got.onClose((why) => finish(String(why || "closed")));
        got.onMessage((m) => {
          const asks = m as Partial<StartBoxList>;
          if (asks.list && typeof asks.list === "object") return answerList(got, asks.list);
          const said = m as Partial<StartBoxSaid & ExecutorBoxSaid>;
          if (!(said.go || said.move) || busy) return;
          busy = true;
          tell({ busy: true, error: "" });
          go(said as StartBoxSaid | ExecutorBoxSaid).then(
            () => {
              busy = false;
              finish("started");
            },
            (e: unknown) => {
              busy = false;
              const why = String((e as Error)?.message || e);
              if (over) failed(why);
              else tell({ busy: false, error: why });
            },
          );
        });
        got.post(wire);
      },
      (e: unknown) => {
        console.error(`the list's start box: ${(e as Error).message || e}`);
        finish("gone");
      },
    );
}
