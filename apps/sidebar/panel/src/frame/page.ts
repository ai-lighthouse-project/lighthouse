// WHAT THE LIST TAKES FROM THE PAGE AROUND IT (its link.ts's ListPage), in the Sidebar's frame: each part made of what
// a first party panel has -- the system tier's calls, what the page shows (layout.watch: frame/shown.ts), the home
// (frame/home.ts), the apps found (frame/apps.ts) -- or of the Sidebar's own:
//
//   page        the Sidebar's state (page/state.ts); no panes of its own, not an actor pane's frame; a snapshot's data in
//               a snapshot's frame (its list drawn as a snapshot's)
//   helpers     the marks and words it draws with (page/icons, dom, harness, avatar: what the page's were)
//   data        a short note in the page (notify.say); the home asked for whole again (its follower's again: after a
//               change of the list's own, as the page read its own again); the list drawn again
//   panes       what the page shows, as layout.watch says it -- the actors' panes in sight and the one in focus, its
//               own pane's away, the task selected, the tabs -- and what a press asks of it: an item shown by its tab
//               rules (layout.show), closed wherever it shows (layout.close), a coordinator agent started and shown;
//               a note said; none of the page's own layout work is the Sidebar's (it is the page's, behind those
//               calls). What starts actors -- the start menus and boxes, the card's start buttons, the new actor's
//               form -- the Sidebar's own (frame/starts.ts)
//   notify      an app's notification opened (notify.open) or dismissed (notify.settle)
//   appActors   an app's own agent (its role), its avatar from the platform's origin, an app's words in a message
//   appHost     the apps found (apps.list), an app's instance opened (apps.open)
import { listViews } from "@lighthouse/ui/home/list";
import { askedFrom, askedOfFrom, roleOf, type AskingApp } from "@lighthouse/ui/asked";
import { tildePath } from "@lighthouse/ui/highlight";
import { startCwd } from "@lighthouse/ui/start-rules";
import { avatarSrc } from "@lighthouse/ui/stage/model";
import { appItem, key, parse as parseKey } from "@lighthouse/ui/home/keys";
import type { ListPage, PanesPart } from "../list/link";
import type { AnyEvent } from "../list/host";
import type { Actor, AppManifest, Gatherer } from "../list/types";
import { avatarMode } from "../page/avatar";
import { BESIDE_KEY, MAC, el } from "../page/dom";
import { harnessBadge, harnessInfo, harnessLogo, harnessName } from "../page/harness";
import { ICONS, closeIcon, hideIcon, saveIcon, strokeIcon } from "../page/icons";
import { state } from "../page/state";
import { appMarkImg, appNamed, appsFound, appsLoaded, readApps } from "./apps";
import { lighthouse } from "./features";
import * as LG from "../list/groups";
import { CTX } from "../list/list";
import * as S from "./shown";
import * as ST from "./starts";
import { aloneStart } from "./start-in-group";

/** What the Sidebar hands the page of a press: the keys held, as layout.show takes them. */
export const keysOf = (ev: AnyEvent | Record<string, never> | null | undefined) => {
  const e = (ev || {}) as { altKey?: boolean; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean };
  return { alt: !!e.altKey, shift: !!e.shiftKey, ctrl: !!e.ctrlKey, meta: !!e.metaKey };
};
const say = (text: string) => void lighthouse.system.notify.say(text).catch(() => {});
const showItem = (group: string, item: string, ev?: AnyEvent | Record<string, never> | null, view?: string | null) =>
  lighthouse.system.layout
    .show(group, item, { keys: keysOf(ev), ...(view ? { view } : {}) })
    .catch((e: unknown) => say(`Not shown: ${String((e as Error).message || e)}`));
/** An item's panes and panels closed wherever the page shows them, by its key (or the item named). */
const closeIn = async (k: string | null, item?: string | null): Promise<void> => {
  if (!k) return;
  const { group, id } = parseKey(k);
  await lighthouse.system.layout.close(group, item || id).catch(() => {});
};
const apps = (): AskingApp[] => appsFound() as unknown as AskingApp[];
/** A node's coordinator agent asked for (a crew button, a "+" menu's "Coordinator agent" line): the one the list has over that node -- open, or closed: never a second -- shown, as a click on its row shows
 * it; else one started over the node (agents.coordinator: on `harness`, else the first harness that runs here; in the
 * directory of the actor latest at work under it), then shown. */
function openCoordinator(g: Gatherer | null, node: string, harness?: string): void {
  const [cg, there] = LG.crewAt(CTX, node, g);
  if (cg && there) {
    const answered = S.pressed(cg.name, there.channel);
    void showItem(cg.name, there.channel, null, "files").finally(answered);
    return;
  }
  startCoordinator(g, node, harness);
}
/** One started over the node (agents.coordinator), on `harness` if named, then shown. */
const startCoordinator = (g: Gatherer | null, node: string, harness?: string): void =>
  void lighthouse.system.agents
    .coordinator(node, harness ? { harness } : undefined)
    .then((s) => {
      const got = s as { gatherer?: string; session_id?: string };
      if (got.gatherer && got.session_id)
        return lighthouse.system.layout
          .show(got.gatherer, got.session_id, { focus: true })
          .catch((e: unknown) => say(`Not shown: ${String((e as Error).message || e)}`));
    })
    .catch((e: unknown) => say(`Not started: ${String((e as Error).message || e)}${g ? "" : ""}`));
/** An app's row right-clicked, its panel in sight: the page's menu of that panel (where it moves, "Close panel"), at the
 * press (layout.panel_menu) -- its panel not in sight, the browser's own. */
export function appPanelMenu(gname: string, id: string, ev: MouseEvent): void {
  const item = appItem(id);
  if (!S.shown.shown.some((i) => i.group === gname && i.item === item)) return;
  ev.preventDefault();
  ev.stopPropagation();
  void lighthouse.system.layout.panelMenu(gname, item, ev.clientX, ev.clientY).catch(() => {});
}

const laidOut = new Set<string>();

/** The task key of an actor of group `gname` (read off the home's tasks): `${g}\0t<n>`, else its own. */
function taskKeyOf(gname: string, c: string): string {
  const t = state.home ? listViews(state.home).tasks : undefined;
  const n = t && t.tasked[c];
  return n !== undefined && t?.tasks.some((x) => x.id === n) ? key(gname, `t${n}`) : key(gname, c);
}

const panes: PanesPart = {
  actorPanes: () => [],
  shownGone: () => {},
  appClosed: () => {},
  appMarkImg: (app) => appMarkImg(app),
  appPaneTask: () => null,
  appPanelMenu: (gname, o, ev) => appPanelMenu(gname, (o as { id: string }).id, ev as MouseEvent),
  appSelected: S.appSelected,
  appsAtWork: () => {},
  appsOnlyKey: S.appsOnlyKey,
  appsSelected: () => {},
  cardStart: ST.cardStart,
  cardStartPress: ST.cardStartPress,
  closePane: () => {},
  closePop: ST.closePop,
  closePops: ST.closePop,
  closedInTabs: closeIn,
  cwdOf: (a) => (a as Actor).cwd || (a as Actor).session?.cwd || "",
  drawWho: () => {},
  enterAppTask: () => {},
  focusPane: () => {},
  focusedActor: S.focusedActor,
  isAt: (sel, g, c) => !!sel && sel[0] === g && sel[1] === c,
  isAway: () => S.shown.away,
  openedActor: S.openedActor,
  moveEnd: () => {},
  newForm: ST.newForm,
  noHarness: ST.noHarness,
  openActors: S.openActors,
  openCoordinator: (g, node, harness) => openCoordinator(g as Gatherer | null, node, harness),
  openPop: (key, at, what) => ST.openPop(key, at, what as Parameters<typeof ST.openPop>[2]),
  openTaskBeside: (gname, k) => {
    const { id } = parseKey(k);
    return showItem(gname, id, { metaKey: true } as never);
  },
  paneNote: say,
  openTaskHere: () => Promise.resolve(),
  pick: (gname, c, ev) => {
    const answered = S.pressed(gname, c); // (marked the one shown at once: the page's word follows)
    return showItem(gname, c, ev).finally(answered);
  },
  pickBeside: (gname, c, ev) => {
    if (!MAC || !(ev as MouseEvent).ctrlKey) return;
    (ev as MouseEvent).preventDefault?.();
    void showItem(gname, c, { ctrlKey: true } as never);
  },
  placeIfShown: () => {},
  popButton: ST.popButton,
  railNewBox: ST.railNewBox,
  rememberTask: () => {},
  rowPop: ST.rowPop,
  selectedTask: S.selectedTask,
  show: (gname, c, view) => showItem(gname, c, null, view),
  showActorsApp: () => {},
  shownPanels: () => [],
  startCwd: (g) => startCwd(g as { agents: Actor[] }),
  startMenu: ST.startMenu,
  startSession: (gname, cwd, harness, join, where) => ST.startSession(gname, cwd, harness, join, false, where),
  startable: ST.startable,
  agentItems: ST.agentItems,
  aloneStart,
  crewItems: ST.crewItems,
  aloneStarts: ST.aloneStarts,
  nextFace: ST.nextFace,
  taskAppsOpening: null,
  taskKey: (gname, c) => taskKeyOf(gname, c),
  taskLayout: () => null,
  get tasksLaidOut() {
    return laidOut;
  },
  viaTabs: () => Promise.resolve(false),
  workPlacer: { tabs: { where: S.tabWhere, draw: () => {} } },
};

/** The actor's avatar (in its frame: a coordinator agent's in a hexagon), its harness's badge at the corner (an app's
 * actor: its app's mark at the other); one with none, its harness's mark alone. */
function actorLogo(a: Actor): Node {
  const src = avatarSrc(a);
  if (!src) return harnessLogo(a.harness);
  const r = roleOf(a.role ?? null);
  const app = r ? appNamed(r.app) : undefined;
  const mark = app && app.mark ? appMarkImg(app) : null;
  if (mark) mark.className = "app-badge";
  return el(
    "span",
    { class: "logo avatar" + (mark ? " app-agent" : "") },
    el("img", { src, alt: "", draggable: "false" }),
    mark,
    harnessBadge(a.harness),
  );
}

/** A snapshot's data, in a snapshot's frame (src/snapshot.ts); none, a live page's. */
const SNAPSHOT = ((window as unknown as { AG_SNAPSHOT?: unknown }).AG_SNAPSHOT ?? null) as {
  avatars?: Record<string, string>;
} | null;

/** The list's page, in the frame. */
export function framePage(redraw: () => void, again: () => void): ListPage {
  return {
    page: {
      get state() {
        return state;
      },
      panes: { others: [], apps: [] },
      SNAPSHOT: SNAPSHOT, // (a snapshot's frame: its data, as the page's list read it -- src/snapshot.ts)
      PANE: null,
    },
    helpers: {
      BESIDE_KEY,
      MAC,
      ICONS,
      get avatarMode() {
        return avatarMode;
      },
      closeIcon,
      saveIcon,
      hideIcon,
      strokeIcon,
      harnessBadge,
      harnessLogo,
      harnessInfo,
      harnessName,
    },
    code: { tildePath: (p, home) => tildePath(p, home) },
    data: {
      drawn: {},
      listSignature: () => null,
      loadHome: () => {
        again();
        return Promise.resolve();
      },
      redrawList: redraw,
      setLive: say,
      setAbout: () => {},
      refresh: () => Promise.resolve(),
      render: () => {},
    },
    panes,
    newTab: { refreshNewTab: () => {} },
    notify: {
      openNotice: (gname, id, n) =>
        void lighthouse.system.notify
          .open(gname, id, String((n as { id?: string; key?: string }).id ?? ""))
          .catch(() => {}),
      dismissNotice: (gname, id, n) =>
        void lighthouse.system.notify
          .settle(gname, id, String((n as { id?: string; key?: string }).id ?? ""))
          .catch(() => {}),
      dropGone: () => {},
    },
    appActors: {
      appRole: (s) => roleOf(s && s.session && s.session.role),
      actorLogo: (a) => actorLogo(a),
      appAsked: (a, text) => askedFrom(apps(), text, a.last_user_by), // (step 30: by the record, else its words)
      appAskedOf: (text, a) => askedOfFrom(apps(), text, a?.last_user_by),
    },
    settingsApp: { appsChanged: () => readApps(), homeCame: () => {} },
    native: {
      onceUncovered: (_node, _wait, then) => {
        then();
        return () => {};
      },
    },
    appHost: {
      found: appsFound,
      loaded: appsLoaded,
      named: (name) => appNamed(name),
      instanceOf: (_app, _g, id) => Promise.resolve((state.home?.instances || {})[id] || null),
      groupApps: (gname) => lighthouse.system.apps.list({ group: gname }).catch(() => null),
      open: (app, gname, folder, _key, reuse) =>
        lighthouse.system.apps
          .open(app, gname, { ...(folder ? { folder } : {}), ...(reuse ? { reuse: true } : {}) })
          .then((i) => i as unknown as { id: string }),
    },
  };
}
export type { AppManifest, Gatherer };
