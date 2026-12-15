// The Launcher (apps/launcher: a new tab's page, the screen's new_tab slot) as the browser tests drive it: its frame in
// the work area's box for a tab showing nothing, and its own connection to Lighthouse routed through the test
// (panel-as.ts: the home it follows changed on its way, the calls the test names answered here).
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { panelRouted, type PanelRouted } from "./panel-as";

type Args = Record<string, unknown>;
type Home = Record<string, unknown>;

/** The box for a tab showing nothing, showing the Launcher's frame. */
export const newTabBox = (page: Page): Locator =>
  page.locator(".work > .lay-empty.slotted:not([hidden]) > .app-pane[data-app=launcher]:not([hidden])");
/** The Launcher's page, in its frame. */
export const launcher = (page: Page): FrameLocator => newTabBox(page).frameLocator("iframe.app-frame");

export type LauncherRouted = PanelRouted;

/** The Launcher's connection routed (set before the page opens): the home it follows passed through `home`, the calls
 * named in `answers` answered by them -- fn(args) -> the value; thrown (a Refusal: by its kind), refused. */
export const launcherAs = async (
  page: Page,
  opts: { home?: (home: Home) => Home; answers?: Record<string, (args: Args) => unknown> },
): Promise<LauncherRouted> => {
  const routed = await panelRouted(page, "launcher");
  Object.assign(routed.answers, opts.answers || {});
  if (opts.home) {
    const home = opts.home;
    routed.replies.push((call, _args, value) => (call === "home.launch_options" ? home(value as Home) : value));
  }
  return routed;
};
