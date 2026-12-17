// What the specs of apps' panels share: an app's panel opened in the test group and shown from the
// App Dock, its routes asked as the panel asks them, the kit's colours checked loaded, and the page's theme picked.
import type { FrameLocator, Page } from "./pw";
import { expect } from "./test";
import { GATHERER } from "./home";
import {
  sidebar,
  sidebarMenu,
  sidebarPopup,
  sidebarPopupPage,
} from "./sidebar";

/** An app set to open with no agent of its own (the Apps page's "Opens" choice), as it opens where no harness can give
 * an agent its tools (CI's): its menu entry opens it at once, not a box starting an agent with it. Before the page
 * loads, which reads the apps then; `on` false: as it was. */
export async function alone(page: Page, name: string, on = true) {
  expect(
    (
      await page.request.post("/api/apps/settings", {
        data: { app: name, agent: !on },
      })
    ).ok(),
  ).toBe(true);
}

/** An app's panel opened in the test group, and shown as the reader shows an app that is open: the app opened for
 * the group (POST /api/apps/open, as an agent's `open` opens one), then its mark in the list's App Dock pressed -- one
 * entry an app, which shows its window in view, else its first; another of its windows is picked from the entry's
 * menu (a right click), which names each by the app's label ("Notes", or "Notes (2)" where several have one name), so
 * each in turn, the last first, until the one opened is shown -> the panel, and its instance's id. (Until the Dock, the "+" menu of the
 * test group's folder listed the apps: a folder's "+" starts agents alone now, and the Apps heading's "New app" starts
 * an app on its own -- a group of its own -- where the home has no start group, as the test home has none.) */
export async function openApp(page: Page, label: string, name: string) {
  const opened = await page.request.post("/api/apps/open", {
    data: { app: name, gatherer: GATHERER, folder: null },
  });
  expect(opened.ok(), await opened.text()).toBe(true);
  const instance = String(((await opened.json()) as { id: string }).id);
  // (its instance's id whole, as its frame's address has it: followed by the next parameter, or ending the address --
  // never the start of a longer id)
  const pane = `#top-row > .app-pane[data-app=${name}] > iframe`;
  const frame = page.locator(
    `${pane}[src*="instance=${instance}&"], ${pane}[src$="instance=${instance}"]`,
  );
  const dock = sidebar(page).locator(
    `.app-dock .dock-entry[data-dock-app="${name}"] button.dock-app`,
  );
  await expect(dock).toBeVisible();
  // (in view, not only there: a window's frame is kept, hidden, while another tab is the one shown)
  const shown = () =>
    expect(frame)
      .toBeVisible({ timeout: 2_000 })
      .then(
        () => true,
        () => false,
      );
  const windows = sidebarMenu(page)
    .getByRole("menuitem")
    .filter({
      has: sidebarPopupPage(page).locator(".nm", {
        hasText: new RegExp(
          `^${label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}( \\(\\d+\\))?$`,
        ),
      }),
    });
  // (the one just opened is the last the menu lists: from its end, so a home many tests left windows in costs one look)
  for (let back = 1; !(await frame.isVisible()); back++) {
    await dock.click({ button: "right" });
    await expect(windows.first()).toBeVisible();
    const n = await windows.count();
    expect(
      back,
      `${label} ${instance} among the Dock's windows`,
    ).toBeLessThanOrEqual(n);
    await windows.nth(n - back).click();
    await shown();
  }
  await expect(frame).toBeVisible();
  // The pointer taken off the list and onto the panel, by way of the list's own heading. Left where the Dock's menu
  // was pressed it rests on a row of the list, whose hover card opens beside it -- over the panel's left edge, where
  // it takes a press meant for the panel -- and a pointer that jumps straight from there into the panel's frame is
  // never seen leaving the row (Linux's WebKit: the card stayed). So it is put on the heading first, where no row is
  // under it, then moved across to the panel. Then the list's popups gone: the menu, and any card on its way.
  await sidebar(page)
    .getByRole("heading", { name: "Apps", exact: true })
    .hover();
  const box = await frame.boundingBox();
  if (box)
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, {
      steps: 6,
    });
  await expect(sidebarPopup(page)).toHaveCount(0);
  return { panel: frame.contentFrame(), instance };
}

/** A route of the app's backend asked as its panel asks it (the panel kit's lighthouse.request: on the app's own origin, with its
 * gatherer and instance): its JSON. */
export async function appPost(
  panel: FrameLocator,
  instance: string,
  path: string,
  body: object = {},
) {
  const q = new URLSearchParams({ gatherer: GATHERER, instance }).toString();
  return panel.locator("body").evaluate(
    async (_, [path, q, body]) => {
      const r = await fetch(`/api/${path}?${q}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      return r.json();
    },
    [path, q, body] as const,
  );
}

/** The kit's colours (kit.css: frontend/packages/kit/build.mjs) loaded in the panel, from /_lighthouse/kit.css: its first
 * stylesheet, with its rules. */
export async function kitLoaded(panel: FrameLocator) {
  const sheet = panel.locator('link[rel=stylesheet][href="/_lighthouse/kit.css"]');
  await expect(sheet).toHaveCount(1);
  await expect
    .poll(() =>
      sheet.evaluate((n) => (n as HTMLLinkElement).sheet?.cssRules.length || 0),
    )
    .toBeGreaterThan(1);
}

/** The page's theme ("light", "dark" or "system") picked as the user picks it: in Settings (Lighthouse's own app,
 * apps/settings), opened from the logo's menu -- then its panel closed, and the tab shown before shown again. */
export async function pickTheme(page: Page, theme: string) {
  const tabs = page.locator(".lay-tabs:visible .lay-tab");
  const was = await tabs.evaluateAll((ts) =>
    ts.findIndex((t) => t.getAttribute("aria-selected") === "true"),
  );
  await page.locator("#about-btn").click();
  await page.locator("#open-settings").click();
  const pane = page.locator(".app-pane[data-app=settings]"); // (in its tab: a page of the platform's)
  const pick = pane
    .frameLocator("iframe")
    .locator(`[data-theme-pick="${theme}"]`);
  await pick.click();
  await expect(pick).toHaveAttribute("aria-pressed", "true");
  await pane.locator(".app-x").click();
  await expect(pane).toBeHidden(); // (its tab closed: its frame kept, hidden, for its next open)
  if (was >= 0 && (await tabs.count()) > was) await tabs.nth(was).click();
}
