// Settings' panel (apps/settings; DESIGN.md, "The end": Lighthouse's first party apps, step H): connected first (the panel
// kit's `lighthouse`, /_lighthouse/lighthouse.js: bound to its instance, the home's own -- connected, and ag's settings asked,
// by index.html's head as this script still loads), then drawn -- General shown, with those settings -- the page's
// theme followed (ui.theme), and the links to a place in it taken (lighthouse.links.onOpen: links.ts).
import "./styles";
import { createRoot } from "react-dom/client";
import { setLighthouse, type PanelLighthouse } from "./lighthouse";
import { opened } from "./links";
import { useSettings } from "./general/store";
import { appsAhead, Settings, show, useShown } from "./Settings";

async function boot(): Promise<void> {
  const early = window.settingsEarly; // (connected, and ag's settings asked, as this script loaded: index.html)
  const g = (await (early?.lighthouse ?? window.Lighthouse!.connect())) as unknown as PanelLighthouse;
  setLighthouse(g);
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  createRoot(document.getElementById("app")!).render(<Settings />);
  useShown.setState({ part: "general" }); // General shown, with the settings the head asked
  void useSettings
    .getState()
    .load(early?.config)
    .catch(() => {})
    .then(() => new Promise((drawn) => requestAnimationFrame(() => setTimeout(drawn)))) // (General drawn first)
    .then(() => (window.requestIdleCallback ?? setTimeout)(() => void appsAhead()));
  g.links.onOpen((form, values) => opened(form, values as Record<string, unknown>));
  // shown again (its tab come back to): what it shows read again -- an app installed elsewhere, config.toml edited
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") show(useShown.getState().part);
  });
}

void boot().catch((e: unknown) => {
  const app = document.getElementById("app");
  if (app) app.textContent = `Settings could not start: ${(e as Error).message || e}`;
  console.error(e);
});
