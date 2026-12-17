// What the page around an app's panel gives it (host.ts's AppPane): the hooks the layout fills, and what they say -- the
// selection, the agent in focus, the group's actors, an agent pane's pane (ui.pane's item: Chat's). host.ts re-exports
// them.
import type { ExecutorAt, MachineSeen } from "@lighthouse/ui/home/executors";
import type { Offered } from "../../core/features";
import type { AppPane } from "./host";
import type { DragItem } from "./drag";

/** The agent in focus (ui.selection): `agent` (1.25) and `channel`, its name before, the same id. */
export interface Selection {
  gatherer: string;
  channel: string;
  agent: string;
}
/** What the page around a pane gives it. */
export interface PaneHooks {
  close: () => void;
  minimize?: () => void;
  end?: (channel?: string) => void | Promise<void>;
  intent: (kind: string, data: Record<string, unknown>, from: AppPane) => Promise<void>;
  selection: () => Selection | null;
  /** An actor as the page has it now (its status, whether its turn is over, what it asks, ...), else null. */
  agentState: (gatherer: string, channel: string) => AgentState | null;
  /** The message box of an actor's pane focused, if one shows it (its keys taken back from a native page first). */
  focusAgent: (gatherer: string, channel: string) => void;
  /** The actors as the list shows them (an app asking `actors`): by gatherer, each one's name, avatar, folder and
   * status; and the platform's own folder and the home folder. */
  actors?: () => Actors;
  /** An actor shown in the pane in focus (an app asking `message_actors`: ui.show). */
  showActor?: (gatherer: string, channel: string) => Promise<unknown> | void;
  /** A press in its panel, which the page around it never hears: what floats over the page (a menu, Settings) closed. */
  pressed?: () => void;
  /** A link to something in an app (`ag://...`, the panel's lighthouse.ui.link) opened, as a click on it in Chat opens it. */
  openLink?: (href: string, from: AppPane) => Promise<unknown> | void;
  /** The panel minimized (`on`), or whole again, with those beside it, where the layout lets it be (its button, its
   * bar, its own ask): whether it is minimized now. None: never (a phone's width). */
  setMin?: (on: boolean) => boolean;
  /** Its instance's notifications open, how many: on its bar, minimized. */
  notices?: () => number;
  /** Its instance closed elsewhere -- by its app itself (lighthouse's instances.close), another page -- not by a move of
   * its group, which shows it anew itself: its panel gone, as the reader's × closes it. */
  closed?: () => void;
  /** AN AGENT PANE's (a panel of the app whose manifest's [panel] slot is "agent": Chat's): the pane it draws as the page
   * has it -- its agent, the view picked, whether it can be minimized, whether it is alone (ui.pane's item). */
  pane?: () => PaneSaid;
  /** A conversation is drawn for this actor, as its agent pane reports it. */
  paneReady?: (group: string, channel: string) => void;
  /** The view picked in it (ui.set_view): kept with the pane by the layout. */
  setView?: (view: string) => void;
  /** Its actor's turn opened before ag stored it (ui.set_opened): what the list shows of it meanwhile. */
  setOpened?: (on: boolean) => void;
  /** The page shim (apps/chat's frame/shim.ts): the installed apps' [asked], their labels and marks, for a message an
   * app wrote ("apps_said"), until what apps contribute does (step 5). */
  appsSaid?: () => unknown[];
  /** Its pane moved by its head, as a panel's head moves one (ui.move): a drag begun, at (x, y) of the page's, dropped
   * there (`alt` held), given up; its menu at (x, y) -> whether it can go anywhere (dropped: whether a drop took it). */
  move?: (what: string, x: number, y: number, alt: boolean) => boolean;
  /** (1.4) Its frame's menu -- what apps offer on it (the contribution point "panel") -- hung from `button` (`key`). */
  menu?: (button: HTMLElement, head: string, items: Offered[], key: string) => void;
  /** (1.4) A slot's panel (the layout's slots.ts): the corner's height, as its app asks it -> the height given. */
  slotHeight?: (px: number) => number;
  /** A slot's panel whose ×, minimize button and menu the page leaves out (the side's: slots.css): what the page's own
   * buttons over its top right cover in their place, in px from its right edge (the list's column's hide button:
   * features/layout/side.ts's HIDE_CORNER) -- told it as its corner while it is whole (minimized: none). */
  corner?: number;
  /** (1.4) What its panel dragged (ui.drag) let go on the page itself: an actor shown, a link or a file opened, as a
   * click on it would -> whether the page took it. */
  dropOnPage?: (item: DragItem, from: AppPane) => Promise<boolean> | boolean;
  /** What its panel drags (ui.drag) played over the page as a drag of the page's own -- a row of the list, the Sidebar's
   * (step 11): `what` "start" (-> whether the page carries it so: then its moves, its drops, are this hook's alone),
   * "over" (the pointer at x, y of the page's), "drop" (let go there -> whether a drop took it), "end" (given up). */
  carry?: (what: "start" | "over" | "drop" | "end", item: DragItem, x: number, y: number, from: AppPane) => boolean;
  /** Its panel's calls of the page answered only once this says so (true; false: never, its frame to be taken away) --
   * a frame made before the apps found say it is the app it was made for (the layout's slots.ts: the Sidebar's, made as
   * the page starts from what the last load placed). */
  vouched?: Promise<boolean>;
}
/** An agent pane as the page tells its panel (ui.pane's item). */
export interface PaneSaid {
  group: string | null;
  channel: string | null;
  view: string | null;
  minimizable: boolean;
  closeable: boolean;
  alone: boolean;
  focused: boolean;
  top: boolean;
  /** the apps of the task its actor is in */
  apps: string[];
  /** the page at a phone's width (its own narrow layout: the pane's too) */
  narrow: boolean;
  /** (step 25.4) what its agent is made of and given: its executor, the machines it can be moved to, the other apps
   * given to it (features/layout/agent-own.ts); null: none to tell */
  own: OwnSaid | null;
}
/** (step 25.4) An app given to an agent pane's agent, as Details' agent section lists it. */
export interface GivenApp {
  id: string;
  app: string;
  /** what it is called, as the list says it: the user's name for it, else its kind and what it shows */
  title: string;
  /** its app's label, and its mark's URL (none: it has none) */
  label: string;
  mark: string | null;
  /** whether it opens in a panel (one with none -- any app with no [panel] -- is only listed) */
  panel: boolean;
}
/** (step 25.4) What an agent pane's agent is made of and given (ui.pane's `own`: features/layout/agent-own.ts). */
export interface OwnSaid {
  executor: ExecutorAt;
  machines: MachineSeen[];
  apps: GivenApp[];
}
/** What a panel asking `actors` is told of them (lighthouse.ui.actors). */
export interface Actors {
  gatherers: { name: string; agents: Record<string, unknown>[] }[];
  home_dir: string;
  cwd: string;
}
/** An actor as the page has it (PaneHooks' agentState): whether one is there, for ui.show. */
export interface AgentState {
  channel?: string;
  status?: string;
  turn_over?: boolean;
  asking?: unknown;
  failing?: unknown;
  stopped?: unknown;
  session?: { session_id?: string; terminal?: boolean } | null;
  name?: string | null;
}
