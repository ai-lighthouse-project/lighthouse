// The test home's actors and the page opened on them: Lighthouse's helpers, shipped (lighthouse/testing/e2e/home.ts).
import type { Page } from "@playwright/test";
import { expect } from "./test";

export * from "../../../lighthouse/testing/e2e/home";

/** The slots whose panels the page makes out of sight once it has started (features/layout/slots.ts's placeLater):
 * the overlay's (Manage groups, the Monitor), the corner's (Notifications) and a new tab's page (the Launcher). */
export const LATER_SLOTS = ["overlay", "corner", "new_tab"];

/** The panels the page makes out of sight once it has started loaded: each first party app's of LATER_SLOTS the
 * platform lists -- for a test that checks what holds once they have (focus-on-load.spec: the keyboard still where a
 * press put it as they loaded; the page starts their processes as it starts, so they take it from no frame:
 * features/layout/slots.ts, THE PROCESSES OF THE PLACES OUT OF SIGHT), or one that needs the page a moment past its
 * start (apps.spec's openNotepad: a row's hover card come). */
export async function settled(page: Page): Promise<void> {
  const listed = (await (await page.request.get("/api/apps")).json()) as {
    apps: { name: string; first_party: boolean; slot: string; panel: string | null }[];
  };
  for (const app of listed.apps)
    if (app.first_party && app.panel && LATER_SLOTS.includes(app.slot))
      await expect(
        page.locator(`.app-pane[data-app=${app.name}] iframe`).first().contentFrame().locator("body > *").first(),
      ).toBeAttached();
}
