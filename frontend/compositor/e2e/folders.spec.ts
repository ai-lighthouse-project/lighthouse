// Folders in the list (the list's one tree, step 35: apps/sidebar/panel/src/list/list.ts "FOLDERS", the platform's
// tree.* calls): made, filled, nested, renamed, deleted -- a drop only files, an actor keeps its group wherever it goes;
// an actor's saved and closed lines in its folder; several actors moved at once; and in the rail, a folder's card with
// its buttons and its tree, drilling into a folder and out again, what it shows at the top of a box, and where an
// actor's bookmark sits however deep its folder.
import { appsTreeAs, withViews, type ListViews } from "./list-tree";
import { expect, homeRouted, homeStill, oneProcess, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { channelOf, fileIn, groupFolder, homeOf, newFolder, noFolders, treeOf, filedOf } from "./folder-tree";
import { listCalls } from "./list-calls";
import { treeCall } from "../../../lighthouse/testing/e2e/tree";
import { drag, folderLine, popupPage, side } from "./sidebar";
import type { Page } from "@playwright/test";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

/** What is in folder `id` in the list, under its line (open: its box; folded: those open in a pane). */
const kidsOf = (page: Page, id: number) =>
  side(page).locator(`#agents .folder-line[data-key="folder:${id}"] + .f-kids`);
/** The folders but the test group's own (folder-tree.ts's groupFolder). */
const othersOf = async (page: Page) => {
  const own = await groupFolder(page);
  return (await treeOf(page)).folders.filter((f) => f.id !== own);
};

test("keeps the folder demo's box became in its place, before one made since whatever its name; the top's rows above its folders", async ({
  page,
}) => {
  await open(page);
  const demo = await groupFolder(page);
  const claudeCh = await channelOf(page, "claude");
  // its kept place, the untie's (step 35: the group boxes' order as they were drawn)
  const nodes = ((await homeOf(page)) as { nodes?: { id: string; pos?: number }[] }).nodes ?? [];
  expect(nodes.find((n) => n.id === `folder:${demo}`)?.pos).toEqual(expect.any(Number));
  const aardvark = await newFolder(page, "Aardvark"); // by name before demo, but made since: no kept place
  try {
    await fileIn(page, GATHERER, [claudeCh], null); // at the list's top
    await expect(side(page).locator("#agents .folder-line .fname")).toHaveText([GATHERER, "Aardvark"]);
    const rows = () =>
      side(page)
        .locator("#agents")
        .evaluate((n) => [...n.children].map((c) => (c as HTMLElement).dataset.key || ""));
    // (the move filed, as the list draws it once its home has come: those names were drawn before it)
    await expect
      .poll(async () => {
        const k = await rows();
        const c = k.indexOf(`${GATHERER}/${claudeCh}`);
        return c >= 0 && c < k.indexOf(`folder:${demo}`);
      })
      .toBe(true);
    const keys = await rows();
    const at = (k: string) => keys.indexOf(k);
    expect(at(`${GATHERER}/${claudeCh}`)).toBeLessThan(at(`folder:${demo}`)); // the top's own rows above its folders
    expect(at(`folder:${demo}`)).toBeLessThan(at(`folder:${aardvark}`));
    // the rail's top as the list's: its tile above the folders
    await side(page).locator("#agents .lb-fold").click();
    const top = side(page).locator("#rail .r-top");
    const tile = top.locator(".r-actor", { hasText: CLAUDE });
    await expect(tile).toBeVisible();
    const [t, f] = [
      await tile.boundingBox(),
      await top.locator(".r-fhead, .r-fname", { hasText: GATHERER }).first().boundingBox(),
    ];
    expect(t!.y).toBeLessThan(f!.y);
    await side(page).locator("#list-btns .lb-fold").click(); // the list again
  } finally {
    await noFolders(page);
  }
});

test("keeps agents in folders: made from the Agents heading, filled by dragging, nested, renamed and deleted; on the head, at the list's top, its group kept", async ({
  page,
}) => {
  await open(page);
  const demo = await groupFolder(page);
  const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
  const row = (text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
  const line = (name: string) => folderLine(page, name);
  const box = side(page).locator("#agents .folder-box");
  try {
    await expect(side(page).locator("#agents .folder-line .fname")).toHaveText([GATHERER]); // the test group's own
    const agents = side(page).locator("#agents-part");
    const fold = agents.getByRole("button", { name: "Agents", exact: true });
    await fold.click();
    await expect(fold).toHaveAttribute("aria-expanded", "false");
    await agents.getByRole("button", { name: "New folder", exact: true }).click();
    await expect(fold).toHaveAttribute("aria-expanded", "true");
    await expect(box).toBeFocused();
    await box.fill("  Paper   revisions ");
    await box.press("Enter");
    await expect(line("Paper revisions")).toBeVisible();
    await expect(line("Paper revisions").locator(".count")).toHaveCount(0); // nothing in it: no counts
    await expect
      .poll(async () => (await othersOf(page)).map((f) => [f.name, f.parent]))
      .toEqual([["Paper revisions", null]]);
    const paper = (await othersOf(page))[0].id;
    await expect(kidsOf(page, paper).locator(".f-empty")).toBeVisible(); // made open, and empty
    await expect(side(page).locator("#agents .folder-line .fname")).toHaveText([GATHERER, "Paper revisions"]); // by name

    await drag(page, row(CLAUDE), line("Paper revisions"));
    const inPaper = kidsOf(page, paper).locator(".agent", { hasText: CLAUDE });
    await expect(inPaper).toBeVisible(); // listed in it
    await expect(inPaper).toHaveAttribute("data-key", `${GATHERER}/${claudeCh}`);
    await expect(line("Paper revisions").locator(".count")).toHaveText(["1"]); // its one actor idle, a grey dot
    await expect(line("Paper revisions").locator(".count.idle")).toHaveCount(1);
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: paper, [codexCh]: demo });
    const home = await homeOf(page);
    expect(home.gatherers.find((g) => g.name === GATHERER)!.agents.map((a) => a.channel)).toContain(claudeCh);
    expect(Object.keys(home.saved?.[GATHERER] || {})).toEqual([]); // put in a folder: not saved

    // its line's "⋯": a folder in it, renamed, deleted
    const more = async (name: string, item: string) => {
      await line(name).hover();
      await line(name).locator(".act.row-more").click();
      await popupPage(page).locator(".row-menu[role=menu]").getByRole("menuitem", { name: item }).click();
    };
    await more("Paper revisions", "New folder");
    await box.fill("Figures");
    await box.press("Enter");
    await expect(kidsOf(page, paper).locator(".folder-line", { hasText: "Figures" })).toBeVisible();
    await more("Paper revisions", "Rename");
    await box.fill("Drafts");
    await box.press("Enter");
    await expect(line("Drafts")).toBeVisible();
    await expect.poll(async () => (await othersOf(page)).map((f) => f.name).sort()).toEqual(["Drafts", "Figures"]);

    await drag(page, row(CLAUDE), line(GATHERER)); // onto the test group's folder: in it again
    await expect(kidsOf(page, paper).locator(".agent")).toHaveCount(0);
    await expect(kidsOf(page, demo).locator(".agent", { hasText: CLAUDE })).toBeVisible();
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: demo, [codexCh]: demo });

    await more("Drafts", "Delete"); // deleted: the folder in it moves up a level
    await expect(side(page).locator("#agents .folder-line .fname")).toHaveText([GATHERER, "Figures"]);
    await expect.poll(async () => (await othersOf(page)).map((f) => [f.name, f.parent])).toEqual([["Figures", null]]);
    const figures = (await othersOf(page))[0].id;
    await drag(page, row(CODEX), line("Figures"));
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: demo, [codexCh]: figures });

    // dropped on the list's head: at the list's top, in no folder, keeping its group
    await drag(page, row(CODEX), side(page).locator("#agents .aside-head"));
    await expect.poll(async () => await filedOf(page, [claudeCh, codexCh])).toEqual({ [claudeCh]: demo });
    await expect(kidsOf(page, figures).locator(".agent")).toHaveCount(0);
    const after = (await homeOf(page)).gatherers.find((g) => g.name === GATHERER)!;
    expect(after.agents.map((a) => a.channel)).toContain(codexCh);
  } finally {
    await noFolders(page);
  }
});

test("an action's answer, come late, does not undo a change the stream brought meanwhile", async ({ page }) => {
  // The page deletes a folder; its answer (the tree without it) comes after the stream brought a folder made since
  // (CI's Linux machine holds an answer ~40 ms): the folder stays. The stream sends a home only when it differs from the
  // last it sent, so an answer let undo it would have it gone till the next change.
  let release = () => {},
    answered = () => {};
  const held = new Promise<void>((r) => (release = r)),
    done = new Promise<void>((r) => (answered = r));
  // the list's delete (on its connection: routed before the page opens it) done by the server now -- the same call,
  // made as the page makes it -- its answer held back
  await listCalls(
    page,
    async (c) => {
      const answer = await treeCall(page, "tree.remove", { node: c.node });
      await held;
      setTimeout(answered, 0);
      return answer;
    },
    /^tree\.remove$/,
  );
  await open(page);
  const folder = (name: string) => folderLine(page, name);
  try {
    await newFolder(page, "Old");
    await expect(folder("Old")).toBeVisible();
    await folder("Old").hover();
    await folder("Old").locator(".act.row-more").click(); // its "⋯": Delete
    await popupPage(page).locator(".row-menu[role=menu]").getByRole("menuitem", { name: "Delete" }).click();
    await expect.poll(async () => (await othersOf(page)).length).toBe(0);
    await newFolder(page, "Later");
    await expect(folder("Later")).toBeVisible(); // the stream's home
    release();
    await done;
    await page.waitForTimeout(300); // the answer taken
    await expect(folder("Later")).toBeVisible();
  } finally {
    release();
    await page.unrouteAll({ behavior: "wait" });
    await noFolders(page);
  }
});

test("lists a closed saved agent in its folder's saved line, folded till opened", async ({ page }) => {
  // the tree as the server has it, with two folders more in the test group's folder -- Empty, and Paper holding the
  // Codex actor, closed and saved -- in the home and in the apps' lists read after it
  let codexCh = "";
  const shown = (had: ListViews): Partial<ListViews> => {
    const own = had.tree.folders.find((f) => f.name === GATHERER)?.id ?? null;
    return {
      tree: {
        folders: [
          ...had.tree.folders.filter((f) => f.id !== 7 && f.id !== 8),
          { id: 8, parent: own, name: "Empty", closed: null },
          { id: 7, parent: own, name: "Paper", closed: null },
        ],
        filed: codexCh ? { ...had.tree.filed, [codexCh]: 7 } : had.tree.filed,
      },
    };
  };
  await appsTreeAs(page, shown);
  await homeRouted(page, (home) => {
    const g = home.gatherers.find((x: { name: string }) => x.name === GATHERER);
    const codex = g.agents.find((a: { harness?: string }) => a.harness === "codex");
    codex.status = "closed";
    codexCh = codex.channel;
    home.saved = { [GATHERER]: { [codex.channel]: "2026-10-01T00:00:00Z" } };
    withViews(home, shown);
    return home;
  });
  await homeStill(page);
  await open(page);
  const lines = side(page).locator("#agents .folder-line");
  await expect(lines.locator(".fname")).toHaveText([GATHERER, "Empty", "Paper"]);
  await expect(folderLine(page, "Empty").locator(".count")).toHaveCount(0); // none open in either: no counts
  await expect(folderLine(page, "Paper").locator(".count")).toHaveCount(0);
  const codexRow = kidsOf(page, 7).locator(".agent", { hasText: CODEX });
  const isOpen = await codexRow.count(); // the first actor is shown, so in view under its folded folder
  await folderLine(page, "Paper").locator(".fname").click(); // opened (its name clicked): its saved line, folded
  const saved = kidsOf(page, 7).locator(".fold-line", { hasText: "saved" });
  await expect(saved).toHaveText("▸ 1 saved");
  await saved.click();
  await expect(codexRow).toBeVisible();
  await saved.click();
  await folderLine(page, "Paper").locator(".fname").click();
  await expect(codexRow).toHaveCount(isOpen);
});

test("moves several agents at once: Shift+click selects them, the bar under the list moves them", async ({ page }) => {
  await open(page);
  const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
  const row = (text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
  const bar = side(page).locator("#pick-bar");
  const menu = popupPage(page).locator(".row-menu[role=menu]");
  const batch = await newFolder(page, "Batch");
  try {
    await expect(folderLine(page, "Batch")).toBeVisible();
    await row(CLAUDE).click({ modifiers: ["Shift"] });
    await expect(row(CLAUDE)).toHaveClass(/picked/);
    await expect(bar).toBeHidden(); // one: only tinted, no check, no bar
    await expect(side(page).locator("#agents .agent .pick")).toHaveCount(0);
    await row(CODEX).click({ modifiers: ["Shift"] });
    await expect(bar).toBeVisible();
    await expect(bar.locator(".n")).toHaveText("2 selected");
    await expect(side(page).locator("#agents .agent .pick")).toHaveCount(2);
    await bar.locator(".pb", { hasText: "Move to…" }).click();
    // the list's top, every folder in its place -- demo's, given one by the untie (step 35), before Batch, made since:
    // by name after those with one -- a new one
    await expect(menu.locator("[role=menuitem] .nm")).toHaveText(["Top of the list", GATHERER, "Batch", "New folder…"]);
    await menu.getByRole("menuitem", { name: "Batch" }).click();
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: batch, [codexCh]: batch });
    await expect(bar).toBeHidden(); // moved: the selection cleared
    await expect(kidsOf(page, batch).locator(".agent")).toHaveCount(2); // in it, opened
    await row(CLAUDE).click({ modifiers: ["Shift"] });
    await row(CODEX).click({ modifiers: ["Shift"] });
    await expect(bar).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(bar).toBeHidden();
    await expect(side(page).locator("#agents .agent.picked")).toHaveCount(0);
    // moved to the list's top: in no folder, each keeping its group
    await row(CLAUDE).click({ modifiers: ["Shift"] });
    await row(CODEX).click({ modifiers: ["Shift"] });
    await bar.locator(".pb", { hasText: "Move to…" }).click();
    await menu.getByRole("menuitem", { name: "Top of the list" }).click();
    await expect.poll(async () => await filedOf(page, [claudeCh, codexCh])).toEqual({});
    const top = side(page).locator("#agents > .agent");
    await expect(top.filter({ hasText: CLAUDE })).toHaveAttribute("data-key", `${GATHERER}/${claudeCh}`);
    await expect(top.filter({ hasText: CODEX })).toHaveAttribute("data-key", `${GATHERER}/${codexCh}`);
  } finally {
    await noFolders(page);
  }
});

test("in the rail, a folder's card stays to be used: its buttons, and its agents to show", async ({ page }) => {
  await open(page);
  const ideas = await newFolder(page, "Ideas");
  try {
    const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
    await fileIn(page, GATHERER, [codexCh], ideas);
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const name = rail.locator(".r-fname, .r-fhead", { hasText: "Ideas" }); // an actor in it not closed: shown, open
    await expect(name).toBeVisible();
    await name.hover();
    const card = popupPage(page).locator("#actor-card.live");
    await expect(card).toBeVisible();
    await expect(card.locator(".c-acts .act.new, .c-acts .act.rename, .c-acts .act.delete")).toHaveCount(3);
    const box = (await card.boundingBox())!;
    await page.mouse.move(box.x + 20, box.y + 12, { steps: 6 }); // onto it: it stays
    await page.waitForTimeout(500);
    await expect(card).toBeVisible();
    await card.locator(".act.new").click(); // a folder in it, named in the card
    await card.locator(".c-box").fill("Drafts");
    await card.locator(".c-box").press("Enter");
    await expect
      .poll(async () => (await treeOf(page)).folders.map((f) => [f.name, f.parent]))
      .toContainEqual(["Drafts", ideas]);
    // its tree, its first level shown: Drafts a folder's row, opened in place, what is in it under it
    const drafts = (await treeOf(page)).folders.find((f) => f.name === "Drafts")!.id;
    await fileIn(page, GATHERER, [claudeCh], drafts);
    const draftsRow = card.locator("button.c-frow", { hasText: "Drafts" });
    await expect(draftsRow).toHaveAttribute("aria-expanded", "false");
    await expect(card.locator("button.c-row", { hasText: CLAUDE })).toHaveCount(0); // in Drafts: not shown, it folded
    await draftsRow.click();
    await expect(draftsRow).toHaveAttribute("aria-expanded", "true");
    await expect(card.locator("button.c-row", { hasText: CLAUDE })).toBeVisible();
    await card.locator("button.c-row", { hasText: CODEX }).click(); // shown, from the folder's card
    await expect(card).toBeHidden();
    await expect(rail.locator('.r-main[aria-current="true"] .r-name')).toContainText(CODEX);
  } finally {
    await noFolders(page);
  }
});

test("the rail shows only a folder on a double-click, Up and Root go out again, and its edge drags it wider", async ({
  page,
}) => {
  await open(page);
  const demo = await groupFolder(page);
  const ideas = await newFolder(page, "Ideas", demo);
  try {
    await fileIn(page, GATHERER, [await channelOf(page, "codex")], ideas);
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const up = rail.locator(".r-navb.up");
    await expect(rail.locator(".r-top")).toHaveCount(1); // the list's top: every folder's actors
    await expect(rail.locator(".r-actor .r-name", { hasText: CLAUDE })).toBeVisible();
    const ideasName = rail.locator(".r-fname, .r-fhead", { hasText: "Ideas" }); // an actor in it not closed: shown, open
    const demoName = rail.locator(":is(.r-fname, .r-fhead)", { hasText: GATHERER });
    await ideasName.dblclick();
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText("Ideas");
    await expect(rail.locator(".r-top")).toHaveCount(0);
    await expect(rail.locator(".r-actor .r-name")).toHaveCount(1); // only what is in it
    await expect(rail.locator(".r-actor .r-name")).toContainText(CODEX);
    await expect(up).toHaveAttribute("title", `Up: ${GATHERER}`);
    await up.click(); // up: the folder it is in, Ideas in it
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText(GATHERER);
    await expect(ideasName).toBeVisible();
    await expect(up).toHaveAttribute("title", "Up: the list's top");
    await up.click(); // up again: the list's top
    await expect(rail.locator(".r-here")).toHaveCount(0);
    await expect(rail.locator(".r-top")).toHaveCount(1);
    // the test group's folder, then a folder in it; Root from there: the list's top
    await demoName.dblclick();
    await ideasName.dblclick();
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText("Ideas");
    // its name a button, as a folder's in the tree: a click folds what is in it, another opens it again
    const heading = rail.locator(".r-here .r-hname");
    await expect(heading).toHaveCSS("cursor", "pointer");
    await expect(heading).toHaveAttribute("aria-expanded", "true");
    await heading.click();
    await expect(heading).toHaveAttribute("aria-expanded", "false");
    await heading.click();
    await expect(heading).toHaveAttribute("aria-expanded", "true");
    // the path over its name: a step for the folder it is in, a click there showing that folder
    await expect(rail.locator(".r-step")).toHaveCount(1);
    await expect(rail.locator(".r-step .nm")).toHaveText(GATHERER);
    await rail.locator(".r-step").click();
    await expect(rail.locator(".r-step")).toHaveCount(0);
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText(GATHERER);
    await expect(ideasName).toBeVisible();
    await rail.locator(".r-navb.root").click();
    await expect(rail.locator(".r-here")).toHaveCount(0);
    await expect(rail.locator(".r-top")).toHaveCount(1);
    // in the top bar, what every actor does: a dot and a number each, the open ones all counted; none over the rail
    const open = await rail.locator(".r-actor").count();
    const totals = await page.locator("#top-totals .count").allInnerTexts();
    await expect(rail.locator(".r-totals")).toHaveCount(0);
    expect(totals.reduce((n, k) => n + Number(k), 0)).toBeGreaterThanOrEqual(open - 1); // its gatherer agent left out
    // an idle actor has no dot
    await expect(rail.locator(".r-actor .rd.idle").first()).toBeHidden();
    // its right edge dragged: wider, kept; a double-click: as narrow as it was
    const grip = page.locator(".rail-grip");
    const at = (await grip.boundingBox())!;
    await page.mouse.move(at.x + at.width / 2, at.y + 300);
    await page.mouse.down();
    await page.mouse.move(at.x + 100, at.y + 300, { steps: 5 });
    await page.mouse.up();
    expect((await rail.boundingBox())!.width).toBeGreaterThan(150);
    await page.reload();
    // (no box while the reloaded page has not drawn the rail yet: 0 wide, polled again -- the poll doesn't retry a throw)
    await expect.poll(async () => (await rail.boundingBox())?.width ?? 0).toBeGreaterThan(150);
    await grip.dblclick();
    await expect.poll(async () => (await rail.boundingBox())!.width).toBeLessThan(80);
  } finally {
    await noFolders(page);
  }
});

test("the rail shows the folders with an agent not closed in them, opened, and the rest and the saved and closed lines, at the top of their box, once checked", async ({
  page,
}) => {
  const demo = await groupFolder(page);
  const [ideas] = [await newFolder(page, "Ideas", demo), await newFolder(page, "Later", demo)];
  try {
    await fileIn(page, GATHERER, [await channelOf(page, "codex")], ideas);
    // the home as the server has it, but the Codex actor (in Ideas, in the test group's folder) idle and the Claude Code
    // one (in that folder; Later in it, empty) closed -- the streams held back, so the server's own home does not
    // replace it
    await homeRouted(page, (home) => {
      const agents: { harness?: string; status?: string }[] = home.gatherers.find(
        (x: { name: string }) => x.name === GATHERER,
      ).agents;
      agents.find((a) => a.harness === "codex")!.status = "idle";
      agents.find((a) => a.harness === "claude")!.status = "closed";
      return home;
    });
    await homeStill(page);
    await open(page);
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const folder = (name: string) => rail.locator(".r-fname, .r-fhead", { hasText: name });
    const box = (what: string) => rail.locator(".r-check", { hasText: what });
    const check = async (what: string) => {
      await rail.locator(".r-show-hd").hover(); // its boxes open while it is hovered
      await box(what).click();
    };
    // its foot "Show…", its boxes folded till it is hovered
    await expect(rail.locator(".r-show-hd")).toHaveText("Show…");
    await expect(box("folders")).toBeHidden();
    await rail.locator(".r-show-hd").hover();
    await expect(box("folders")).toBeVisible();
    // at first: none checked; the test group's folder shown and open (an actor not closed in it, in Ideas); Ideas, an
    // idle actor in it, shown and open; Later, none in it, left out; no lines
    await expect(rail.locator(".r-show input")).toHaveCount(3);
    await expect(rail.locator(".r-show input:checked")).toHaveCount(0);
    await expect(rail.locator(".r-top > .r-fopen > .r-fhead", { hasText: GATHERER })).toBeVisible();
    await expect(rail.locator(".r-fhead", { hasText: "Ideas" })).toBeVisible();
    await expect(folder("Later")).toHaveCount(0);
    await expect(rail.locator(".r-fold")).toHaveCount(0);
    await rail.locator(".r-fhead", { hasText: "Ideas" }).click(); // folded by the reader, still shown
    await expect(rail.locator(".r-fname", { hasText: "Ideas" })).toBeVisible();
    await rail.locator(".r-fname", { hasText: "Ideas" }).click();
    // every folder: Later too; the closed line once "closed" is checked, at the top of its box, over the folders
    await check("folders");
    await expect(rail.locator(".r-fname", { hasText: "Later" })).toBeVisible();
    await expect(rail.locator(".r-fold")).toHaveCount(0);
    await check("closed");
    await expect(rail.locator(".r-fold")).toHaveText(["▸ 1 closed"]);
    const order = await rail
      .locator(".r-top > .r-fopen > .r-kids")
      .first()
      .evaluate((n) => [...n.children].map((c) => c.className.split(" ")[0]));
    expect(order.indexOf("r-fold"), order.join(" ")).toBeGreaterThanOrEqual(0);
    expect(order.indexOf("r-fold"), order.join(" ")).toBeLessThan(order.indexOf("r-fopen"));
    expect(order.indexOf("r-fold"), order.join(" ")).toBeLessThan(order.indexOf("r-ffold"));
    await check("closed");
    await expect(rail.locator(".r-fold")).toHaveCount(0);
    // kept in this browser
    await page.reload();
    await expect(box("folders").locator("input")).toBeChecked();
    await expect(box("closed").locator("input")).not.toBeChecked();
    // drilled into the test group's folder: the same boxes, the same rule
    await check("folders");
    await expect(folder("Later")).toHaveCount(0);
    await rail.locator(".r-top > .r-fopen > .r-fhead", { hasText: GATHERER }).dblclick();
    await expect(rail.locator(".r-here")).toHaveCount(1);
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText(GATHERER);
    await expect(folder("Later")).toHaveCount(0);
    await expect(rail.locator(".r-fold")).toHaveCount(0);
    await check("folders");
    await expect(folder("Later")).toBeVisible();
    await check("closed");
    await expect(rail.locator(".r-fold")).toHaveText(["▸ 1 closed"]);
  } finally {
    await noFolders(page);
  }
});

test("in the rail, an agent's bookmark sits as far from its avatar in a folder in a folder as at the list's top", async ({
  page,
}) => {
  const outer = await newFolder(page, "Outer");
  const inner = await newFolder(page, "Inner", outer);
  try {
    await fileIn(page, GATHERER, [await channelOf(page, "codex")], inner);
    await fileIn(page, GATHERER, [await channelOf(page, "claude")], null); // at the list's top
    // both actors idle, so Outer and Inner are shown open (the streams held back, so the server's home stays out)
    await homeRouted(page, (home) => {
      for (const a of home.gatherers.find((x: { name: string }) => x.name === GATHERER).agents) a.status = "idle";
      return home;
    });
    await homeStill(page);
    await open(page);
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    await expect(rail.locator(".r-fopen .r-fopen .r-actor", { hasText: CODEX })).toBeVisible();
    await expect(rail.locator(".r-top > .r-actor", { hasText: CLAUDE })).toBeVisible();
    // the tile, how far its bookmark is from its avatar, and whether its bookmark is over its × and both left of it
    const gap = (name: string) =>
      rail.locator(".r-actor", { hasText: name }).evaluate((t) => {
        const r = (s: string) => t.querySelector(s)!.getBoundingClientRect();
        const pic = r(".r-pic > .logo"),
          mark = r(".save-btn");
        return { tile: t.getBoundingClientRect().width, gap: pic.left - mark.right };
      });
    const top = await gap(CLAUDE),
      deep = await gap(CODEX);
    expect(deep.tile).toBeLessThan(top.tile); // the tile in Inner narrower...
    expect(Math.abs(deep.gap - top.gap)).toBeLessThan(0.5); // ...its bookmark as far from its avatar
    expect(deep.gap).toBeGreaterThanOrEqual(0); // and not over it
  } finally {
    await noFolders(page);
  }
});
