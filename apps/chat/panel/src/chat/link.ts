// WHAT CHAT TAKES FROM THE PAGE AROUND IT: one interface, ChatHost, filled by src/app/links/chat.ts once every module
// is loaded and before any starts (app/start.ts) -- what a feature's TypeScript may not import (application_layer/server/
// DESIGN.md's Rules). Chat reaches the server through the page's `lighthouse` alone (watch.ts, files.ts, send.ts, upload.ts,
// asking/answers.ts, esc.ts, side/image.tsx: DESIGN.md, "The end", step 4); the page is asked only what is the page's.
// Each part of ChatHost says what it becomes when Chat moves into a frame of its own (step 4c), the host swapped:
//
//   the page around Chat     a `lighthouse.ui` call of its panel (ui.mode, ui.set_mode, ui.compact_height, ui.popup,
//                            ui.request_focus, ui.link, ui.theme ...), or one of the system tier's (notify, config)
//   the agent pane's views   the views beside Chat in its pane (Terminal, History, Messages, Transcript, Details): code of
//                            the same app in its frame, Chat's own there -- no call
//   the page drawing Chat    the page's panes and their draws, which the frame replaces: a panel shows one agent, and
//                            Chat draws itself as what it shows changes (as its frame does already: mount.tsx)
//
// What is typed here is all Chat reads of the page, and nothing else.
import type { ComponentType } from "react";
import type { Ask } from "./asking/ask";
import type { Actor, FilesData, Harnesses } from "./types";
import type { AppMessage, AppSender, Notice } from "./notice";
import { infoOf } from "./data";
import type { ChatView, ChatViewDef, FeedDef } from "./views";

/** A send from a pane's message box: true once sent; `draft`, whose box it is (a new tab's first message is sent by it). */
export type SendFn = ((text: string) => Promise<boolean>) & { draft?: string };

/** A pane's files feed (files-view.ts): its actor's key, and the turn's files and commands once they came. */
export interface PaneFiles {
  key: string;
  data: FilesData | null;
  /** its last load failed (a gatherer with no database yet: made on its first call), no files had */
  failed?: boolean;
}

/** An actor's pane, as the page keeps its record (features/page/pane-view.js's makePane): its actor, what it shows of
 * it, its parts. The page's own pane's actor is the page's selection. */
export interface Pane {
  readonly g: string | null;
  readonly c: string | null;
  readonly here: boolean;
  /** the view picked for it */
  view: string;
  /** Details open beside its view */
  details: boolean;
  /** what ag recorded of the actor's calls */
  agent: { harness?: string | null; reads?: unknown[] } | null;
  files: PaneFiles | null;
  /** its message box's send: the latest draw's */
  chatSend: SendFn;
  /** the turns picked in it, counted: the last pick wins */
  picking?: number;
  /** what was last drawn in it (its view's signature: none, drawn again at the page's next draw) */
  drawn: { main: unknown };
  readonly main: HTMLElement;
  readonly controls: HTMLElement;
  readonly close: HTMLButtonElement;
  readonly node: HTMLElement;
}

/** An actor's state as the list words it: its status and the word for it. */
export type Status = readonly [string, string];

/** What a view of the reader's own draws with, of the page's and the other features' (agPlatform, own-views.ts). */
export interface ReaderParts {
  el(tag: string, attrs?: Record<string, unknown>, ...kids: unknown[]): HTMLElement;
  svgEl(tag: string, attrs?: Record<string, unknown>): Element;
  contextItem(it: unknown): Node;
  columns(): Node;
  typeChips(counts: Record<string, number> | null): Node;
  transcriptBlocks(items: unknown[], running: boolean): Node[];
  foldedOutput(text: unknown, id: string, cls?: string): Node;
  notesSwitch(): Node;
  sizeCard(reads: unknown[], hasReal: boolean): Node;
  contextCard(): Node;
  statusOf(a: Actor): Status;
  harnessName(h: string | null | undefined): string;
  harnessLogo(h: string | null | undefined): Node;
  harnessBadge(h: string | null | undefined): Node;
  actorLogo(a: Actor): Node;
}

/** What Chat asks of the page around it (above). */
export interface ChatHost {
  // -- THE PAGE AROUND CHAT: in a frame, its panel's `lighthouse.ui` calls (or the system tier's: notify, config)

  /** pane `p` minimized: its own small form shown (its message box, its lines and avatar)    -> ui.mode ("compact") */
  chatMin(p: Pane): boolean;
  /** pane `p` can be minimized where it is (something whole is left above or below)  -> ui.mode (whether set_mode
   * would take "compact": its item to say so) */
  canMinimize(p: Pane): boolean;
  /** pane `p` minimized, or whole again                                            -> ui.set_mode("compact" | "whole") */
  setChatMin(p: Pane, on: boolean): void;
  /** the view a minimized pane draws: its message box, its lines and avatar as its footer (the layout's)
   *                                                -> ui.compact_height (the strip as tall as its form), ui.popup
   *                                                   (the lines' hover card, mini/card.ts: a popup of Chat's own) */
  readonly miniView: ChatView;
  /** the marks on the minimized pane's avatar (asking, failed) -> Chat's own, as its form is */
  readonly meMarks: Readonly<Record<string, readonly [string, string]>>;
  /** a panel open above the panes: the pane's head put in the files' folded bar -> none (a panel's frame has no head
   * of the page's: Chat's own head, always) */
  topShown(): boolean;
  /** a word on the page's status line (what went wrong)                        -> notify (the system tier's, step 5) */
  say(text: string): void;
  /** the message box as tall as the lines typed in it (the page's boxes' rule)         -> Chat's own, in its frame */
  fitBox(box: HTMLTextAreaElement): void;
  /** the reader's choice of how Chat's earlier turns start (messages only, or whole)  -> settings.get (Chat's own) */
  earlierTurns(): string;
  /** how the actor at work is drawn: "acting" (its stage) or "simple" (the look)        -> ui.theme (its `avatar`) */
  avatarMode(): string;
  /** the page's icons, SVG paths in a 16x16 box                                       -> @lighthouse/ui's, in a frame */
  readonly icons: Readonly<Record<string, string>>;
  /** an actor's state as the list words it, and its turn's (the list's: features/list/seen.ts)  -> @lighthouse/ui's, the
   * Sidebar's words and Chat's the same */
  statusOf(a: Actor): Status;
  turnStatus(a: Actor): Status;
  /** an actor's face, small, in its frame; none, the coordinator agents' icon (the list's)       -> @lighthouse/ui's */
  crewFace(a: Actor | null): Node;
  /** the actors of group `group` as the list shows them (null: of every group's): who a message between actors names
   *                                                         -> ui.actors (every group's, for a coordinator: to add) */
  actors(group: string | null): Actor[];
  /** a message an app wrote with its own block (a Browser's), as the app draws it; null for any other
   *                                                -> the app's contribution (step 5: what an app adds to the screen) */
  appWords(text: string): Node | null;
  /** (1.10) an app's own message (a Sender of `from` "app") as its notice: by the kinds its manifest declares */
  appNotice(sender: AppSender): Notice;
  /** (1.11) an app's message, by the shape its kind declares (the page shim's, notice.ts's appMessageOf) */
  appMessage(sender: AppSender): AppMessage;

  // -- THE AGENT PANE'S OTHER VIEWS: in a frame, code of the same app (apps/chat), Chat's own -- no call

  /** one of the platform's own commands typed in pane `p`'s box (`/context`): done there (Details), true */
  platformCommand(text: string, p: Pane): boolean;
  /** Details open beside pane `p`'s view, or shut; its tooltip */
  setDetails(p: Pane, open: boolean, part?: string): void;
  readonly detailsTip: string;
  /** the History view opened again for the actor (features/history/): built again if due */
  historyOpened(actor: string | null): void;
  /** what a terminal a message opens is opened with: full screen or not, the Terminal view's size (features/terminal/) */
  terminalOpens(info: Actor): Record<string, unknown>;
  /** the call a permission is asked for, as a call is shown (features/transcript/), in its box (.perm); its title */
  readonly PermissionCall: ComponentType<{ ask: Ask; id: string }>;
  callTitle(ask: Ask): string;
  /** what the views the page comes with draw from (features/details/, features/transcript/), and those views */
  readonly feeds: Readonly<Record<string, FeedDef>>;
  otherViews(): ChatViewDef[];
  /** what a view of the reader's own draws with */
  readonly reader: ReaderParts;

  // -- THE PAGE DRAWING CHAT IN ITS PANES: replaced by the frame (a panel shows one agent; Chat draws itself)

  /** the page is a snapshot: its data inside it, no server -- Chat follows nothing */
  readonly snapshot: boolean;
  /** Chat's streams may run: the page is live (not a snapshot, not paused by the reader) -> always, in a frame */
  live(): boolean;
  /** the harnesses' facts as the page's home has them: a snapshot's, and until Chat's stream has sent them
   *                                                           -> none (agents.view's {harnesses}, in a frame) */
  pageHarnesses(): Harnesses | null;
  /** the panes: the page's own, every pane (the page's own first), the actors they show (their keys), finding one
   *                                                                -> the panel's one agent (its instance's) */
  here(): Pane;
  panes(): Pane[];
  shownActors(): string[];
  paneKey(p: Pane | null | undefined): string | null;
  /** the actor of pane `p` as the page's home has it: what Chat draws until its own stream lists it (data.ts's infoOf) */
  paneInfo(p: Pane | null | undefined): Actor | null;
  paneOf(g: string, c: string): Pane | null;
  paneWith(c: string): Pane | null;
  paneAt(node: Node | null): Pane | null;
  /** a pane drawn where the reader left it (its ends followed), drawn as it is, every pane drawn again with what Chat
   * has now (only what changed) -- Chat's own draws, in a frame; the panes' arrangement kept (a pane's view picked) */
  drawPane(p: Pane, end?: boolean): void;
  renderPane(p: Pane): void;
  redraw(): void;
  savePanes(): void;
  /** the reader's own views (Chat's data folder's views/*.js: its backend's `views`), by name, and one loaded (its
   * script run in the panel) */
  ownViews(): Promise<string[]>;
  loadOwnView(name: string): Promise<void>;
  /** (1.4) what apps offer in pane `p`'s menu ("⋯": the contribution point actor.pane), for its actor as it is now --
   * each run by its app; and a contribution's icon, by its name */
  offered(p: Pane): Offered[];
  contributionIcon(name: string, size?: number): SVGSVGElement | null;
}

/** (1.4) One command an app offers at a contribution point: its app, the command, what the user reads; picked, run. */
export interface Offered {
  app: string;
  label: string;
  command: string;
  title: string;
  icon: string;
  run(): Promise<unknown>;
}

let page: ChatHost | null = null;

/** Chat's host, handed over by src/app/links/chat.ts before any module starts. */
export function setChatHost(link: ChatHost): void {
  page = link;
}

/** The actor pane `p` shows, as Chat draws it: as its own stream lists it, else as the page's home has it. */
export const paneActor = (p: Pane | null | undefined): Actor | null => infoOf(P().paneKey(p), P().paneInfo(p));

/** Chat's host (there once the page has linked Chat). */
export function P(): ChatHost {
  if (!page) throw new Error("Chat is linked to the page before it starts (src/app/links/chat.ts)");
  return page;
}
