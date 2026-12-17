// What the panes, their tasks and the work area do for the other features (`layout`), and what the page's own home does
// for them (`home`): each a call of the layout's modules, read through its namespace when called (the shapes of what
// they take: core/features/).
import type { GroupApp } from "../../core/features";
import type { PageActor, PageGatherer, PageHome } from "../../core/page/types";
import * as chatFrames from "./chat-frames";
import { focusBoxOf } from "./chat-frames";
import * as groupApps from "./group-apps";
import * as H from "./home";
import { homeDrawn } from "./home-drawn";
import * as items from "./items";
import * as lifecycle from "./lifecycle";
import { panelMenuAt } from "./moves";
import * as newTab from "./new-tab";
import * as paneLinks from "./pane-links";
import { closeSettings, settingsAhead, showSettings } from "./settings-page";
import * as panes from "./panes";
import * as seen from "./seen";
import * as shown from "./shown";
import * as slots from "./slots";
import * as top from "./top";

/** `get()`'s function, called as it is when called (late: a module of an import cycle may not have run yet when this
 * one does). */
const late = <F extends (...a: never[]) => unknown>(get: () => F): F => ((...a: Parameters<F>) => get()(...a)) as F;

export const layout = {
  focusedPane: late(() => panes.focusedPane),
  focusPane: late(() => panes.focusPane),
  closePane: late(() => panes.closePane),
  closeHere: late(() => panes.closeHere),
  closeHerePane: late(() => panes.closeHerePane),
  savePanes: late(() => panes.savePanes),
  restorePanes: late(() => panes.restorePanes),
  taskKey: late(() => panes.taskKey),
  drawWho: late(() => panes.drawWho),
  paneSig: late(() => panes.paneSig),
  paneNote: late(() => panes.paneNote),
  watchTop: late(() => panes.watchTop),
  setAutoShown: late(() => panes.setAutoShown),
  startTabs: late(() => panes.startTabs),
  enterSkipped: late(() => panes.enterSkipped),
  startPlacing: late(() => panes.startPlacing),
  showActorsApp: late(() => panes.showActorsApp),
  restoreAppPanes: late(() => panes.restoreAppPanes),
  appClosed: late(() => panes.appClosed),
  showSettings: late(() => showSettings),
  closeSettings: late(() => closeSettings),
  settingsAhead: late(() => settingsAhead),
  placeSlots: late(() => slots.placeSlots),
  overlayApps: late(() => slots.overlayApps),
  openOverlay: late(() => slots.openOverlay),
  openLink: late(() => paneLinks.openLinkHere),
  openDockAction: late(() => paneLinks.openDockAction),
  topChanged: late(() => top.topChanged),
  topMount: late(() => top.topMount),
  chatMin: late(() => top.chatMin),
  canMinimize: late(() => top.canMinimize),
  framedPane: late(() => chatFrames.framedPane),
  agentApp: (): string | null => chatFrames.agentApp()?.name ?? null,
  shown: late(() => shown.shown),
  onShown: late(() => shown.onShown),
  shownChanged: late(() => shown.shownChanged),
  newTab: late(() => newTab.newTabShown),
  onNewTab: late(() => newTab.onNewTab),
  setNewTabDraft: late(() => newTab.setNewTabDraft),
  replaceNewTabDraft: late(() => newTab.replaceNewTabDraft),
  setStart: late(() => newTab.setStart),
  focusBox: (): void => focusBoxOf(panes.focusedPane()),
  panelMenu: late(() => panelMenuAt),
  showItem: late(() => items.showItem),
  showLaunchedActor: late(() => items.showLaunchedActor),
  closeItem: late(() => items.closeItem),
  endApp: late(() => lifecycle.endApp),
  follow: late(() => items.follow),
  appInfo: late(() => groupApps.appInfo),
  readApps: late(() => groupApps.readApps),
  selectApp: (gname: string, o: GroupApp) => items.selectApp(gname, o as Parameters<typeof items.selectApp>[1]),
  /** `run` with the tab shown's new-tab page opening something meanwhile: what it routes goes in that tab */
  filling: async <T>(run: () => Promise<T>): Promise<T> => {
    const tabs = panes.workPlacer?.tabs;
    tabs?.filling(true);
    try {
      return await run();
    } finally {
      tabs?.filling(false);
    }
  },
};

const asGroup = (g: PageGatherer) => g as unknown as Parameters<typeof H.firstAgent>[0];
/** The page's own home: its takes, its reads, what the reader has seen. */
export const home = {
  takeHome: (h: PageHome) => seen.takeHome(h as unknown as Parameters<typeof seen.takeHome>[0]),
  markSeen: late(() => seen.markSeen),
  firstAgent: (g: PageGatherer) => H.firstAgent(asGroup(g)) as PageActor | undefined,
  renderAgents: late(() => homeDrawn),
};
