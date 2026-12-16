// WHAT THE LIST TAKES FROM THE PAGE AROUND IT: the page's core and shell and the other features' own -- the panes and
// their tasks, the page's data and its stream, Chat, the apps -- which a feature may not import
// (application_layer/server/DESIGN.md's Rules). src/app/links/list.ts hands them over as the page starts (linkList, from
// app/start.ts), each a module's namespace, so a value one of them changes later (the work area, the actor being
// dragged's task) is read as it is now; what the list reads of each is typed here, and nothing else (checked there).
import type { AppPane as CoreAppPane, Pane } from "../page/types";
import type { StartWhere } from "../frame/start-where";
import type { AgentPicked, AgentPicks } from "./card-wire";
import type { AnyEvent, MenuItem, StartMenu, StartSection } from "./host";
import type { HungFrom } from "./menu-popup";
import type { Actor, AppItem, AppManifest, Folder, Gatherer, ListHome } from "./types";

/** An actor's place: its gatherer and channel. */
export type At = [string, string];

/** The home as the page has it: the list's (the server's, or a snapshot's). */
export type PageHome = ListHome;

/** What the page started, and is starting: its gatherer, harness, and (a coordinator agent) its node. */
export interface Starting {
  gatherer?: string;
  harness?: string;
  node?: string;
}

/** The page's state (core/page/state.js), as far as the list reads and writes it. */
export interface PageState {
  home: PageHome | null;
  selected: At | null;
  /** the name being typed in the list (list.ts's naming): an actor's, a task's or an app's (`kind`) */
  renaming: { g: string; c: string | null; value: string; was: string; kind?: string; auto?: string } | null;
  /** a folder named in its line (folders.ts's startFolderEdit; `id` null: a new one, in `parent`) */
  folderEdit: { id: number | null; parent: number | null; value: string } | null;
  adding: unknown;
  starting: Starting | null;
  paused?: boolean;
  readId?: unknown;
  followLatest?: boolean;
  context?: unknown;
  agent?: unknown;
  agentVersion?: number;
}

/** An actor's pane (core/page/types.ts's: a part of the page), and an app's panel above them. */
export type ActorPane = Pane;
export type AppPane = CoreAppPane & {
  g: string;
  instance: { gatherer: string };
  panel: { refresh(): void };
  node: HTMLElement;
};
/** A task's layout as it was left (the layout model's `left`). */
export interface TaskLeft {
  actors: string[];
  focus?: string | null;
  focusApp?: string | null;
  shut?: string | null;
  apps?: unknown[];
}
/** A start box's or menu's button, as the card's start buttons say it (features/layout/starts.ts's cardStart). */
export interface CardStart {
  key: string | null;
  disabled: boolean;
  busy: boolean;
  title: string;
  label: string;
  haspopup: string | null;
  expanded: boolean | null;
}

/** The layout's module (features/layout/panes.ts): the panes, the tasks shown and their tabs, the start buttons. */
export interface PanesPart {
  actorPanes(): ActorPane[];
  /** the panes showing a session discarded closed (features/layout/gone.ts) */
  shownGone(c: string): void;
  appClosed(id: string): void;
  appMarkImg(app: AppManifest): Node;
  appPaneTask(p: AppPane): string | null;
  appPanelMenu(gname: string, o: AppItem, ev: AnyEvent): void;
  appSelected(): string | null;
  appsAtWork(): void;
  appsOnlyKey(): string | null;
  appsSelected(): void;
  cardStart(g: Gatherer, f: Folder | null): CardStart | null;
  /** a card's start button pressed: what it opens hung from `at` (its button; the card's place, from its page) */
  cardStartPress(g: Gatherer, f: Folder | null, at: HungFrom): void;
  closePane(p: ActorPane): void;
  closePop(): void;
  closePops(): void;
  closedInTabs(k: string | null, item?: string | null): Promise<void>;
  cwdOf(a: Actor | Record<string, never>): string;
  /** a pane's head (none given: every pane's) */
  drawWho(p?: unknown): void;
  enterAppTask(gname: string, k: string): void;
  focusPane(p: ActorPane): void;
  focusedActor(): At | null;
  isAt(sel: At | readonly [string | null, string | null] | null | undefined, g: string, c: string | null): boolean;
  isAway(): boolean;
  /** whether a pane shows actor `k` (its key) with a turn its harness opened that ag has not stored yet (its Chat's word:
   * the layout's chat-frames.ts) */
  openedActor(k: string): boolean;
  moveEnd(): void;
  newForm(): Node;
  noHarness(): string;
  openActors(): At[];
  openCoordinator(g: Gatherer | null, node: string, harness?: string): void;
  /** a box (railNewBox's) or a menu hung from `at` (a button, or the card's place), by its button's key: a popup of
   * the Sidebar's (frame/starts.ts) */
  openPop(key: string, at: HungFrom, what: object): void;
  openTaskBeside(gname: string, k: string, first: string): Promise<void>;
  paneNote(text: string): void;
  /** task `k` shown as it was left, in place of what is shown (`focus`: the actor it opens first), as one plan */
  openTaskHere(k: string, focus: string | null, wait: boolean): Promise<void>;
  pick(gname: string, c: string, ev?: AnyEvent | Record<string, never>): Promise<void>;
  pickBeside(gname: string, c: string, ev: AnyEvent): void;
  placeIfShown(): void;
  popButton(): HTMLElement | null;
  railNewBox(
    g: Gatherer | null,
    hs: string[],
    harness: string,
    cwd: string,
    error: string,
    alone: boolean,
    where?: StartWhere,
  ): object;
  rememberTask(k: string): void;
  /** what is open: its button's key, and what it is (nothing: none) */
  readonly rowPop: { key: string; el: unknown };
  selectedTask(): string | null;
  show(gname: string, c: string, view?: string | null, wait?: boolean, shut?: boolean): Promise<void>;
  showActorsApp(g: string, c: string): void;
  shownPanels(): { key: string }[];
  startCwd(g: Gatherer | { agents: Actor[] }): string;
  startMenu(g: Gatherer, f: Folder | null, section: StartSection, over?: "all" | null): StartMenu;
  startSession(
    gname: string,
    cwd: string,
    harness: string,
    join: (s: { session_id: string }) => Promise<void>,
    where?: StartWhere,
  ): Promise<unknown>;
  startable(): string[];
  /** "Agent" of a "+", its harness and where it works (`at`: its Where's folder to begin with, the agents whose folders
   * are a click away, the group it starts in) under it (frame/starts.ts's `agentItems`) */
  agentItems(
    hs: string[],
    note?: string | null,
    face?: string | null,
    at?: { cwd: string; of: { agents: Actor[] }; under: string; alone?: boolean } | null,
  ): { h: string; mark: Node; text: string; note?: string; picks: AgentPicks }[];
  /** the list head's "+" Agent line chosen: an actor on its own run under `under`, started as the line says -- a box
   * hung from `button` asking only where it can't (frame/starts.ts's `aloneStart`) */
  aloneStart(under: Gatherer, hs: string[], p: AgentPicked, key: string, button: HTMLElement): void;
  /** "Coordinator agent" of a "+", over `node` (`g` none: everything), while it has none open (frame/agent-line.ts's
   * `crewItems`) */
  crewItems(g: Gatherer | null, node: string, hs: string[]): MenuItem[];
  /** the list head's "+"'s apps, each on its own, what it starts run under `g` (frame/starts.ts's `aloneStarts`) */
  aloneStarts(g: Gatherer, hs: string[]): MenuItem[];
  /** the avatar the next actor started in `g` is given, in its frame -- `g` none: one on its own
   * (frame/agent-line.ts's `nextFace`) */
  nextFace(g: Gatherer | null | undefined, crew?: boolean): string | null;
  readonly taskAppsOpening: Promise<unknown> | null;
  taskKey(gname: string, c: string): string | null;
  taskLayout(k: string): TaskLeft | null;
  /** the tasks laid out in this page (the layout model's), read and written as a set */
  readonly tasksLaidOut: { has(k: string): boolean; add(k: string): void; delete(k: string): void };
  viaTabs(
    k: string | null,
    ev: AnyEvent | Record<string, never> | null | undefined,
    item?: string | null,
  ): Promise<boolean>;
  readonly workPlacer: { tabs: { where(k: string): { n: number; here: boolean } | null; draw(): void } } | null;
}

/** An app's manifest as the apps' host has it (features/apps/host.ts), and an instance it opens. */
export interface AppHostPart {
  found(): AppManifest[];
  /** once the apps found have been read (till then none found is not none installed) */
  loaded(): Promise<unknown>;
  named(name: string): AppManifest | undefined;
  instanceOf(app: string, gname: string, id: string): Promise<unknown>;
  /** a group's apps as the host lists them (apps.list of the group); null: not read */
  groupApps(gname: string): Promise<unknown>;
  open(
    app: string,
    gname: string,
    folder: string | null,
    key?: string | null,
    reuse?: boolean,
  ): Promise<{ id: string }>;
}

/** Each part of the page the list takes, by the module it comes from. */
export interface ListPage {
  /** core/page/state.js */
  page: {
    readonly state: PageState;
    readonly panes: { others: ActorPane[]; apps: AppPane[] };
    readonly SNAPSHOT: { avatars?: Record<string, string> } | null;
    readonly PANE: unknown;
  };
  /** core/page/helpers.js: the page's marks and words */
  helpers: {
    readonly BESIDE_KEY: string;
    readonly MAC: boolean;
    readonly ICONS: Readonly<Record<string, string>>;
    readonly avatarMode: string;
    closeIcon(): Node;
    saveIcon(on: boolean): Node;
    hideIcon(): Node;
    strokeIcon(d: string, size?: number): SVGElement;
    harnessBadge(h: string): Node;
    harnessLogo(h: string | null | undefined): Node;
    harnessInfo(h: string | null | undefined): unknown;
    harnessName(h: string | null | undefined): string;
  };
  /** core/page/code.js */
  code: { tildePath(path: string, home?: string): string };
  /** features/page/data.js: the home and the actor shown, loaded and drawn */
  data: {
    readonly drawn: { agents?: unknown };
    listSignature(): unknown;
    loadHome(): Promise<void>;
    redrawList(): void;
    setLive(text: string): void;
    setAbout(open: boolean): void;
    refresh(now?: boolean): Promise<void>;
    render(now?: boolean): void;
  };
  panes: PanesPart;
  /** features/layout/new-tab.ts */
  newTab: { refreshNewTab(): void };
  /** features/notify/page.ts */
  notify: {
    openNotice(gname: string, id: string, n: unknown): void;
    dismissNotice(gname: string, id: string, n: unknown): void;
    dropGone(home: PageHome): void;
  };
  /** features/apps: an app's own agent, the Apps page, the apps' host, an agent's request to install one */
  appActors: {
    appRole(s: { session?: { role?: string | null } | null }): { key: string } | null;
    actorLogo(a: Actor): Node;
    appAsked(a: Actor, text: string | null | undefined): string | null | undefined;
    appAskedOf(text: string, a?: Actor): unknown;
  };
  /** features/apps/settings-app.ts: Settings (apps/settings) opened, the apps installed read again */
  settingsApp: { appsChanged(): Promise<void> | void; homeCame(requests: readonly { id: string }[]): void };
  /** features/apps/native.ts: what floats over a desktop Browser's page, once that page is out of sight */
  native: { onceUncovered(node: Element, wait: number, then: () => void): () => void };
  appHost: AppHostPart;
}

/** The page's parts, once linkList has handed them over (before any module of the list starts). */
export let L: ListPage = null as unknown as ListPage;
export function setListPage(link: ListPage): void {
  L = link;
}

/** The page's state; its home (there once the page has loaded it); whether it is a snapshot (no server), or a pane's
 * frame (no list of its own). */
export const S = (): PageState => L.page.state;
export const home = (): PageHome => L.page.state.home!;
export const snap = (): boolean => !!L.page.SNAPSHOT;
export const inPane = (): boolean => !!L.page.PANE;
