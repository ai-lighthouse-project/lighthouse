import { useAppStartGroup } from "./app-home";
// Dragging between apps and the page (protocol 1.4: ui.drag, the `drop` handler; the interface's README, "Slots and
// dragging"): a panel drags something out -- the page drawing its label under the pointer, the press kept by the
// panel's frame -- onto another app's panel that takes drops (Dock: tests/first_party_apps/), which is handed it; onto the page, which takes an actor (shown) and nothing it does not know; and the page's own drag (an
// actor's row of the list) onto a panel. The test app is Beacon (tests/platform_apps/beacon/), on the platform's own
// platform (playwright.config.ts's "platform" projects).
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { CLAUDE, GATHERER, open } from "./home";
import { attachTo, expect, oneProcess, test } from "./test";
import { popupPage, side, openAppsMenu } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** App `label`'s panel opened from the list's "+" menu (the Sidebar's: its menu a popup), shown above the panes. */
async function openFromList(page: Page, label: string, name: string): Promise<{ pane: Locator; panel: FrameLocator }> {
  await openAppsMenu(page);
  await popupPage(page)
    .getByRole("menuitem")
    .filter({ has: popupPage(page).locator(".nm", { hasText: new RegExp(`^${label}$`) }) })
    .click();
  const pane = page.locator(`#top-row > .app-pane[data-app=${name}]:visible`);
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  return { pane, panel };
}
async function openBeacon(page: Page): Promise<{ pane: Locator; panel: FrameLocator }> {
  return openFromList(page, "Beacon", "beacon");
}
/** `chip` of a panel pressed and dragged to (x, y) of the page, let go there. */
async function dragOut(page: Page, chip: Locator, x: number, y: number) {
  const from = (await chip.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(x, y, { steps: 8 });
  await page.mouse.up();
}

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("a panel's note dragged onto another app's panel that takes drops: handed it; the label drawn meanwhile", async ({
  page,
}) => {
  await open(page);
  const { pane: beacon, panel } = await openBeacon(page);
  // Dock (a first party panel taking drops: no menu offers it) opened in the group, one task with Beacon -- Claude put
  // with both, as an app puts its own agent (attachTo: DESIGN.md step 44) -- the task shown, Dock's panel from its card
  const id = (p: string) => new URL(p).searchParams.get("instance") || "";
  const opened = await page.request.post("/api/apps/open", { data: { app: "dock", gatherer: GATHERER } });
  expect(opened.ok()).toBe(true);
  const dockId = ((await opened.json()) as { id: string }).id;
  const beaconId = id((await beacon.locator("iframe").getAttribute("src")) || "");
  await attachTo(page, GATHERER, beaconId, CLAUDE_CHANNEL);
  await attachTo(page, GATHERER, dockId, CLAUDE_CHANNEL);
  const task = side(page).locator("#agents .agent.task");
  await page.mouse.move(0, 0);
  await task.hover();
  await popupPage(page).locator("#actor-card.live .c-app-row", { hasText: "Dock" }).locator(".c-row").click();
  const dock = page.locator("#top-row > .app-pane[data-app=dock]:visible");
  await expect(dock.frameLocator("iframe").locator("body[data-ready='1']")).toHaveCount(1);
  const to = (await dock.boundingBox())!;
  const chip = panel.locator("#chip");
  const from = (await chip.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(to.x + to.width / 2, to.y + 200, { steps: 8 });
  await expect(page.locator(".drag-label")).toHaveText("A note from Beacon");
  await expect(dock).toHaveClass(/drop-here/);
  await page.mouse.up();
  await expect(page.locator(".drag-label")).toHaveCount(0);
  await expect(dock.frameLocator("iframe").locator("#dropped")).toHaveText("text: a note");
  await expect(panel.locator("#went")).toHaveText("on dock");
});

test("dragged onto the page: an agent shown, as a click on its row shows it; a note the page takes not", async ({
  page,
}) => {
  await open(page);
  const { panel } = await openBeacon(page);
  // (the page's own: the top bar, where no panel is -- the list is the Sidebar's, a panel taking drops of its own)
  const bar = (await page.locator(".lay-tabs:visible").boundingBox())!;
  const [x, y] = [bar.x + bar.width - 40, bar.y + bar.height / 2];
  await dragOut(page, panel.locator("#chip"), x, y);
  await expect(panel.locator("#went")).toHaveText("nowhere");
  const channel = (await panel.locator("#actor-chip").getAttribute("data-channel"))!;
  await expect(panel.locator("#actor-chip")).toHaveAttribute("data-agent", channel); // (1.25: ui.actors names it both ways)
  await dragOut(page, panel.locator("#actor-chip"), x, y); // (named `agent` alone: taken as `channel` was)
  await expect(side(page).locator(`#agents .agent[data-current=true][data-card$="${channel}"]`)).toHaveCount(1); // shown
});

test("an agent's row dragged from the list onto a panel that takes drops: the panel is handed the agent", async ({
  page,
}) => {
  await open(page);
  const { pane, panel } = await openBeacon(page);
  const row = side(page).locator("#agents .agent:not([data-of-app])").filter({ hasText: CLAUDE }).first();
  const a = (await row.boundingBox())!,
    b = (await pane.boundingBox())!;
  await page.mouse.move(a.x + 40, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(a.x + 60, a.y + a.height / 2 + 10, { steps: 4 });
  await page.mouse.move(b.x + 60, b.y + 120, { steps: 10 });
  await expect(pane).toHaveClass(/drop-here/);
  await page.mouse.up();
  await expect(panel.locator("#log li").last()).toHaveText(
    new RegExp(`^dropped actor: ${CLAUDE_CHANNEL} = ${CLAUDE_CHANNEL} at \\d+,\\d+$`), // (handed both ways, 1.25)
  );
});
