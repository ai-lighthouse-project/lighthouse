// Moving actors in the folded rail (apps/sidebar/panel/src/list/RailTiles.tsx railActor, railDragged; apps/sidebar/panel/src/list/list.ts "DRAGGING"): an actor
// dragged onto a folder's name, the name the rail is drilled into or a step of the path over it is filed there, onto Up
// in the folder it is in, onto Root at the list's top (a drop only files: step 35); the folders the rail leaves out are shown while one is dragged; a folded one held over opens;
// Shift+click selects several, dragged together.
import type { Locator } from "@playwright/test";
import { expect, oneProcess, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { channelOf, fileIn, groupFolder, newFolder, noFolders, filedOf } from "./folder-tree";
import { withViews } from "./list-tree";
import { panelRouted } from "./panel-as";
import { drag, side, sidebarAs } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const centre = async (n: Locator) => {
  const b = (await n.boundingBox())!;
  return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
};

test("in the rail, an agent dragged onto a folder's name goes in it, onto another's name in that one", async ({
  page,
}) => {
  await open(page);
  const demo = await groupFolder(page);
  const later = await newFolder(page, "Later");
  try {
    const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const tile = (text: string) => rail.locator(".r-actor", { hasText: text });
    const folder = (name: string) => rail.locator(".r-fname, .r-fhead", { hasText: name });
    await expect(folder("Later")).toHaveCount(0); // nothing in it: left out, the foot's "folders" unchecked

    // pressed and moved: the folders it leaves out shown, what is dragged faded
    const a = await centre(tile(CLAUDE));
    await page.mouse.move(a.x, a.y);
    await page.mouse.down();
    await page.mouse.move(a.x + 3, a.y + 8, { steps: 4 });
    await expect(folder("Later")).toBeVisible();
    await expect(tile(CLAUDE)).toHaveClass(/dragging/);
    const b = await centre(folder("Later"));
    await page.mouse.move(b.x, b.y, { steps: 6 });
    await expect(folder("Later")).toHaveClass(/drop-on/);
    await page.mouse.up();
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: later, [codexCh]: demo });
    // in it now, shown open with it; nothing left faded or lit
    await expect(rail.locator(".r-fopen", { hasText: "Later" }).locator(".r-actor", { hasText: CLAUDE })).toBeVisible();
    await expect(rail.locator(".dragging, .drop-on")).toHaveCount(0);

    await drag(page, tile(CLAUDE), folder(GATHERER)); // onto the test group's folder's name: in it again
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: demo, [codexCh]: demo });
    await expect(folder("Later")).toHaveCount(0); // empty again: left out again

    // a drag let go of over nothing: the rail as it was, at once
    const c = await centre(tile(CLAUDE));
    await page.mouse.move(c.x, c.y);
    await page.mouse.down();
    await page.mouse.move(c.x + 3, c.y + 8, { steps: 4 });
    await expect(folder("Later")).toBeVisible();
    await page.mouse.move(c.x + 400, c.y, { steps: 6 });
    await page.mouse.up();
    await expect(folder("Later")).toHaveCount(0, { timeout: 1000 });
    expect(await filedOf(page, [claudeCh, codexCh])).toEqual({ [claudeCh]: demo, [codexCh]: demo });
  } finally {
    await noFolders(page);
  }
});

test("in the rail, a change of the home between a press and the drag it starts leaves the press where it was", async ({
  page,
}) => {
  // the home the Sidebar follows, once `moved`: the actor in another folder -- its tile drawn anew there, if the list is
  // drawn while the press is down. The home as read after the move: its `now` no earlier than the Sidebar's last read of
  // its apps' lists (`read`), whose tree it would leave for theirs if it were (seen.ts's takeTree); and so in the list's
  // tree those carry, read after it.
  const now = { moved: false, channel: "", to: 0, read: 0 };
  const moved = (home: Record<string, unknown>) => {
    if (!now.moved) return home;
    withViews(home, (had) => ({ tree: { ...had.tree, filed: { ...had.tree.filed, [now.channel]: now.to } } }));
    home.now = Math.max(Number(home.now) || 0, now.read);
    return home;
  };
  const routed = await sidebarAs(page, { home: moved });
  (await panelRouted(page, "sidebar")).replies.push((call, args, value) => {
    if (call !== "apps.list" || typeof args.group !== "string" || !args.group || !value || typeof value !== "object")
      return value;
    now.read = Math.max(now.read, Number((value as { now?: number }).now) || 0);
    return moved(structuredClone(value) as Record<string, unknown>);
  });
  await open(page);
  const demo = await groupFolder(page);
  const later = await newFolder(page, "Later");
  now.to = await newFolder(page, "Ideas");
  try {
    now.channel = await channelOf(page, "claude");
    const codexCh = await channelOf(page, "codex");
    await fileIn(page, GATHERER, [now.channel], later);
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const tile = (text: string) => rail.locator(".r-actor", { hasText: text });
    const inLater = rail.locator(".r-fopen", { hasText: "Later" }).locator(".r-actor", { hasText: CLAUDE });
    await expect(inLater).toBeVisible();
    const handed = routed.homes.length;

    // pressed in its folder; the home changes meanwhile (in another, for the Sidebar) -- then the press moved: dragged,
    // as pressed, onto the test group's folder's name (into it)
    const a = await centre(inLater);
    await page.mouse.move(a.x, a.y);
    await page.mouse.down();
    now.moved = true;
    routed.again();
    await expect.poll(() => routed.homes.length).toBeGreaterThan(handed);
    await page.waitForTimeout(300); // (taken by the Sidebar by now)
    await page.mouse.move(a.x + 3, a.y + 8, { steps: 4 });
    await expect(tile(CLAUDE)).toHaveClass(/dragging/);
    const g = await centre(rail.locator(".r-fname, .r-fhead", { hasText: GATHERER }));
    await page.mouse.move(g.x, g.y, { steps: 6 });
    await page.mouse.up();
    // out of its folder, into the test group's: the drag's
    await expect
      .poll(async () => await filedOf(page, [now.channel, codexCh]))
      .toEqual({ [now.channel]: demo, [codexCh]: demo });
    await expect(rail.locator(".dragging, .drop-on")).toHaveCount(0);
  } finally {
    await noFolders(page);
  }
});

test("in the rail, a folded folder held over opens; drilled in, an agent goes onto its name, up the path, Up or Root", async ({
  page,
}) => {
  await open(page);
  const demo = await groupFolder(page);
  const [ideas, later] = [await newFolder(page, "Ideas", demo), await newFolder(page, "Later", demo)];
  try {
    const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
    await fileIn(page, GATHERER, [codexCh], ideas);
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const tile = (text: string) => rail.locator(".r-actor", { hasText: text });
    await rail.locator(".r-fhead", { hasText: "Ideas" }).click(); // folded by the reader
    await expect(rail.locator(".r-fname", { hasText: "Ideas" })).toBeVisible();
    // held over it, it opens; dropped there, the actor in it
    await drag(page, tile(CLAUDE), rail.locator(".r-fname", { hasText: "Ideas" }), 900);
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [codexCh]: ideas, [claudeCh]: ideas });
    await expect(rail.locator(".r-fhead", { hasText: "Ideas" })).toBeVisible();

    // drilled into Ideas: onto the step of the path over its name for the folder it is in, in that folder
    await rail.locator(".r-fhead", { hasText: "Ideas" }).dblclick();
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText("Ideas");
    await expect(rail.locator(".r-step .nm")).toHaveText([GATHERER]);
    await drag(page, tile(CODEX), rail.locator(".r-step").first());
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: ideas, [codexCh]: demo });
    // drilled into that folder: from Ideas onto its name, in it too; then into Later, shown for the drag
    await rail.locator(".r-step").first().click();
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText(GATHERER);
    await drag(page, tile(CLAUDE), rail.locator(".r-here .r-hname"));
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: demo, [codexCh]: demo });
    await drag(page, tile(CODEX), rail.locator(".r-fname, .r-fhead", { hasText: "Later" }));
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: demo, [codexCh]: later });
    // Up: in the folder it is in (none above demo: the list's top); Root: at the list's top
    await drag(page, tile(CLAUDE), rail.locator(".r-navb.up"));
    await expect.poll(async () => await filedOf(page, [claudeCh, codexCh])).toEqual({ [codexCh]: later });
    await rail.locator(".r-fhead, .r-fname", { hasText: "Later" }).dblclick();
    await expect(rail.locator(".r-here .r-hname .nm")).toHaveText("Later");
    await drag(page, tile(CODEX), rail.locator(".r-navb.root"));
    await expect.poll(async () => await filedOf(page, [claudeCh, codexCh])).toEqual({});
  } finally {
    await noFolders(page);
  }
});

test("in the rail, Shift+click selects several agents, and one dragged moves them all", async ({ page }) => {
  await open(page);
  const later = await newFolder(page, "Later");
  try {
    const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
    await side(page).locator("#agents .lb-fold").click();
    const rail = side(page).locator("#rail");
    const tile = (text: string) => rail.locator(".r-actor", { hasText: text });
    await tile(CLAUDE).click({ modifiers: ["Shift"] });
    await expect(tile(CLAUDE)).toHaveClass(/picked/);
    await expect(rail.locator(".r-actor .pick")).toHaveCount(0); // one: tinted only
    await tile(CODEX).click({ modifiers: ["Shift"] });
    await expect(rail.locator(".r-actor.picked")).toHaveCount(2);
    await expect(rail.locator(".r-actor .pick")).toHaveCount(2); // two: a check on each
    await drag(page, tile(CODEX), rail.locator(".r-fname", { hasText: "Later" }));
    await expect
      .poll(async () => await filedOf(page, [claudeCh, codexCh]))
      .toEqual({ [claudeCh]: later, [codexCh]: later });
    await expect(rail.locator(".r-actor.picked")).toHaveCount(0); // moved: the selection cleared
  } finally {
    await noFolders(page);
  }
});
