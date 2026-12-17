// A GROUP'S APPS COME WITH THE HOME: the Sidebar's list (apps/sidebar/panel/src/list/apps.ts) and the page
// (features/layout/group-apps.ts) take each group's open instances, and the agents attached to each, from the home they
// follow (its `instances`, in the group `app_groups` names) -- home.watch sends them again only as they change -- and
// read a group's of the apps' host (apps.list of it: every app's manifest, the list's tree) only after an act of their
// own. So the home changing reads no group's apps, on any connection; and an app opened, renamed, put in a task and
// closed elsewhere (another page, an agent, the API) is in the list at once all the same.
import type { Page } from "@playwright/test";
import { expect, lighthouseHeld, test } from "./test";
import { CLAUDE, GATHERER, open } from "./home";
import { panelRouted } from "./panel-as";
import { popupPage, side } from "./sidebar";

type Args = Record<string, unknown>;
/** Every read of a group's apps from now on: the Sidebar's (its own connection) and the page's (its own, and its panes'). */
async function groupReads(page: Page): Promise<{ sidebar: Args[]; page: Args[] }> {
  const asked = { sidebar: [] as Args[], page: [] as Args[] };
  (await panelRouted(page, "sidebar")).takers.push((call, args) => {
    if (call === "apps.list" && args.group) asked.sidebar.push(args);
    return false; // (passed on)
  });
  await lighthouseHeld(page, (call, args) => {
    if (call === "apps.list" && args.group) asked.page.push(args);
    return false;
  });
  return asked;
}

test("an app opened, renamed, given an agent and closed elsewhere is in the list at once, no group's apps read for it", async ({
  page,
  request,
}) => {
  const asked = await groupReads(page);
  await open(page);
  const home = await (await request.get("/api/home")).json();
  const claude = home.gatherers
    .find((g: { name: string }) => g.name === GATHERER)
    .agents.find((a: { name?: string; harness: string }) => a.harness === "claude").channel as string;
  await expect(side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })).toHaveCount(1);
  await page.waitForTimeout(2500); // (past the 2 s a group's apps were read again in, as the list was drawn)
  const before = { sidebar: asked.sidebar.length, page: asked.page.length };

  const r = await request.post("/api/apps/open", {
    data: { app: "scribe", gatherer: GATHERER, folder: "/w/elsewhere" },
  });
  expect(r.ok()).toBe(true);
  const id = ((await r.json()) as { id: string }).id;
  const own = side(page).getByRole("button", { name: "Open Scribe", exact: true });
  await expect(own).toHaveCount(1); // opened: its row
  await request.post("/api/apps/rename", { data: { gatherer: GATHERER, instance: id, name: "Named elsewhere" } });
  await expect(async () => {
    await own.click({ button: "right" });
    const menu = popupPage(page).getByRole("menu");
    try {
      await expect(menu.getByRole("menuitem", { name: /^Named elsewhere/ })).toBeVisible({ timeout: 500 });
    } finally {
      // (closed if it is open: a menu that never opened has no item to press, and waiting for one would hold this
      // look to the test's end -- the next look opens it again)
      await menu
        .getByRole("menuitem")
        .first()
        .press("Escape", { timeout: 500 })
        .catch(() => undefined);
    }
  }).toPass();
  await request.post("/_test/attach", { data: { gatherer: GATHERER, instance: id, channel: claude } }); // (as an app puts its own)
  const task = side(page).locator("#agents .agent.task", { hasText: CLAUDE });
  await expect(task.locator(".t-face")).toHaveCount(1);
  await expect(task.locator(".app-face")).toHaveCount(0);
  await request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });
  await expect(side(page).locator("#agents .agent.task .app-face")).toHaveCount(0); // closed: gone
  await expect(side(page).locator("#agents .agent:not([data-of-app])", { hasText: "Named elsewhere" })).toHaveCount(0);

  expect(asked.sidebar.slice(before.sidebar)).toEqual([]); // (the home's, each time)
  expect(asked.page.slice(before.page)).toEqual([]);
});
