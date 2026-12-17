// WHAT AN AGENT PANE'S AGENT IS MADE OF AND GIVEN (DESIGN.md, step 25.4), told its Chat with its pane (ui.pane's
// `own`: chat-frames.ts) for Details' agent section: its executor by the platform's executor rule as the home says it
// (@lighthouse/ui's executorOf: its own executor window, else its task's, else the Local one at its folder), the machines
// it can be moved to (the home's, This Mac first: machinesOf), and the other apps given to it (appsGiven: its own,
// attached to it, in its task, its group's -- panel-less ones too: the agent's own view), each as the list says it,
// its app's label and mark, and whether it opens in a panel. Read off the page's home and the apps found, as each pane
// is told (none in a snapshot: nothing to move or open there).
import { appsGiven, executorOf, machinesOf } from "@lighthouse/ui/home/executors";
import { appTitle, groupApp, hasPanel } from "@lighthouse/ui/home/tasks";
import { gathererNamed, snap, state } from "./common";
import * as H from "./home";
import * as appHost from "../apps/host";
import type { OwnSaid } from "../apps/host";
import type { AppManifest } from "./types";

const manifestOf = (name: string): AppManifest | null => (appHost.named(name) as AppManifest | null) || null;
/** Whether app `name` has the [executor] role (apps.list's `executor`): what @lighthouse/ui's executorOf is told. */
export const isExecutor = (name: string): boolean => !!(manifestOf(name) as { executor?: unknown } | null)?.executor;

/** Agent `c` of group `g`'s own (module doc); null where there is none to tell: no agent, no home, a snapshot. */
export function ownOf(g: string | null, c: string | null): OwnSaid | null {
  const group = g ? gathererNamed(g) : null,
    a = group && c ? H.actorOf(group, c) : null;
  if (!group || !a || !state.home || snap()) return null;
  const apps = appsGiven(H.CTX, group.name, a, isExecutor, (name) => groupApp(manifestOf(name))).map((i) => {
    const m = manifestOf(i.app);
    const label = m?.label || i.app;
    return {
      id: i.id,
      app: i.app,
      title: appTitle({
        app: m || { name: i.app, label },
        id: i.id,
        title: i.title,
        name: i.name,
        folder: i.folder,
        group: group.name,
      }),
      label,
      mark: m?.mark ? `${location.origin}/apps/mark/${encodeURIComponent(i.app)}.svg` : null,
      panel: hasPanel(m as never),
    };
  });
  return {
    executor: executorOf(H.CTX, group.name, a, isExecutor),
    machines: machinesOf(state.home as never),
    apps,
  };
}
