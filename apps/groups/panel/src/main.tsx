// Groups' panel (apps/groups; DESIGN.md, "The end": Lighthouse's first party apps, step 10): connected first (the panel
// kit's `galaxia`, /_galaxia/galaxia.js: Groups' instance of the overlay slot, in the first group), then Manage groups
// drawn -- its host the frame's (frame.ts: the system tier's calls, the home followed through home.watch) -- open as
// long as the page shows the overlay; the page's theme followed (ui.theme).
import "@galaxia/ui/old-keys"; // first: the keys this browser kept under the old name moved, before any is read
import "./styles";
import type { GalaxiaGlobal } from "@galaxia/kit/galaxia";
import { createRoot } from "react-dom/client";
import { frameHost, type PanelGalaxia } from "./frame";
import { openGroups, startGroups } from "./groups/groups";
import { setGroupsHost } from "./groups/host";
import { Groups } from "./groups/Manage";

declare global {
  interface Window {
    Galaxia?: GalaxiaGlobal;
  }
}

async function boot(): Promise<void> {
  const g = (await window.Galaxia!.connect()) as unknown as PanelGalaxia;
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  setGroupsHost(frameHost(g));
  openGroups();
  startGroups(() => createRoot(document.getElementById("app")!).render(<Groups />));
}

void boot().catch((e: unknown) => {
  const app = document.getElementById("app");
  if (app) app.textContent = `Groups could not start: ${(e as Error).message || e}`;
  console.error(e);
});
