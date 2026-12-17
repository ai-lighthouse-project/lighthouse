// The dock keeps apps by name, while its status and instance actions come from the current home. An app the reader
// keeps running when closed (Settings' Apps page) is in it for as long as that runs, pinned or not: closed, its last
// instance stays open with no panel shown (the page's lifecycle.ts), and the Dock marks it running in the background
// -- its menu's "Stop Background" ends it there, until it is next opened.
import type { MouseEvent } from "react";
import { appItem, key } from "@lighthouse/ui/home/keys";
import { lighthouse } from "../frame/features";
import { appPanels, appSelected } from "../frame/shown";
import { launchPinnedApp, openableApps } from "../frame/starts";
import * as prefs from "../page/prefs";
import { startOf } from "./folder-groups";
import { aloneUnder } from "./group-moves";
import type { MenuInfo, MenuItem } from "./host";
import { L, S } from "./link";
import { CTX, renderAgents } from "./list";
import { appStatusOf } from "./status";
import { closeApp, closeApps, selectApp } from "./task-acts";
import { appShown, hasPanel, inAgentsOwn } from "./tasks";
import { dockStatus, iconStatus, instanceWork, ownAgents, strayWork } from "./dock-status";
import { startItemRename } from "./naming";
import { appPeerOf, peerSaid } from "./peer";
import type { AppItem, AppManifest, Gatherer, Status } from "./types";

const DOCK_KEY = "ag-platform-app-dock";
interface Retained {
  names: string[];
  removed: Record<string, string[]>;
}
const savedDock = () => prefs.json(DOCK_KEY) as Retained | null;
let retained: Retained = savedDock() ?? {
  names: (prefs.list("ag-platform-app-pins") ?? []).filter((name): name is string => typeof name === "string"),
  removed: {},
};
const opening = new Set<string>();
const choices = () => openableApps().filter(hasPanel);

export interface DockApp {
  app: AppManifest;
  instances: { g: Gatherer; item: AppItem; status: Status | null; notified: boolean }[];
  primary?: AppItem;
  status: Status | null;
  notified: boolean;
  focused: boolean;
  /** it runs in the background now: kept running when closed, no panel of its shown */
  background: boolean;
}

export function followAppPins(): void {
  window.addEventListener("storage", (ev) => {
    if (ev.key !== DOCK_KEY && ev.key !== null) return;
    retained = savedDock() ?? { names: [], removed: {} };
    if (S().home) renderAgents();
  });
}

function editDock(change: (next: Retained) => void): void {
  retained = savedDock() ?? retained;
  const before = JSON.stringify(retained);
  const next = { names: [...retained.names], removed: { ...retained.removed } };
  change(next);
  retained = next;
  if (JSON.stringify(next) !== before) prefs.keep(DOCK_KEY, next);
}

/** Each app's open instances, with what each's agents do (dock-status.ts): a notification unread said apart from that. */
function openInstances(own = ownAgents(CTX)): Map<string, DockApp["instances"]> {
  const by = new Map<string, DockApp["instances"]>();
  for (const g of CTX.home.gatherers) {
    for (const item of CTX.apps(g.name)) {
      if (item.app.first_party || !hasPanel(item.app)) continue;
      const notified = !!appStatusOf(CTX, g.name, item.id);
      const status = iconStatus(instanceWork(CTX, g, item, own), notified);
      const list = by.get(item.app.name) ?? [];
      list.push({ g, item, status, notified });
      by.set(item.app.name, list);
    }
  }
  return by;
}

/** Observe opens once per draw, outside React. Removed apps stay while open and can be retained again on a later launch. */
export function rememberOpenApps(): void {
  const open = openInstances();
  editDock((next) => {
    for (const [name, items] of open) {
      if (
        next.names.includes(name) ||
        (Object.hasOwn(next.removed, name) && items.every(({ item }) => next.removed[name].includes(item.id)))
      )
        continue;
      next.names.push(name);
      delete next.removed[name];
    }
  });
}

function keepApp(name: string, keep: boolean): void {
  editDock((next) => {
    if (keep) {
      if (!next.names.includes(name)) next.names.push(name);
      delete next.removed[name];
    } else {
      next.names = next.names.filter((saved) => saved !== name);
      const open = openInstances().get(name);
      if (open?.length) next.removed[name] = open.map(({ item }) => item.id);
      else delete next.removed[name];
    }
  });
  renderAgents();
}

export function dockApps(): (DockApp & { card?: string; editing: boolean })[] {
  const own = ownAgents(CTX);
  const open = openInstances(own);
  const available = new Map(choices().map((app) => [app.name, app]));
  const focused = appSelected(),
    visible = appPanels();
  const running = [...available.values()].filter((app) => app.background === "running").map((app) => app.name);
  return [...new Set([...retained.names, ...open.keys(), ...running])].flatMap((name) => {
    const instances = open.get(name) ?? [];
    const app = instances[0]?.item.app ?? available.get(name);
    if (!app) return [];
    const primary =
      instances.find(({ item }) => item.id === focused) ??
      instances.find(({ item }) => visible.has(item.id)) ??
      instances[0];
    const renaming = S().renaming;
    return [
      {
        app,
        card: primary ? key(primary.g.name, appItem(primary.item.id)) : undefined,
        editing:
          !!renaming && instances.some(({ g, item }) => renaming.g === g.name && renaming.c === appItem(item.id)),
        instances,
        primary: primary?.item,
        status: dockStatus(instances, strayWork(CTX, own, name, new Set(instances.map(({ item }) => item.id)))),
        notified: instances.some(({ notified }) => notified),
        focused: !!primary && primary.item.id === focused,
        background: app.background === "running" && !instances.some(({ item }) => visible.has(item.id)),
      },
    ];
  });
}

export function dockMenu(entry: DockApp): MenuInfo {
  const { app, instances } = entry;
  const items: MenuItem[] = [];
  const visible = appPanels();
  const labels = instances.map(({ item }) => appShown(item));
  const names = labels.map((label, i) =>
    labels.filter((other) => other === label).length > 1 ? `${label} (${i + 1})` : label,
  );
  for (const [i, { g, item, status, notified }] of instances.entries()) {
    const folder =
      item.folder && !inAgentsOwn(item) && !item.folder.endsWith("/" + labels[i]) && item.folder !== labels[i]
        ? item.folder
        : null;
    const { peer } = appPeerOf(item.inst);
    const note = [
      peer ? peerSaid(peer).text : null,
      item.detail || folder, // (1.29) what its app says it shows -- a Browser's page's address -- else its folder
      status?.[1],
      notified && status?.[0] !== "notified" ? "Unread notification" : null,
    ]
      .filter(Boolean)
      .join(" · ");
    const shown = visible.has(item.id);
    items.push({
      text: names[i],
      note,
      icon: "app",
      run: () => void selectApp(g.name, item),
      acts: [
        { icon: "pencil", label: `Rename ${names[i]}`, run: () => startItemRename(g, appItem(item.id)) },
        ...(shown
          ? [
              {
                icon: "M4 8h8",
                label: `Minimize ${names[i]}`,
                run: () =>
                  void lighthouse.system.layout
                    .close(g.name, appItem(item.id))
                    .catch((err: Error) => L.panes.paneNote(err.message)),
              },
            ]
          : []),
        { icon: "x", label: `Close ${names[i]}`, run: () => void closeApp(g.name, item) },
      ],
    });
  }
  if (app.dock_actions?.length) {
    if (items.length) items.push({ sep: true, text: "", run: () => {} });
    for (const { label } of app.dock_actions) {
      items.push({
        text: label,
        run: () => {
          const group = (startOf(CTX) ?? aloneUnder())?.name;
          if (!group) return L.panes.paneNote("Make a group first");
          void lighthouse.system.layout
            .dockAction(group, app.name, label)
            .catch((err: Error) => L.panes.paneNote(app.label + ": " + err.message));
        },
      });
    }
    items.push({ sep: true, text: "", run: () => {} });
  }
  if (entry.background) {
    items.push({
      text: "Stop Background",
      note: "Until it is next opened",
      run: () =>
        void lighthouse.system.apps
          .background(app.name, false)
          .catch((err: Error) => L.panes.paneNote(app.label + ": " + err.message)),
    });
    items.push({ sep: true, text: "", run: () => {} });
  }
  const kept = retained.names.includes(app.name);
  items.push({ text: kept ? "Remove from Dock" : "Pin to Dock", icon: "pin", run: () => keepApp(app.name, !kept) });
  // last, as Quit is in a Dock's menu: every open instance of the app closed at once -- but for one kept running when
  // closed, whose panels alone are closed (its primary's), as closing its last window leaves it: Stop Background ends it
  const keep = app.background === "running" ? (entry.primary ?? instances[0]?.item) : undefined;
  if (instances.some(({ item }) => item !== keep || visible.has(item.id))) {
    items.push({ sep: true, text: "", run: () => {} });
    items.push({
      text: "Close All",
      note: `${instances.length} open`,
      icon: "x",
      run: () =>
        void closeApps(
          instances.map(({ g, item }) => ({ g: g.name, item })),
          keep,
        ),
    });
  }
  return { head: app.label, items };
}

export async function openDockApp(entry: DockApp, ev: MouseEvent<HTMLButtonElement>): Promise<void> {
  const { app } = entry;
  if (opening.has(app.name)) return;
  opening.add(app.name);
  try {
    if (entry.primary) await selectApp(entry.primary.group, entry.primary, ev);
    else await launchPinnedApp(app, ev.currentTarget);
  } catch (err) {
    L.panes.paneNote(`${app.label}: ${(err as Error).message}`);
  } finally {
    opening.delete(app.name);
  }
}
