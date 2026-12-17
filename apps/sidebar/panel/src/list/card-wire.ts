// What the Sidebar's panel hands its popups' page (the manifest's [panel] popups: "card", "menu", "start"; popup/), and what the
// reader's doing there hands back -- over the port the two frames share, their messages structured clones: no function,
// no node, a group by its name, an actor by its channel. Types alone: imported by both sides, drawing nothing.
import type { ExecutorPicked } from "@lighthouse/ui/ExecutorPicker";
import type { Listed } from "@lighthouse/ui/FolderBrowser";
import type { ExecutorChoices } from "@lighthouse/ui/home/executors";
import type { CardEdit, StartInfo } from "./CardParts";
import type { TabAt } from "./rows";
import type { AppItem, AppManifest, ListHome } from "./types";

/** Which card shows, as CardParts.tsx's CardWhat has it -- each thing by its id in the card's group. */
export type WhatWire =
  | { kind: "actor"; a: string; shown: boolean }
  | { kind: "task"; t: number }
  | { kind: "app"; o: string }
  | { kind: "folder"; f: number; live: boolean; opened: number[]; asking: boolean; here: boolean };

/** The two drop-downs on a new agent's line of a "+" (list/AgentLine.tsx): the harness it runs on -- each its value,
 * its name and its mark as the panel drew it -- and the machine it runs its commands on -- each its name, as said ("This
 * Mac" first), and what is wrong with reaching it ("" none) -- with the one of each picked to begin with. */
/** (step 34b) An instance a "…" form's row offers: its name (calls' `machine`), how it is said (its kind after it), what
 * is wrong with reaching it ("" none), and what picking it may come to (`note`: a full client's "refused if it has no
 * window"). */
export interface InstancePick {
  value: string;
  label: string;
  trouble: string;
  note?: string;
}
export interface AgentPicks {
  harnesses: { value: string; label: string; html: string }[];
  /** (step 34b) where it runs, its "…" form's "Runs on": this home first (`machine`, picked to begin with), then the
   * instances it may run on -- an agent's, this home's full clients; an app's, as machinesFor says (none, or this home
   * alone: no row) */
  machines: InstancePick[];
  harness: string;
  machine: string;
  /** (step 34b) a new agent's "Its commands on": every instance this home uses (none: no row); picked to begin with,
   * "same as it runs on" */
  commands?: InstancePick[];
  /** what its harness's drop-down is called (none: "Harness"): a line other than a new agent's says whose it is */
  harnessLabel?: string;
  /** the avatar it shows, the picked harness's badge at its corner (none: the harness's mark alone) */
  face?: string;
  /** (step 27.3) a line with no harness to pick -- an app's, its "Runs on" alone -- its mark, as HTML */
  mark?: string;
  /** (step 35) the groups its Group offers -- each its name ("self:" on its own, "new:" a new one) and title -- and
   * the one picked to begin with, its place's (none: no Group chip) */
  groups?: { value: string; label: string }[];
  group?: string;
  /** (2026-12-16) where it works, its Where chip (none: no folder to pick -- an app's line, the coordinator agent's) */
  where?: WherePicks;
}
/** A new agent's Where (list/AgentLine.tsx, @lighthouse/ui's WhereBox): the machines it may work on -- this Lighthouse
 * first, then each Lighthouse it may run on, then each machine its commands alone may run on (`cmd:<name>`) -- and,
 * by each one's value, the folder it starts at there (`dir`, this Lighthouse's, as said: the place's latest; `dirs`,
 * any other's), Browse…'s home folder there (`homes`, "" none) and the machine machines.listing names for it (`on`);
 * the folders its group's agents work in, a click away on this Lighthouse (`picks`, what they are called); and the
 * group a start on its own runs under (`under`: another Lighthouse's folders listed for it; `alone`, a line whose start is
 * on its own from the first: listed for that). */
export interface WherePicks {
  choices: InstancePick[];
  dir: string;
  dirs: Record<string, string>;
  homes: Record<string, string>;
  on: Record<string, string>;
  picks: string[];
  picksLabel: string;
  under: string;
  /** a line on its own from the first (the list head's): its start on its own, run under `under` */
  alone?: boolean;
}
/** What was picked on that line as it was chosen. */
export interface AgentPicked {
  harness: string;
  /** (step 34b) the instance it runs on */
  machine: string;
  /** (step 34b) the instance its commands run on, where not where it runs; none: there */
  commands?: string;
  /** (step 35) the group it starts in ("self:" on its own, "new:" a new one named `newGroup`); none: its place's */
  group?: string;
  newGroup?: string;
  /** (2026-12-16) the folder its Where says, where not the line's own to begin with: there (on This Lighthouse, or the
   * Lighthouse it runs on), or the one its commands' executor opens at (on the machine its commands run on) */
  dir?: string;
}

/** An item of a menu, drawn: its mark (else its icon) as the panel built it, what it says, a note under it, set in by
 * `depth`, a small line (`small`: the item before it another way); a separator; `data`, attributes of its button (an
 * app's command: its app and name); `picks`, a new agent's line, its drop-downs beside it. */
export interface ItemWire {
  sep?: boolean;
  html?: string;
  text?: string;
  note?: string | null;
  depth?: number;
  small?: boolean;
  data?: Record<string, string>;
  picks?: AgentPicks;
  /** small buttons at its right end: each one's icon as the panel drew it, and what it says */
  acts?: { html: string; label: string }[];
}
/** A menu, drawn: its heading (`title`, said over it; `sub`, a second line under it) and its items. */
export interface MenuWire {
  head: string;
  title?: string | null;
  sub?: string | null;
  items: ItemWire[];
}

/** The card's page handed what it draws now: the home as the card reads it (its group's alone), which card, its name
 * box, whether it is one to use (`live`) and what a screen reader calls it; what the list's derivations read besides
 * the home (when the reader looked at each item, the actors a pane saw open a turn, the group's apps, the apps found);
 * and what the card asks the panel, answered here as it is now (the card's queries: the tab its item is open in, who
 * named the actor, what "+" adds, the start buttons, the question a folder's × asks). */
export interface CardWire {
  home: ListHome;
  g: string;
  what: WhatWire;
  edit: CardEdit | null;
  live: boolean;
  label: string | null;
  snapshot: boolean;
  besideKey: string;
  seenAt: Record<string, number>;
  opened: string[];
  apps: AppItem[];
  found: AppManifest[];
  tabs: Record<string, TabAt | null>;
  nameNote: string;
  start: StartInfo | null;
  closeAsk: { said: string; where: string } | null;
}

/** What the reader did in the card: something pressed (`act`, the card's host call of that name, its arguments by id);
 * the pointer on it or off it, the focus in it or out, a menu of it open or shut. */
export type CardSaid = { act: string; args: unknown[] } | { hover: boolean } | { focus: boolean } | { menu: boolean };
/** What the reader did in a menu: an item chosen (its index) -- a new agent's line, with what its drop-downs say. */
export type MenuSaid = { chose: number; picked?: AgentPicked; act?: number };

/** A start box, drawn (popup/start.tsx): what it is (`title`; `alone`, the list head's box for an actor on its own, its
 * note under its title), its directory box (what it is called and holds to start with, `dir`), the folders a click away
 * under it (`picks`, and what they are called), its Browse… (`browse`: the home folder of the machine it starts on, its
 * folders listed by the panel -- StartBoxList; "": none, a start on another machine), a button for each harness (its
 * value, its name, its badge as the panel drew it) and the one Enter starts, what it asks when no directory is typed,
 * and why the last try failed. */
export interface StartBoxWire {
  title: string;
  alone: boolean;
  label: string;
  placeholder: string;
  dir: string;
  picks: string[];
  picksLabel: string;
  browse: string;
  /** the machine the box starts on (none: This Mac), and the machines its picker offers (none: no picker) */
  machine?: string;
  machines?: StartBoxMachine[];
  /** each machine's home folder there, for its Browse… (none: none to browse there) */
  homes?: Record<string, string>;
  /** (2026-12-16) the group a start on another Lighthouse is for (`alone`: on its own, run under it): its folders are
   * listed there for it, as its launch is checked */
  scope?: { group: string; alone?: boolean };
  runOn: string;
  hs: { value: string; name: string; html: string }[];
  enter: string;
  ask: string;
  error: string;
}
/** The panel's word to a start box shown: starting (`busy`), or why it did not start. */
export interface StartBoxTold {
  busy: boolean;
  error: string;
}
/** What the reader did in a start box: a harness chosen (Enter: the box's own), the directory typed. */
/** A start box's machine picker's choice: a machine as machines.list offers it (its name, label, what is wrong reaching it). */
export interface StartBoxMachine {
  value: string;
  label: string;
  trouble: string;
}
/** (1.28) `folder`: on `machine`, the folder its commands' executor opens at -- the one Browse… picked there (none: the
 * machine's own default, the folder the directory box names). */
export type StartBoxSaid = { go: { harness: string; dir: string; machine?: string; folder?: string } };
/** A start box's Browse… (or a "+" line's Where's) asking the panel for a folder's folders (a popup has no connection of
 * its own): its ask's number, the folder (a full path), the machine it is on (none: This Mac) -- another Lighthouse's
 * for a start in `group` (`alone`: on its own) --; and the panel's answer, by that number: the folders, or why not. */
export type StartBoxList = {
  list: { n: number; dir: string; machine?: string; group?: string; alone?: boolean };
};
export type StartBoxListed = { listed: { n: number; got?: Listed; error?: string } };
/** (step 25.3) The picker of where an agent's executor runs, in the start box's popup (@lighthouse/ui's ExecutorPicker):
 * what it offers (its machines, This Mac first -- each its name as said, what is wrong with reaching it ("" none), the
 * folder offered there, whether its executor is there now -- the one picked first: @lighthouse/ui's executorChoices), and
 * why the panel's last try failed. */
export interface ExecutorBoxWire extends ExecutorChoices {
  kind: "executor";
  error: string;
}
/** What the reader did in the picker: a machine and a folder there, moved to. */
export type ExecutorBoxSaid = ExecutorPicked;
/** The keys held at a press, as layout.show takes them. */
export interface Keys {
  alt: boolean;
  shift: boolean;
  ctrl: boolean;
  meta: boolean;
}
