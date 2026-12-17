// THE HOVER CARD's parts (Card.tsx, CardTask.tsx, CardFolder.tsx): what it is drawn from and what it calls of the page
// (CardHost), and what each kind of card has -- a row's status, a card's own button, the tab it is open in, its name box.
import { LOCAL, machineTrouble, type ExecutorAt } from "@lighthouse/ui/home/executors";
import { instanceName } from "@lighthouse/ui/home/instances";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import { useCallback, type MouseEvent, type ReactNode } from "react";
import { Html } from "../page/PageNode";
import type { ListHost, PageParts } from "./host";
import type { HungFrom } from "./menu-popup";
import type { TabAt } from "./rows";
import type { Actor, AppItem, Folder, Gatherer, ListCtx, Task } from "./types";

/** A card's name box: a folder named or made (`id` null: made in `parent`), the gatherer renamed (`gatherer`), or a task
 * or an app (`item`, its kind and what it is called unnamed: `kind`, `auto`). `n`: which one, a box of its own each. */
export interface CardEdit {
  n: number;
  g: string;
  id?: number | null;
  parent?: number | null;
  item?: string;
  kind?: string;
  auto?: string;
  value: string;
}
/** Which card shows: an actor's (`shown`: the one shown, in the list), a task's, an app's, a folder's (`live`: in the
 * rail, to use; `opened`, the folders opened in its tree; `asking`, its ×'s question; `here`, the rail drilled into it;
 * `g`, the group its "+" starts in to begin with, none: no group). */
export type CardWhat =
  | { kind: "actor"; g: Gatherer; a: Actor; shown: boolean }
  | { kind: "task"; g: Gatherer; t: Task }
  | { kind: "app"; g: Gatherer; o: AppItem }
  | {
      kind: "folder";
      g: Gatherer | null;
      f: TreeFolder;
      live: boolean;
      opened: ReadonlySet<number>;
      asking: boolean;
      here: boolean;
    };
export interface CardModel {
  what: CardWhat;
  /** its name box, open in this card */
  edit: CardEdit | null;
}
/** A start button of a card ("+ actor", "+ ⋯"): what it says, and whether it is pressed. */
export interface StartInfo {
  key: string | null;
  disabled: boolean;
  busy: boolean;
  title: string;
  label: string;
  haspopup: string | null;
  expanded: boolean | null;
}
/** A notification of an app's, as its card lists it. */
export interface Notice {
  id?: string;
  title?: string;
  text?: string;
  at?: number;
}

/** What a card calls of the page around it (card.ts's CARD_HOST). */
export interface CardHost
  extends
    PageParts,
    Pick<ListHost, "nameNote" | "pick" | "selectApp" | "appPanelMenu" | "closeApp" | "setSaved">,
    Pick<ListHost, "closeActor" | "togglePick" | "dragEnd" | "dropLeave"> {
  ctx: ListCtx;
  tabAt(k: string): TabAt | null;
  /** an actor's working directory, and a path said from the home (~) */
  cwdOf(a: Actor): string;
  tilde(path: string): string;
  /** an actor's face with its harness's badge, as the list's rows had it */
  actorLogo(a: Actor): Node;
  cardHide(ev?: MouseEvent): void;
  openNotice(gname: string, id: string, n: Notice): void;
  dismissNotice(gname: string, id: string, n: Notice): void;
  /** a card's "+ actor" and "+ ⋯": what each says, and a press */
  startInfo(g: Gatherer, f: Folder | null): StartInfo | null;
  startPress(g: Gatherer, f: Folder | null, at: HungFrom): void;
  /** (step 25.3) an agent's executor, as the home says it (@lighthouse/ui's executorOf); and a press on it in its card:
   * the picker of where it runs, hung where the card is (`at`: the panel's to say) */
  executor(g: Gatherer, a: Actor): ExecutorAt;
  executorPress(g: Gatherer, a: Actor, at?: HungFrom): void;
  // -- its name box
  editIn(edit: Omit<CardEdit, "n" | "value">): void;
  editTyped(value: string): void;
  editEnd(keep: boolean): void;
  editBlur(e: CardEdit): void;
  // -- a folder's
  deleteFolder(id: number): void;
  reopenFolder(id: number): void;
  pressClose(f: TreeFolder): void;
  setHidden(id: number, hide: boolean): void;
  railDrill(at: { f: number }): void;
  openInRail(id: number): void;
  /** a folder in a folder's tree opened or folded, for as long as the card shows that folder */
  treeToggle(id: number): void;
  closeAsk(f: TreeFolder): { said: string; where: string };
  closeGo(f: TreeFolder): void;
  closeCancel(): void;
  askFocus(which: string): void;
  /** the focus gone from its question: taken back (a click elsewhere) */
  askOut(ev: FocusEvent): void;
}

/** An actor's status in a card's row: its dot alone, at the row's end -- the word its title, and what a screen reader
 * says. */
export const RowStatus = ({ cls, label }: { cls: string; label: string }) => (
  <span className={`status ${cls}`} role="img" aria-label={label} title={label}>
    <i aria-hidden="true" />
  </span>
);
/** A card's own button: a stroke, its title its words. */
export function CardAct({ cls, title, icon, run }: { cls: string; title: string; icon: ReactNode; run: () => void }) {
  return (
    <button
      className={`act ${cls}`}
      type="button"
      title={title}
      aria-label={title}
      onClick={(ev) => {
        ev.stopPropagation();
        run();
      }}
    >
      {icon}
    </button>
  );
}
/** A path's end, where it tells one actor's directory from another's. */
export const tail = (t: string, n: number) => (t.length > n ? "…" + t.slice(-(n - 1)) : t);

/** (step 25.3) An agent's executor, a row of its card and of its task's: where its commands and edits run -- (34c) "Its
 * commands on <instance> · <folder>", this home's folder as ~/..., a long one cut at its start (whole in its title),
 * what is wrong with reaching that instance -- a click on it the picker of another instance and folder (the host's
 * executorPress). `under`: a second line under the agent's own row (a task's card), smaller. (32.3d1) An agent whose
 * run is on a client says so first -- "Runs on <client> · <folder>", its executor there with it; one elsewhere named
 * after it, "Its commands on <instance>". */
export function ExecutorRow({ host, g, a, under = false }: { host: CardHost; g: Gatherer; a: Actor; under?: boolean }) {
  const x = host.executor(g, a);
  const runsOn = a.session?.machine || null;
  const trouble = machineTrouble(host.ctx.home, runsOn ?? x.machine, host.ago);
  const folder = x.folder ? (x.machine === LOCAL ? host.tilde(x.folder) : x.folder) : "";
  // (a long folder cut at its start, where one folder is told from another: shorter on a line under an agent's row)
  const peer = a.instance?.name; // (step 43, I3) another Lighthouse instance of this server runs it
  const head = [
    ...(peer ? [`Runs on ${peer}${a.instance?.up === false ? " (not running)" : ""}`] : []),
    ...(runsOn ? [`Runs on ${instanceName(runsOn)}`] : []),
    ...(runsOn && x.machine === runsOn ? [] : [`Its commands on ${instanceName(x.machine)}`]),
  ];
  const where = [...head, folder ? tail(folder, under ? 20 : 30) : ""].filter(Boolean).join(" · ");
  const via =
    x.via === "task" ? " (its task's executor)" : x.via === "local" ? " (this Lighthouse, at its folder)" : "";
  return (
    <button
      className={"c-row c-exec" + (under ? " c-under" : "")}
      type="button"
      data-machine={x.machine}
      data-runs-on={runsOn ?? undefined}
      title={`${runsOn ? `It runs on ${runsOn}, a client of this Lighthouse; its commands and edits` : "Where its commands and edits run"}${folder ? `: ${folder}` : ""}${via} · click to move them to another Lighthouse or folder`}
      onClick={() => host.executorPress(g, a)}
    >
      <Html node={host.icon("terminal", under ? 12 : 14)} />
      <span className="nm">{where}</span>
      {trouble ? <span className="st trouble">{trouble}</span> : null}
    </button>
  );
}

/** Where an item's task is open in the screen tabs, said. */
export function TabLine({ host, k }: { host: CardHost; k: string }) {
  const at = host.tabAt(k);
  return at ? <div className="c-tab">{at.here ? `Open here, in tab ${at.n}` : `Open in tab ${at.n}`}</div> : null;
}

/** The card's name box, as the list's own box does (out of sight with the list folded): Enter, or leaving it, keeps what
 * is typed; Esc, or nothing typed, leaves it. Focused, all of it selected, as it opens. */
export function EditBox({ host, e }: { host: CardHost; e: CardEdit }) {
  const opened = useCallback((n: HTMLInputElement | null) => {
    if (!n) return;
    n.focus();
    n.select();
  }, []);
  const what = e.kind
    ? `The ${e.kind}'s name`
    : e.id === null || e.id === undefined
      ? "A new folder's name"
      : "The folder's name";
  return (
    <label className="c-edit">
      {what}
      <input
        key={e.n}
        ref={opened}
        className="name-box c-box"
        type="text"
        maxLength={e.kind ? 120 : 60}
        spellCheck="false"
        autoComplete="off"
        placeholder={e.kind ? e.auto : "Folder name"}
        aria-label={e.kind ? `The ${e.kind}'s name` : "The folder's name"}
        defaultValue={e.value}
        onInput={(ev) => host.editTyped(ev.currentTarget.value)}
        onKeyDown={(ev) => {
          ev.stopPropagation(); // the page's own keys are not this box's
          if (ev.key === "Enter" && !ev.nativeEvent.isComposing) {
            ev.preventDefault();
            host.editEnd(true);
          } else if (ev.key === "Escape") {
            ev.preventDefault();
            host.editEnd(false);
          }
        }}
        onBlur={() => host.editBlur(e)}
      />
    </label>
  );
}
