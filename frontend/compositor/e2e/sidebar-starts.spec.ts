import { useAppStartGroup } from "./app-home";
// The Sidebar's start pieces (step 11: the list the Sidebar's where the page asks, `?sidebar`): a folder's "+" -- the
// test group's own folder's (step 35: what its box became) or one in it -- its menu a popup of the Sidebar's, "Agent" starting one there, two drop-downs on its line picking its harness
// (the home's default first) and its machine (This Mac first; step 25), and a folder's "⋯" opening apps
// -- the hover card's "+ actor" (its drop-down and its box hung where the card was), the list head's "+" for an actor on
// its own, and the list's form for a new actor where no directory is known. What starts is shown as a click on its row
// shows it, its message box given the keys, and where it started kept as the page's start pick, which the next new tab
// starts from (on the home's default harness).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { groupFolder, newFolder, noFolders, treeOf } from "./folder-tree";
import { CLAUDE, GATHERER } from "./home";
import { popupPage } from "./sidebar";
import { launcher, launcherAs } from "./launcher";
import {
  openAppsMenu,
  openSidebar,
  side,
  sideBox,
  sideCard,
  sideMenu,
  sidePopup,
  sideRows,
  sidebarAs,
  sidebarHeld,
  SIDE,
  folderLine,
} from "./sidebar";
import {
  CLAUDE_CHANNEL,
  hungAlike,
  machine,
  menuItem,
  moreOf,
  options,
  pick,
  settled,
  startable,
  startWith,
  type Group,
} from "./sidebar-starts-kit";
import { appOrigin, chat, expect, homeAs, oneProcess, panelMenu, PASS, Refusal, test } from "./test";

oneProcess(); // (Esc in a popup of the Sidebar's, which closes it: e2e/test.ts)

test("a folder's + in the Sidebar: its Agent starts one there on the default harness -- filed in it, shown, its box given the keys, where it started the next new tab's", async ({
  page,
  browserName,
}) => {
  // the page's home with Claude's session one that can be messaged here (the actor "started" is it: shown, its box
  // given the keys); the Sidebar's and the Launcher's with both harnesses running, its actors in /work/demo
  const homes = await homeAs(page, (home) => {
    for (const g of home.gatherers as Group[])
      for (const a of g.agents)
        if (a.channel === CLAUDE_CHANNEL)
          Object.assign(a, {
            session: { ...((a.session as object) || {}), session_id: CLAUDE_CHANNEL },
            chattable: true,
          });
    return home;
  });
  const asked: Record<string, unknown>[] = [];
  const filed: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo"),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        return { session_id: CLAUDE_CHANNEL, gatherer: GATHERER };
      },
      "tree.move": (a) => {
        filed.push(a);
        return PASS;
      },
    },
  });
  await launcherAs(page, { home: startable("/work/demo") });
  const held = await sidebarHeld(page, ["layout.set_start", "layout.show"]);
  const ideas = await newFolder(page, "Ideas", await groupFolder(page)); // (in demo's folder: what starts in it, demo's)
  try {
    await openSidebar(page);
    await expect.poll(() => homes.sent()).toBe(true);
    homes.again();
    await sideRows(page).filter({ hasText: CLAUDE }).click(); // (Claude shown, its box one to write in; the keys then
    await expect(chat(page).locator("#composer-text")).toBeEnabled(); // the "+"'s and its menu's)
    const line = side(page).locator("#agents .folder-line", { hasText: "Ideas" });
    await line.hover();
    await line.locator("button.new-actor").click();
    await expect(sideMenu(page).locator(".hd")).toContainText("New agent in Ideas"); // (its directory under it)
    const frame = (await page.locator(SIDE).boundingBox())!;
    const menu = (await sidePopup(page).boundingBox())!;
    expect(menu.x + menu.width).toBeGreaterThan(frame.x + frame.width); // past the column's edge: a popup, not cut off
    const entries = sideMenu(page).locator("[role=menuitem] .nm");
    await expect(entries.first()).toHaveText("Agent");
    await expect(entries.filter({ hasNotText: /^(Agent|Coordinator agent.*)$/ })).toHaveCount(0);
    // on its line, its harness (the default picked) -- no line of its own for it; (34b) where it runs in its "…" form,
    // and no row there with this Lighthouse alone to run on
    await expect(pick(page, "Harness")).toHaveValue("claude");
    await expect(options(page, "Harness")).toHaveText(["Claude Code", "Codex"]);
    await moreOf(page).click();
    await expect(startWith(page).getByRole("combobox")).toHaveText([/./]); // (its Group alone)
    await expect(pick(page, "Runs on")).toHaveCount(0);
    await expect(pick(page, "Its commands on")).toHaveCount(0);
    await expect(menuItem(page, "on Codex")).toHaveCount(0);
    // its face: the avatar the group's next actor is given (the home's next_avatar), the harness picked at its corner
    const face = menuItem(page, "Agent").locator(".nx img");
    await expect(face).toHaveAttribute("src", /\/avatars\/[a-z0-9_-]+\/[a-z0-9_-]+\.svg$/);
    await expect(menuItem(page, "Agent").locator(".nx .nx-badge svg")).toHaveCount(1);
    await menuItem(page, "Agent").click();
    await expect.poll(() => asked).toEqual([{ group: GATHERER, cwd: "/work/demo", harness: "claude" }]);
    await expect.poll(async () => (await treeOf(page)).filed[CLAUDE_CHANNEL]).toBe(ideas); // filed there once started
    expect(filed).toEqual([{ to: `folder:${ideas}`, items: [CLAUDE_CHANNEL], group: GATHERER }]);
    // where it started kept as the page's start pick; shown as a click on its row shows it, its box given the keys
    await expect.poll(() => held.made("layout.set_start")).toEqual([{ place: { folder: ideas } }]);
    await expect
      .poll(async () => (await held.made("layout.show")).at(-1))
      .toEqual({
        group: GATHERER,
        item: CLAUDE_CHANNEL,
        keys: { alt: false, shift: false, ctrl: false, meta: false },
        view: "files",
        focus: true,
      });
    await expect(sideRows(page).filter({ hasText: CLAUDE }).locator(".a-main")).toHaveAttribute("aria-current", "true");
    // the page gives Chat's frame the keys -- its box takes them (Firefox and WebKit, driven, leave the keys in the frame
    // that had them: the page's own starts' focusBox the same)
    await expect.poll(() => page.evaluate(() => document.activeElement?.closest("#pane-here") !== null)).toBe(true);
    if (browserName === "chromium") await expect(chat(page).locator("#composer-text")).toBeFocused();
    // the next new tab starts where it did -- the page's one pick, for every start box of it -- on the default harness
    await page.locator(".lay-tab-add").click();
    await expect(launcher(page).locator('.nt-chip[data-pop="nt:in"] .val')).toHaveText(`${GATHERER} › Ideas`);
    await expect(launcher(page).locator('.nt-chip[data-pop="nt:on"] .val')).toHaveText("Claude Code");
    expect(
      await page.evaluate(() => ["place", "harness"].map((k) => localStorage.getItem(`ag-platform-start-${k}`))),
    ).toEqual([JSON.stringify({ folder: ideas }), null]);
  } finally {
    await noFolders(page);
  }
});

test("the + menu's Agent line: its harness drop-down on the home's default -- Settings' [start] harness -- and (34b) in its '…' where it runs and where its commands run, by instance", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo", ["claude", "codex"], (home) => {
      home.start_harness = "codex";
      home.machines = [
        machine("local"),
        machine("vm"),
        machine("box", "unreachable"),
        { ...machine("mac"), client: true, dialed: true },
        { ...machine("nowin"), client: true, dialed: true, window: false }, // (34c: joined with --no-window)
      ];
    }),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        return { session_id: CLAUDE_CHANNEL, gatherer: GATHERER };
      },
    },
  });
  await openSidebar(page);
  const row = folderLine(page, GATHERER);
  await row.hover();
  await row.locator("button.new-actor").click();
  await expect(menuItem(page, "Agent")).toHaveCount(1);
  await expect(pick(page, "Harness")).toHaveValue("codex"); // (the default first)
  await expect(options(page, "Harness")).toHaveText(["Codex", "Claude Code"]);
  await expect(pick(page, "Runs on")).toHaveCount(0); // (in its "…" form, not on the line)
  await moreOf(page).click();
  // where it runs: this Lighthouse, or a full client (mac); where its commands run: any instance, backend-only ones too
  await expect(pick(page, "Runs on")).toHaveValue("local");
  await expect(options(page, "Runs on")).toHaveText(["This Lighthouse", "mac · a full client"]); // (34c: not nowin)
  await expect(pick(page, "Its commands on")).toHaveValue("");
  await expect(options(page, "Its commands on")).toHaveText([
    "Same as it runs on",
    "This Lighthouse",
    "vm · a backend-only client",
    "box · a backend-only client · unreachable",
    "mac · a full client",
    "nowin · a full client, no window", // (34c: its commands may run there all the same)
  ]);
  // the default: Codex, on this Lighthouse -- no instance named
  await menuItem(page, "Agent").click();
  await expect.poll(() => asked).toEqual([{ group: GATHERER, cwd: "/work/demo", harness: "codex" }]);
  // its run here, its commands on vm: commands_on alone (the platform puts its folder at ~/<its last part> there)
  await row.hover();
  await row.locator("button.new-actor").click();
  await pick(page, "Harness").selectOption("claude");
  await moreOf(page).click();
  await pick(page, "Its commands on").selectOption("vm");
  await expect(sidePopup(page)).toHaveCount(1); // (picking starts nothing: "Agent", or the form's Start, does)
  expect(asked).toHaveLength(1);
  await menuItem(page, "Agent").click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ group: GATHERER, cwd: "/work/demo", harness: "claude", commands_on: "vm" });
  // run on mac, a full client -- what may come of it said under the row -- its commands here: both named
  await row.hover();
  await row.locator("button.new-actor").click();
  await moreOf(page).click();
  await pick(page, "Runs on").selectOption("mac");
  await expect(startWith(page)).toContainText("Refused at start if mac's window onto this Lighthouse has stopped");
  await pick(page, "Its commands on").selectOption("local");
  await startWith(page).getByRole("button", { name: "Start" }).click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({
      group: GATHERER,
      cwd: "/work/demo",
      harness: "codex",
      machine: "mac",
      folder: "~/demo",
      commands_on: "local",
    });
});

test("the rail's card starts a new agent: its harness picked from a drop-down where the card was, its directory asked in a box there if it fails", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo"),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        throw new Refusal("invalid", "no directory /gone");
      },
    },
  });
  await openSidebar(page);
  await side(page).locator("#agents .lb-fold").click();
  const rail = side(page).locator("#rail");
  const name = rail.locator(":is(.r-fname, .r-fhead)", { hasText: GATHERER }).first(); // the test group's folder's name
  await expect(name).toBeVisible();
  await expect(rail.locator("button.new-actor, button.new-more")).toHaveCount(0); // none in the rail itself: in its cards
  await name.hover();
  const card = sideCard(page);
  await expect(card).toHaveClass(/live/);
  const plus = card.locator("button.new-actor");
  await expect(card.locator("button.new-more")).toHaveCount(0);
  await expect(plus).toHaveAttribute("aria-label", `New agent in ${GATHERER}`);
  const at = await settled(page);
  await plus.click();
  // its drop-down where the card was (the card gone), beside the rail
  await expect(sideCard(page)).toHaveCount(0);
  await expect(sideMenu(page).locator("[role=menuitem] .nm")).toHaveText(["Agent"]);
  await expect(sideMenu(page).locator(".hd")).toContainText(`New agent in ${GATHERER}`);
  const menu = await settled(page),
    frame = (await page.locator(SIDE).boundingBox())!;
  expect(menu.x).toBeGreaterThanOrEqual(frame.x + frame.width); // beside the rail, not over it
  expect(hungAlike(menu, at)).toBe(true);
  await pick(page, "Harness").selectOption("codex");
  await menuItem(page, "Agent").click();
  // started in the directory its newest actor works in; that failing, a box asks for one there, saying why
  await expect.poll(() => asked).toEqual([{ group: GATHERER, cwd: "/work/demo", harness: "codex" }]);
  const box = sideBox(page);
  await expect(box).toBeVisible();
  await expect(box.locator(".head")).toHaveText(`New agent in ${GATHERER}`);
  await expect(box.locator(".err")).toHaveText("no directory /gone");
  const input = box.getByRole("textbox", { name: "Working directory" });
  await expect(input).toHaveValue("/work/demo"); // the one tried
  await expect(input).toBeFocused();
  expect(hungAlike(await settled(page), at)).toBe(true);
  await input.fill("~/elsewhere");
  await box.getByRole("button", { name: "Claude Code" }).click();
  await expect.poll(() => asked.length).toBe(2);
  expect(asked[1]).toEqual({ group: GATHERER, cwd: "~/elsewhere", harness: "claude" });
  await expect(box.locator(".err")).toHaveText("no directory /gone"); // failed again: still open, for another try
  await expect(input).toHaveValue("~/elsewhere");
  await input.press("Escape"); // the page's: closed
  await expect(sidePopup(page)).toHaveCount(0);
});

test("a start box's Browse…: this machine's folders, a click going into one and putting it in the box, started there", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  const disk: Record<string, string[]> = {
    "/work/demo": ["api", "web", ".git"],
    "/work/demo/web": [],
    "/work": ["demo", "notes"],
  };
  const listed: string[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo"),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        if (asked.length === 1) throw new Refusal("invalid", "no directory /gone");
        return { session_id: CLAUDE_CHANNEL, gatherer: GATHERER };
      },
      "docs.listing": (a) => {
        const dir = String(a.dir);
        listed.push(`${dir} under ${String(a.root)}`);
        if (!disk[dir]) throw new Refusal("invalid", `${dir} is not a directory`);
        return { dir, entries: [...disk[dir].map((name) => ({ name, dir: true })), { name: "README.md", dir: false }] };
      },
    },
  });
  await openSidebar(page);
  await side(page).locator("#agents .lb-fold").click(); // (the rail: its card's + asks in a box where starting fails)
  await side(page).locator("#rail").locator(":is(.r-fname, .r-fhead)", { hasText: GATHERER }).first().hover();
  await sideCard(page).locator("button.new-actor").click();
  await menuItem(page, "Agent").click();
  const box = sideBox(page); // (starting in /work/demo failed: the box asks)
  await expect(box.locator(".err")).toHaveText("no directory /gone");
  const input = box.getByRole("textbox", { name: "Working directory" });
  await expect(input).toHaveValue("/work/demo");
  await box.getByRole("button", { name: "Browse…" }).click();
  const browse = box.getByRole("group", { name: "Browse folders" });
  // the folder the box says, its folders alone -- no file, no hidden one -- the box as it was
  await expect(browse.locator(".b-at")).toHaveText("/work/demo");
  await expect(browse.locator(".b-dir")).toHaveText(["api", "web"]);
  await expect(input).toHaveValue("/work/demo");
  expect(listed).toEqual(["/work/demo under /"]);
  await page.screenshot({ path: test.info().outputPath("browse.png") });
  await browse.getByRole("listitem").filter({ hasText: "web" }).click();
  await expect(input).toHaveValue("/work/demo/web");
  await expect(browse.locator(".b-none")).toHaveText("No folders in it");
  await browse.getByRole("button", { name: "Up a folder" }).click();
  await browse.getByRole("button", { name: "Up a folder" }).click();
  await expect(input).toHaveValue("/work");
  await expect(browse.locator(".b-dir")).toHaveText(["demo", "notes"]);
  await browse.getByRole("listitem").filter({ hasText: "demo" }).click();
  await browse.getByRole("listitem").filter({ hasText: "web" }).click();
  await expect(input).toHaveValue("/work/demo/web");
  await box.getByRole("button", { name: "Claude Code" }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ group: GATHERER, cwd: "/work/demo/web", harness: "claude" });
  await expect(sidePopup(page)).toHaveCount(0); // started: closed
});

test("with no directory known, the + menu's Agent opens the list's form for a new agent -- its harnesses' buttons, no app's: Enter starts the one chosen", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable(null, ["claude"]),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        return { session_id: CLAUDE_CHANNEL, gatherer: GATHERER };
      },
    },
  });
  const held = await sidebarHeld(page, ["layout.set_start"]);
  await openSidebar(page);
  const row = folderLine(page, GATHERER);
  await row.hover();
  await row.locator("button.new-actor").click();
  await menuItem(page, "Agent").click();
  const form = side(page).locator("form.newform");
  await expect(form).toBeVisible();
  await expect(form.locator(".desc")).toHaveText(`New agent in ${GATHERER}`);
  await expect(form.locator("button.primary")).toContainText("Claude Code"); // the one chosen: Enter's
  // an actor's start alone: Browse… beside its directory, Cancel and a button for each harness -- not Scribe, which
  // starts with an agent of its own (the menu's own line, opening its box); each fits in the form
  await expect(form.locator("button")).toHaveText(["Browse…", "Cancel", /Claude Code/]);
  await expect(form.locator(".app-mark")).toHaveCount(0);
  expect(await form.evaluate((f) => f.scrollWidth <= f.clientWidth && f.scrollHeight <= f.clientHeight)).toBe(true);
  const input = form.locator("input[name=cwd]");
  await expect(input).toBeFocused();
  await input.fill("/work/fresh");
  await input.press("Enter");
  await expect.poll(() => asked).toEqual([{ group: GATHERER, cwd: "/work/fresh", harness: "claude" }]);
  await expect(form).toHaveCount(0); // started: gone
  const own = await groupFolder(page);
  await expect.poll(() => held.made("layout.set_start")).toEqual([{ place: { folder: own } }]);
  // Cancel takes it away, nothing started
  await row.hover();
  await row.locator("button.new-actor").click();
  await menuItem(page, "Agent").click();
  await expect(form).toBeVisible();
  await form.getByRole("button", { name: "Cancel" }).click();
  await expect(form).toHaveCount(0);
  expect(asked).toHaveLength(1);
});

test("an app with an agent of its own started from Apps: its box in the menu's place, then its panel above, its agent below, one task", async ({
  page,
  request,
}) => {
  const folder = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "ag-scribe-")));
  // the Sidebar's home with Claude Code set up here, whether or not it is on this machine (the menu offers no app with
  // an agent of its own without one); the actor's session is only made: no harness runs
  await sidebarAs(page, { home: startable(null, ["claude"]) });
  await openSidebar(page);
  await openAppsMenu(page);
  await expect(sideMenu(page).locator(".hd")).toHaveText("New app outside every group");
  await menuItem(page, "Scribe…").click();
  const box = sideBox(page);
  await expect(box.locator(".head")).toHaveText("New Scribe on its own");
  await expect(sideMenu(page)).toHaveCount(0); // the box in the menu's place
  await expect(sidePopup(page)).toHaveCount(1);
  await box.getByRole("textbox", { name: "Folder" }).fill(folder);
  await box.locator("button.go").first().click();

  const panel = page.locator("#top-row > .app-pane[data-app=scribe]");
  await expect(panel).toHaveCount(1);
  await expect(panel).toHaveAttribute("aria-label", new RegExp(` · ${path.basename(folder)}$`)); // named by its folder
  expect(await panel.locator("iframe").getAttribute("src")).toMatch(new RegExp(`^${appOrigin("scribe")}/\\?`));
  const frame = panel.frameLocator("iframe");
  await expect(frame.locator("body[data-ready='1']")).toHaveCount(1);
  await expect(frame.locator("#folder")).toHaveText(folder);
  await expect(frame.locator("#agents")).toHaveText(/^[0-9a-f-]{36}$/);
  const sid = (await frame.locator("#agents").textContent()) || "";
  await expect(sidePopup(page)).toHaveCount(0); // started: closed
  // its actor below: the new one, shown, in a task with its app
  const task = side(page).locator("#agents .agent.task:has(> .a-main[aria-current=true])");
  await expect(task.locator(".t-face")).toHaveCount(1);
  await expect(side(page).locator('#apps-part [data-dock-app="scribe"]')).toBeVisible();
  await expect(page.locator("#panes > .pane")).toHaveCount(1);
  const below = (await page.locator("#panes > .pane").boundingBox())!,
    above = (await panel.boundingBox())!;
  expect(above.y + above.height).toBeLessThanOrEqual(below.y);

  // the home as it was, for the tests after: its app closed -- and with it its actor, never started, forgotten (an
  // instance closed takes its own agents: apps protocol 1.17, DESIGN.md step 44.2)
  const src = new URL((await panel.locator("iframe").getAttribute("src")) || "");
  expect(
    (
      await request.post("/api/apps/close", {
        data: { gatherer: src.searchParams.get("gatherer"), instance: src.searchParams.get("instance") },
      })
    ).ok(),
  ).toBe(true);
  await expect
    .poll(async () => JSON.stringify(await (await request.get("/api/home")).json()).includes(sid), { timeout: 15000 })
    .toBe(false);
});

test("an app's panel's handle right-clicked: the page's menu of its panel there, Close panel closing it, its dock entry kept", async ({
  page,
  request,
}) => {
  await useAppStartGroup(page);
  await openSidebar(page);
  await openAppsMenu(page);
  await menuItem(page, "Notepad").click();
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane).toHaveCount(1);
  const src = new URL((await pane.locator("iframe").getAttribute("src")) || "");
  const row = side(page).locator(`#agents .dock-entry[data-instance="${src.searchParams.get("instance")}"]`);
  await expect(row).toHaveCount(1);
  await row.locator(".dock-app").click({ button: "right" });
  await expect(popupPage(page).getByRole("menuitem", { name: "Minimize Notepad", exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  const menu = await panelMenu(page, pane);
  await expect(menu).toBeVisible();
  await menu.getByRole("menuitem", { name: /Close panel/ }).click();
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(0);
  await expect(row).toHaveCount(1); // the app open still
  await row.locator(".dock-app").click({ button: "right" });
  await expect(popupPage(page).getByRole("menuitem", { name: /^Panel options for / })).toHaveCount(0);
  await expect(popupPage(page).getByRole("menuitem", { name: "Rename Notepad", exact: true })).toBeVisible();
  await expect(popupPage(page).getByRole("menuitem", { name: "Minimize Notepad", exact: true })).toHaveCount(0); // (no panel shown)
  await expect(menuItem(page, "Remove from Dock")).toBeVisible();
  await menuItem(page, "Remove from Dock").press("Escape");

  const closed = await request.post("/api/apps/close", {
    data: { gatherer: src.searchParams.get("gatherer"), instance: src.searchParams.get("instance") },
  });
  expect(closed.ok(), await closed.text()).toBe(true);
});
