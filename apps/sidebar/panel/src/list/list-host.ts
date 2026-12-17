// What the list in React calls of the page (host.ts's ListHost): what a press, a key or a drag on a row does -- the
// list's own modules' -- and what of a row the page still builds (a folder's start menu, a harness's mark, the form for
// a new actor), the panes' module's.
import { sys } from "./calls";
import { TASK_KINDS } from "@lighthouse/ui/words";
import { ago } from "@lighthouse/ui/format";
import { contributions } from "../frame/features";
import { taskApps, taskOf } from "./bound";
import {
  closeActor,
  closeApp,
  closeSession,
  closeTask,
  discardSession,
  openTask,
  saveTask,
  selectApp,
} from "./task-acts";
import { cardHide, HOVERS } from "./hover-card";
import * as drag from "./drag";
import { appFace, appMarkOf, avatarSrc } from "./faces";
import {
  aimStart,
  closeAskSays,
  closeFolder,
  deleteFolder,
  endFolderEdit,
  folderBox,
  folderClosing,
  isOpenFolder,
  pressClose,
  reopenFolder,
  setFolderClosing,
  startFolderEdit,
  toggleFolder,
} from "./folders";
import { aloneMenu, aloneOpening } from "./group-moves";
import type { ListHost } from "./host";
import { appMarkImg } from "../frame/apps";
import { dockApps, dockMenu, openDockApp } from "./app-pins";
import { L, S, snap } from "./link";
import {
  agentsFolded,
  CTX,
  foldMore,
  renderAgents,
  setHidden,
  setSaved,
  toggleAgents,
  toggleFold,
  togglePick,
} from "./list";
import { listButtonsInfo, setListHidden, setListMode } from "./modes";
import { listDrawing } from "./mount";
import { endRename, nameBox, nameNote, startItemRename, startRename } from "./naming";
import * as LG from "./groups";
import * as LS from "./status";

// The button starting a coordinator agent over a node (Parts.tsx's CrewButton), as the list draws it -- or opening its
// closed one: none while the node has one open (its row is listed at the node's top), nor while none can be started
function crewInfo(g: Parameters<ListHost["crew"]>[0], node: string): ReturnType<ListHost["crew"]> {
  const [cg, there] = LG.crewAt(CTX, node, g);
  const shut = !!cg && !!there && LS.crewShut(CTX, cg, there);
  if (there && !shut) return null;
  if (!shut && !L.panes.startable().length) return null;
  const place = LG.crewPlace(CTX, node),
    what =
      node === "all"
        ? "every group's agents"
        : node.startsWith("group:")
          ? `${place}'s agents`
          : `the agents in ${place}`;
  const starting = S().starting;
  return {
    disabled: !!starting,
    busy: !!starting && starting.harness === "crew" && starting.node === node,
    title: shut ? `Open the coordinator agent for ${what} · it is closed` : `Start a coordinator agent for ${what}`,
    label: shut ? `Open the closed coordinator agent over ${place}` : `Start a coordinator agent over ${place}`,
  };
}
const H = () => L.helpers;

export const LIST_HOST: ListHost = {
  get snapshot() {
    return snap();
  },
  hovers: () => HOVERS.matches,
  get besideKey() {
    return H().BESIDE_KEY;
  },
  harnessName: (h) => H().harnessName(h),
  ago,
  avatarSrc,
  nameNote,
  taskKind: (k) => (TASK_KINDS[k as string] || k) as string,
  newFolder: () => {
    if (agentsFolded) toggleAgents();
    startFolderEdit();
  },
  aloneMenu,
  aloneOpening,
  listButtons: () => listButtonsInfo(),
  setListMode,
  setListHidden,
  iconPath: (name) => H().ICONS[name] || name,
  // A folder's "+" starts agents.
  startMenu: (g, f) => L.panes.startMenu(g, f, "Agents"),
  startOpening: (f) => {
    L.panes.closePops();
    aimStart(f ? f.id : null);
  },
  closePops: () => L.panes.closePops(),
  folderMore: (f, crew) => ({
    head: f.name,
    items: [
      { icon: "folderNew", text: "New folder", run: () => startFolderEdit(null, f.id) },
      { icon: "pencil", text: "Rename", run: () => startFolderEdit(f.id) },
      { mark: H().hideIcon(), text: "Hide", run: () => void setHidden(f.id, true) },
      {
        icon: "bin",
        text: crew ? "Delete (its coordinator agent closes)" : "Delete",
        run: () => void deleteFolder(f.id),
      },
    ],
  }),
  deleteFolder: (id) => void deleteFolder(id),
  reopenFolder: (id) => void reopenFolder(id),
  pressClose: (f) => pressClose(f, "list", renderAgents),
  newForm: () => L.panes.newForm(),
  formAt: () => JSON.stringify([S().adding, S().starting]),
  harnessLogo: (h) => H().harnessLogo(h),
  appFace: (o) => appFace(o),
  appMark: (o) => appMarkOf(o),
  icon: (name, size) => H().strokeIcon(H().ICONS[name] || name, size),
  saveIcon: (on) => H().saveIcon(on),
  hideIcon: () => H().hideIcon(),
  closeIcon: () => H().closeIcon(),
  crew: crewInfo,
  openCoordinator: (g, node) => L.panes.openCoordinator(g, node),
  contributed: (g, a, status) => {
    if (snap()) return [];
    const t = taskOf(a);
    const apps = new Set(t === null ? [] : taskApps(g, t).map((o) => o.app.name));
    const facts = { status, harness: a.harness || "", coordinator: a.role === "coordinator" };
    return contributions.at("actor.row", (app) => ({ ...facts, attached: apps.has(app) }), {
      channel: a.channel,
      group: g.name,
    });
  },
  taskContributed: (g, r) =>
    snap()
      ? []
      : contributions.at("task", () => ({ actors: r.members.length, apps: r.apps.length }), {
          group: g.name,
          task: `t${r.t.id}`,
          actors: r.members.map((a) => a.channel),
        }),
  badges: (g, a) => (snap() ? [] : contributions.badges(g.name, a.channel)),
  contributionIcon: (name, size) => contributions.icon(name, size),
  toggleFolder,
  toggleFold,
  toggleAgents,
  dockApps,
  dockMenu,
  openDockApp: (app, ev) => {
    cardHide();
    void openDockApp(app, ev);
  },
  launcherMark: (app) => (app.mark ? appMarkImg(app) : H().strokeIcon(H().ICONS.app, 16)),
  foldMore,
  openFolder: (id) => {
    if (!isOpenFolder(id)) toggleFolder(id);
  },
  pick: (gname, c, ev) => void L.panes.pick(gname, c, ev),
  pickBeside: (gname, c, ev) => L.panes.pickBeside(gname, c, ev),
  togglePick,
  cardHide: () => cardHide(),
  openTask: (gname, id, ev) => void openTask(gname, id, null, ev),
  selectApp: (gname, o, ev) => void selectApp(gname, o, ev),
  appPanelMenu: (gname, o, ev) => L.panes.appPanelMenu(gname, o, ev),
  setSaved: (gname, a, save) => void setSaved(gname, a, save),
  saveTask: (gname, id, save) => void saveTask(gname, id, save),
  closeTask: (gname, id) => void closeTask(gname, id),
  closeApp: (gname, o) => void closeApp(gname, o),
  minimize: (gname, item) => {
    cardHide();
    void sys()
      .layout.close(gname, item)
      .catch((err: Error) => L.panes.paneNote(err.message));
  },
  setHidden: (id, hide) => void setHidden(id, hide),
  startFolderEdit,
  closeActor: (g, a, how) => void closeActor(g, a, how === "close" ? closeSession : () => discardSession(g, a)),
  startRename,
  startItemRename,
  endRename: (keep) => void endRename(keep),
  endFolderEdit,
  renaming: () => {
    const r = S().renaming;
    return (
      r && {
        value: r.value,
        placeholder: r.kind ? r.auto || "" : "Name this agent",
        label: r.kind ? `This ${r.kind}'s name` : "This agent's name",
      }
    );
  },
  nameRef: (n) => nameBox.ref(n),
  nameTyped: (v) => {
    const r = S().renaming;
    if (r) r.value = v;
  },
  // Tab away keeps it (a press has ended it already) -- not a blur of the list's own drawing, nor the window going to
  // the back (it comes back focused)
  nameBlur: () => {
    if (!listDrawing() && document.hasFocus() && nameBox.ownsNaming()) void endRename(true);
  },
  folderEditing: () => {
    const f = S().folderEdit;
    return f && { value: f.value, label: f.id === null ? "The new folder's name" : "The folder's name" };
  },
  folderRef: (n) => folderBox.ref(n),
  folderTyped: (v) => {
    const f = S().folderEdit;
    if (f) f.value = v;
  },
  folderBlur: () => {
    if (!listDrawing() && document.hasFocus() && folderBox.ownsEdit()) endFolderEdit(true);
  },
  closeAsk: (f) => closeAskSays(f),
  closeFolderGo: (f) => {
    setFolderClosing(null);
    void closeFolder(f);
  },
  closeAskCancel: () => {
    setFolderClosing(null);
    renderAgents();
  },
  askFocus: (which) => {
    if (folderClosing) folderClosing.focus = which;
  },
  dragActor: (ev, g, a) => drag.startDrag(ev, g, { cs: drag.draggedWith(g, a) }),
  dragItems: (ev, g, items) => drag.startDrag(ev, g, { cs: items }),
  dragFolder: drag.dragFolder,
  dragEnd: () => drag.endDrag(),
  dropEnter: drag.dropEnter,
  dropOver: drag.dropOver,
  dropLeave: drag.dropLeave,
  drop: drag.dropDone,
};
