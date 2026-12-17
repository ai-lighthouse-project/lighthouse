// The theme's colours handed to the apps' panels (host.ts), which have no stylesheet of the platform's own: each one a
// panel is given (@lighthouse/tokens' PANEL_COLOURS), as the page has it now.
import { PANEL_COLOURS } from "@lighthouse/tokens";
import { avatarMode } from "../../core/page/avatar";

/** The platform's theme, as a panel (or a popup) is told it (`lighthouse.ui.theme`): its mode, and its colours. */
export interface AgTheme {
  mode: "light" | "dark";
  vars: Record<string, string>;
  /** an agent pane's (the system tier's ui.theme) and an app of Lighthouse's own's (the Monitor's): how an actor at work is
   * drawn, "acting" or "simple" */
  avatar?: string;
}
/** The theme as an agent pane and an app of Lighthouse's own are told it: with how an actor at work is drawn (the look's). */
export const paneTheme = (): AgTheme => ({ ...theme(), avatar: avatarMode });
export function theme(): AgTheme {
  const root = document.documentElement;
  const css = getComputedStyle(root);
  const picked = root.dataset.theme;
  const mode: AgTheme["mode"] =
    picked === "dark" || picked === "light"
      ? picked
      : matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light";
  return {
    mode,
    vars: Object.fromEntries(PANEL_COLOURS.map((v) => [v, css.getPropertyValue(v).trim()]).filter(([, x]) => x)),
  };
}
