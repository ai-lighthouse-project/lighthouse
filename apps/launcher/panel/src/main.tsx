// The Launcher's panel (apps/launcher; DESIGN.md, "The end": Lighthouse's first party apps): connected first (the panel
// kit's `lighthouse`, /_lighthouse/lighthouse.js, a first party app's: its instance the new_tab slot's, in the first group), then
// drawn, the page's theme followed (ui.theme) and what it draws from followed (start.ts) -- and the screen tabs' keys
// left to the page.
import "./styles";
import { createRoot } from "react-dom/client";
import type { PanelLighthouse } from "./lighthouse";
import { Launcher } from "./Launcher";
import { focusBox } from "./MessageBox";
import { start } from "./start";

const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");

async function boot(): Promise<void> {
  const g = (await window.Lighthouse!.connect()) as unknown as PanelLighthouse;
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  createRoot(document.getElementById("app")!).render(<Launcher />);
  start(g);
  // the page focusing the panel's frame (its keyboard given it): the box, unless something of the panel's has it
  window.addEventListener("focus", () => {
    if (!document.activeElement || document.activeElement === document.body) focusBox();
  });
  // the screen tabs' keys -- ⌃T, ⌃W on a Mac (the desktop app's ⌘T, ⌘W are its menu's) -- the page's: the kit hands
  // them on (its own listener, before this one), and here nothing else takes them (a text box's ⌃T swaps two letters)
  window.addEventListener("keydown", (ev) => {
    if (!IS_MAC || !ev.ctrlKey || ev.metaKey || ev.altKey || ev.shiftKey || ev.isComposing) return;
    const k = String(ev.key).toLowerCase();
    if (k === "t" || k === "w") ev.preventDefault();
  });
}

void boot().catch((e: unknown) => {
  const app = document.getElementById("app");
  if (app) app.textContent = `The Launcher could not start: ${(e as Error).message || e}`;
  console.error(e);
});
