// COORDINATOR AGENTS OVER FOLDERS (coordinators.py; features/layout/panes.js's crewButton and openCoordinator,
// apps/sidebar/panel/src/list/model.ts's crewRow and boxRows): none until the reader starts one -- over a folder from its
// "+" menu's "Coordinator agent" line, and over the list root from the Agents section's "+" menu. An open coordinator
// has a gold mark and appears at the top of its folder or the list root. Folding the folder it
// is drawn in folds it away with the rest (under a folded folder it stays only while open in a pane, as the folder's
// actors do); closed, in its box's closed line, the "+" line then opening that one, never a second; its row's bookmark,
// its x, and a "+" offering apps alone.
import { appsTreeAs, filedAlso, withViews, type ListViews } from "./list-tree";
import type { Locator, Page } from "@playwright/test";
import { expect, homeRouted, homeStill, Refusal, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { groupFolder } from "./folder-tree";
import { folderLine as namedLine, popupPage, side, sidebarAs, sideMenu } from "./sidebar";

type Agent = { channel: string; harness?: string; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };
const EDITOR = 7;
const OVER_ALL = "c0000000-0000-4000-8000-0000000000a1";
const crewOf = (a: Agent, over: string) =>
  Object.assign(a, { role: "coordinator", over, avatar: "animal/koala", last_user_message: null, name: null });

// The server's home, merged, with Claude Code in the folder Editor, in demo's folder (the Codex actor in demo's folder
// itself) -- and, as asked, the Codex actor the coordinator agent over Editor (or over demo itself; closed), one over everything
// in its group of one (filed nowhere: at the list's top), the start group demo's
async function withEditor(
  page: Page,
  crews: { folder?: boolean; group?: boolean; closed?: boolean; all?: boolean; start?: string },
) {
  let claude = "";
  const own = await groupFolder(page);
  const editor = (had: ListViews) =>
    filedAlso(had, [{ id: EDITOR, parent: own, name: "Editor", closed: null }], { [claude]: EDITOR });
  await appsTreeAs(page, editor); // (the faked tree, in the home and in the apps' lists read after it)
  await homeRouted(page, (home) => {
    const demo = home.gatherers.find((x: Group) => x.name === GATHERER) as Group;
    const codex = demo.agents.find((a) => a.harness === "codex")!;
    claude = demo.agents.find((a) => a.harness === "claude")!.channel;
    withViews(home, editor);
    if (crews.folder) crewOf(codex, `folder:${EDITOR}`);
    if (crews.group) crewOf(codex, `folder:${own}`);
    if (crews.closed) codex.status = "closed";
    if (crews.all) {
      const lone: Group = {
        ...demo,
        name: `self:${OVER_ALL}`,
        alone: true,
        agents: [crewOf({ ...codex, channel: OVER_ALL, session: null }, "all")],
      };
      delete lone.became; // (demo's own folder: not its)
      home.gatherers.push(lone);
    }
    if (crews.start) home.start_group = crews.start;
    home.merged = true;
    home.harnesses = ["claude", "codex"]; // harnesses a coordinator agent can start on, as on a machine that has them
    for (const h of home.harnesses) home.harness_info[h] = { ...home.harness_info[h], runs: true };
    return home;
  });
  await homeStill(page);
}

const folderLine = (page: Page) => namedLine(page, "Editor");
const demoLine = (page: Page) => namedLine(page, GATHERER);
/** What a folder's line has under it: its box, open; folded, its actors open in a pane (`.peek`). */
const kidsOf = (line: Locator) => line.locator("xpath=following-sibling::*[1][contains(@class,'f-kids')]");
const crews = (page: Page) => side(page).locator("#agents .agent.coordinator");

test("a folder's coordinator agent is listed at the top of its folder, no face on its line, folding away with it", async ({
  page,
}) => {
  await withEditor(page, { folder: true });
  await open(page); // (the Codex actor, its coordinator agent, shown in the pane)
  await expect(folderLine(page).locator(".fbtn")).toHaveAttribute("aria-expanded", "false");
  await expect(folderLine(page).locator(".act.crew")).toHaveCount(0); // no face on the line, nor a start in its buttons
  const peek = kidsOf(folderLine(page)).locator(".agent");
  await expect(kidsOf(folderLine(page))).toHaveClass(/\bpeek\b/);
  await expect(peek).toHaveCount(1); // the folder folded: its coordinator agent in view only as it is in a pane
  await expect(peek).toHaveClass(/coordinator/);
  await expect(side(page).locator("#agents .folder-line .act.crew")).toHaveCount(0); // (a folder's: in its "+" menu)
  await folderLine(page).locator(".fbtn").click();
  const kids = kidsOf(folderLine(page));
  const first = kids.locator(".agent").first();
  await expect(first).toHaveClass(/coordinator/); // first in its folder
  const hexagon = /\/avatars\/animal\/koala\.svg\?frame=hexagon$/; // its own avatar, in a hexagon
  await expect(first.locator(".avatar img")).toHaveAttribute("src", hexagon);
  await expect(first.locator(".save-btn")).toHaveCount(1); // its bookmark, as any actor's (nothing hides it)
  await expect(crews(page)).toHaveCount(1); // not in demo's folder, where it is filed, as well
  // another actor shown in the pane instead, then the folder folded: the coordinator agent folds away with the rest
  await kids.locator(".agent", { hasText: CLAUDE }).click();
  await folderLine(page).locator(".fbtn").click();
  await expect(folderLine(page).locator(".fbtn")).toHaveAttribute("aria-expanded", "false");
  await expect(peek).toHaveCount(1);
  await expect(peek).toContainText(CLAUDE); // the actor in the pane, in view
  await expect(crews(page)).toHaveCount(0);
});

// a "+" menu's items, by the words on each
const plusItems = (page: Page) => sideMenu(page).locator("[role=menuitem] .nm");
const crewLine = (page: Page) =>
  sideMenu(page)
    .getByRole("menuitem")
    .filter({ has: popupPage(page).locator(".nm", { hasText: /^Coordinator agent$/ }) });
// the agents.coordinator calls asked of the platform, kept (refused: none started in these tests)
async function coordinatorsAsked(page: Page): Promise<Record<string, unknown>[]> {
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    answers: {
      "agents.coordinator": (body) => {
        asked.push(body);
        throw new Refusal("invalid", "not in this test");
      },
    },
  });
  return asked;
}

test('a folder with none starts one over itself from its "+" menu, on the harness picked on its line', async ({
  page,
}) => {
  await withEditor(page, {});
  const asked = await coordinatorsAsked(page);
  await open(page);
  await expect(crews(page)).toHaveCount(0);
  await folderLine(page).hover();
  await expect(folderLine(page).locator(".act.crew")).toHaveCount(0); // no owl among its buttons
  await folderLine(page).locator("button.new-actor").click();
  await expect(plusItems(page).first()).toHaveText("Agent");
  await expect(plusItems(page).nth(1)).toHaveText("Coordinator agent"); // after the new agent's line
  const line = sideMenu(page).getByRole("group", { name: "Coordinator agent" });
  // its harness its line's one choice, a click from its drop-down; it runs here: no Where to pick
  const harness = line.getByRole("button", { name: /^Coordinator agent's harness: / });
  await harness.click();
  await expect(line.locator(".al-opt .nm")).toHaveText(["Claude Code", "Codex"]);
  await expect(line.getByRole("button", { name: /^Where: / })).toHaveCount(0);
  await line.getByRole("radio", { name: "Codex" }).click();
  await line.getByRole("menuitem").click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toMatchObject({ over: `folder:${EDITOR}`, harness: "codex" });
});

test("a folder with a group setting offers one coordinator for the folder", async ({ page }) => {
  await withEditor(page, {});
  const asked = await coordinatorsAsked(page);
  await open(page);
  await demoLine(page).hover(); // (demo's folder: what starts in it goes into demo, its own setting)
  await demoLine(page).locator("button.new-actor").click();
  await expect(plusItems(page).filter({ hasText: /^Coordinator agent/ })).toHaveCount(1);
  await crewLine(page).click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toMatchObject({ over: `folder:${await groupFolder(page)}` });
});

test('the list head\'s "+" starts one over everything from its menu, after an agent on its own; with one open, none', async ({
  page,
}) => {
  await withEditor(page, {}); // (the start group the test home's, "default": none of its groups)
  const asked = await coordinatorsAsked(page);
  await open(page);
  const plus = side(page).getByRole("button", { name: "New agent", exact: true });
  await expect(side(page).locator("#agents .aside-head .act.crew")).toHaveCount(0); // no owl of its own in the head
  await plus.click();
  await expect(plusItems(page).nth(0)).toHaveText("Agent"); // as a folder's "+" (then the apps)
  await expect(plusItems(page).nth(1)).toHaveText("Coordinator agent");
  const line = sideMenu(page).getByRole("group", { name: "Coordinator agent" });
  await line.getByRole("button", { name: /^Coordinator agent's harness: / }).click();
  await line.getByRole("radio", { name: "Codex" }).click();
  await line.getByRole("menuitem").click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toMatchObject({ over: "all", harness: "codex" });
});

test('with a start group, the list head\'s "+" still offers only its root coordinator', async ({ page }) => {
  await withEditor(page, { start: GATHERER });
  const asked = await coordinatorsAsked(page);
  await open(page);
  await side(page).getByRole("button", { name: "New agent", exact: true }).click();
  await expect(sideMenu(page).locator(".hd")).toContainText(`New agent in ${GATHERER}`);
  await expect(plusItems(page).nth(0)).toHaveText("Agent");
  await expect(plusItems(page).nth(1)).toHaveText("Coordinator agent");
  await expect(plusItems(page).filter({ hasText: /^Coordinator agent/ })).toHaveCount(1);
  await crewLine(page).click();
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toMatchObject({ over: "all" });
});

test('with one over everything open, the list head\'s "+" offers an agent on its own alone', async ({ page }) => {
  await withEditor(page, { all: true });
  await open(page);
  await side(page).getByRole("button", { name: "New agent", exact: true }).click();
  await expect(plusItems(page).first()).toHaveText("Agent");
  await expect(plusItems(page).filter({ hasText: /^Coordinator agent/ })).toHaveCount(0); // its row: the list's top
});

test("closed, a folder's coordinator agent is in its box's closed line, its \"+\" line opening it again, never a second", async ({
  page,
}) => {
  await withEditor(page, { group: true, closed: true });
  const asked = await coordinatorsAsked(page);
  await open(page);
  const demo = kidsOf(demoLine(page));
  await expect(demo.locator(".agent.coordinator[data-group='Open']")).toHaveCount(0); // not at the top of its box
  const fold = demo.locator(".fold-line", { hasText: /closed/ });
  await fold.click();
  const shut = side(page).locator("#agents .agent.coordinator");
  await expect(shut).toHaveAttribute("data-group", "Closed"); // in the closed line, its gold mark kept
  await expect(shut.locator(".save-btn")).toHaveCount(1); // its bookmark, as any actor's
  await folderLine(page).locator(".fbtn").click(); // Editor opened, and its actor shown instead
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await demoLine(page).hover(); // demo's folder, what starts in it demo's: its "+" names demo's coordinator agent
  await demoLine(page).locator("button.new-actor").click();
  const line = crewLine(page);
  await expect(line).toContainText("closed · opens it");
  await line.click();
  await expect(shut).toHaveAttribute("data-current", "true"); // that one shown, as a click on its row shows it
  expect(asked).toEqual([]); // none started
});

test('an open coordinator agent\'s row: its bookmark, no "+"', async ({ page }) => {
  await withEditor(page, { group: true });
  await open(page);
  const row = crews(page);
  await row.hover();
  await expect(row.locator(".save-btn")).toHaveCount(1);
  await expect(row.locator(".regroup-btn")).toHaveCount(0); // (no row has one: an agent's group is its Details', step 35)
  await expect(row.locator(".task-add")).toHaveCount(0); // (no row has one: DESIGN.md step 44, nothing added to a task)
});

test("one over everything is listed first at the list's top, not as an agent on its own", async ({ page }) => {
  await withEditor(page, { all: true });
  await open(page);
  const first = side(page).locator("#agents > #agents-part + *"); // the first node under "Agents" (44.8)
  await expect(first).toHaveClass(/\bcoordinator\b/);
  await expect(first).toHaveAttribute("data-key", `self:${OVER_ALL}/${OVER_ALL}`);
  await expect(first.locator(".row-group")).toHaveCount(0); // it says what it coordinates, not "On its own"
  await expect(side(page).locator("#agents .aside-head .act.crew")).toHaveCount(0); // no owl in the head: it has one
  await expect(side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX })).toBeVisible(); // the group's own actors as ever
});

test("a folder coordinator is listed at the top of its folder, no face on its line, and folds away with that folder", async ({
  page,
}) => {
  await withEditor(page, { group: true });
  await open(page);
  await expect(demoLine(page).locator(".act.crew")).toHaveCount(0); // it has one: no owl on its folder's line
  const first = kidsOf(demoLine(page)).locator(".agent").first(); // demo's folder, where it is filed
  await expect(first).toHaveClass(/coordinator/);
  await folderLine(page).locator(".fbtn").click(); // Editor opened, and its actor shown in the pane instead
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await demoLine(page).locator(".fbtn").click(); // its folder folded
  await expect(demoLine(page).locator(".fbtn")).toHaveAttribute("aria-expanded", "false");
  await expect(crews(page)).toHaveCount(0); // folded away, as the rest of the folder
  const peek = kidsOf(demoLine(page)).locator(".agent");
  await expect(peek).toHaveCount(1); // but the actor in the pane
  await expect(peek).toContainText(CLAUDE);
  await expect(demoLine(page).locator(".act.crew")).toHaveCount(0); // nor a face on its line in its place
});
