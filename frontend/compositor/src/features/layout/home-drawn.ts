// THE PAGE DRAWN AGAIN AS THE HOME CHANGES -- what of it reads the home, now that the list of actors is the Sidebar's
// (its frame follows the home itself): the top bar's counts, the work area's blocks and the screen tabs' marks, a new
// tab's page (the Launcher's: told the actor selected), the settings panel's Manage groups and foot (the home it reads,
// the hook servers running) -- and what the page shows told again to the Sidebar (layout.watch).
import * as HG from "@lighthouse/ui/home/groups";
import { CTX } from "./home";
import { snap, state } from "./common";
import { refreshNewTab } from "./new-tab";
import { shownChanged } from "./shown";
import { drawTotals } from "./Totals";
import { placeIfShown, workPlacer } from "./work-area";
import * as pageData from "./page-data";
import { useChrome } from "../../core/store/chrome";

/** The page's parts that read the home drawn again. */
export function homeDrawn(): void {
  const home = state.home;
  if (!home) return;
  pageData.drawn.agents = pageData.listSignature(); // what a home's draw compares with
  shownChanged(); // (what the page shows, told again to the Sidebar's frame: layout.watch)
  const box = document.getElementById("top-totals");
  if (box) drawTotals(box, HG.totals(CTX as never));
  placeIfShown(); // an actor or an app put in a task, or taken out: its block now
  if (workPlacer) workPlacer.tabs.draw(); // what each screen tab's actors do
  refreshNewTab(); // a new tab's page (the Launcher's) told the actor selected, as it is now
  // the logo's menu: Manage groups (one database's alone), the home it reads, the hook servers running (app/About.tsx)
  const servers = (home as { hook_servers?: { port: number; upstream: string }[] }).hook_servers || [];
  const now = {
    groups: !snap() && !!(home as { merged?: boolean }).merged,
    homePath: (home as { home?: string }).home || "",
    servers: servers.length ? servers.map((s) => `:${s.port} → ${s.upstream}`).join("\n") : "None running.",
  };
  const was = useChrome.getState();
  if (now.groups !== was.groups || now.homePath !== was.homePath || now.servers !== was.servers)
    useChrome.setState(now);
}
