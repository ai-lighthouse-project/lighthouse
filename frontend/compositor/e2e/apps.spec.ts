import { useAppStartGroup } from "./app-home";
// Apps (DESIGN.md, "Apps: the platform"): an app's panel in the row above the actors' panes, beside the Editor -- in a frame on the
// app's own origin, talking to the page through the panel kit (frontend/packages/kit/src/lighthouse.js) -- the actor it is attached to below it. The test app is Notepad (tests/apps/notepad/), which the test home
// finds (tests/web_home.py: LIGHTHOUSE_APPS_PATH). The server and its home are one for the whole run: a test leaves what it
// opened as it found it, or asserts nothing another test changes.
import type { FrameLocator, Locator, Page } from "@playwright/test";
import { appFrame, appOrigin, attachTo, chat, closePanel, expect, lighthouseHeld, openApp, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open, openActor, settled } from "./home";
import { newTabBox } from "./launcher";
import { popupPage, side, folderLine, openAppsMenu } from "./sidebar";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";
const beside = process.platform === "darwin" ? "Meta" : "Control";

async function openNotepad(page: Page): Promise<{ pane: Locator; panel: FrameLocator; instance: string }> {
  // (not for the keyboard -- the panels out of sight take it from no frame now: features/layout/slots.ts -- but a moment
  // for the hover card of the row openActor pressed, on its way as Playwright's pointer rests there, to have come: a
  // row's menu pressed as that card comes is not opened, 2 of 220 under six workers without this wait)
  await settled(page);
  await openAppsMenu(page);
  await popupPage(page).locator(".row-menu[role=menu]").getByText("Notepad", { exact: true }).click();
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  const src = (await pane.locator("iframe").getAttribute("src")) || "";
  return { pane, panel, instance: new URL(src).searchParams.get("instance") || "" };
}

const instanceOf = async (pane: Locator) =>
  new URL((await pane.locator("iframe").getAttribute("src")) || "").searchParams.get("instance") || "";

const notepadFrame = (page: Page) => appFrame(page, "notepad")!;

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("an app opens above the panes, with no agent attached, its panel on an origin of its own", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, panel } = await openNotepad(page); // a task of its own: in a tab of its own, alone
  await expect(page.locator(".lay-tabs .lay-tab")).toHaveCount(2);
  await expect(page.locator("#pane-here")).toBeHidden();
  await expect(pane).toHaveAttribute("aria-label", "Notepad"); // no head over it; the test home's actors name no folder
  await expect(pane.locator(".app-head, .app-top")).toHaveCount(0);
  const box = (await pane.boundingBox())!;
  expect((await pane.locator("iframe").boundingBox())!.y).toBeLessThanOrEqual(box.y + 1); // its frame from its top
  expect(await pane.locator("iframe").getAttribute("src")).toMatch(new RegExp(`^${appOrigin("notepad")}/\\?`));
  // the actor in focus not attached: attaching puts the two in one task (task_links.py), and opening an app from the
  // gatherer's menu puts it in none
  await expect(panel.locator("#agents")).toHaveText("none");
  await expect(side(page).locator("#agents .agent.task")).toHaveCount(0);
  await expect(panel.locator("#focus")).toHaveText(CLAUDE_CHANNEL);
  await expect(panel.locator("#theme")).toHaveText(/^(light|dark)$/);
  // the panel can't read the platform's page or its routes -- another origin (another port): what it is answered is
  // opaque (asked as CORS asks, refused: WebKit says so as an error of the page's) -- and its own answers none of them
  const reached = await notepadFrame(page).evaluate(async () => {
    const platform = new URLSearchParams(location.search).get("host") || "";
    const theirs = await fetch(`${platform}/api/home`, { mode: "no-cors" });
    return [theirs.type, theirs.status, (await fetch("/api/home")).status];
  });
  expect(reached).toEqual(["opaque", 0, 404]);
  await closePanel(page, pane); // its row in the list right-clicked: "Close panel"
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(0);
  await expect(page.locator("#top-row")).toBeHidden(); // nothing in it: the panes have the height
  // its tab left showing nothing, its new-tab page: Claude, the first tab's, not brought into it (one task, one tab)
  await expect(newTabBox(page)).toBeVisible();
  await expect(page.locator("#pane-here")).toBeHidden();
  await expect(
    side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).locator(".tab-no"),
  ).toHaveText("1");
});

test("a note the user adds in the panel is stored, comes back as an event, and is told to the agents", async ({
  page,
  request,
}) => {
  await openActor(page, CLAUDE);
  const { panel, instance } = await openNotepad(page);
  await attachTo(page, GATHERER, instance, CLAUDE_CHANNEL);
  await expect(panel.locator("#agents")).toHaveText(CLAUDE_CHANNEL);
  await panel.locator("#text").fill("buy milk");
  await panel.locator("#add button").click();
  await expect(panel.locator("#notes li", { hasText: "buy milk" })).toContainText("you");
  await expect(async () => {
    const got = await (
      await request.get(`/api/apps/events?app=notepad&gatherer=${GATHERER}&instance=${instance}&types=context_stream`)
    ).json();
    const said = got.events.map((e: { payload: { text: string }; properties: { channel: string } }) => [
      e.properties.channel,
      e.payload.text,
    ]);
    expect(said).toContainEqual([CLAUDE_CHANNEL, "added a note: buy milk"]);
  }).toPass();
});

test("a tool its backend answers reaches the panel as an event and the backend's message", async ({
  page,
  request,
}) => {
  await openActor(page, CLAUDE);
  const { panel, instance } = await openNotepad(page);
  const got = await (
    await request.post("/api/apps/call", {
      data: { app: "notepad", gatherer: GATHERER, instance, tool: "add", args: { text: "from a tool" } },
    })
  ).json();
  expect(got).toEqual({ content: [{ type: "text", text: "kept: from a tool" }], isError: false });
  await expect(panel.locator("#said")).toHaveText("kept: from a tool");
  await expect(panel.locator("#notes li", { hasText: "from a tool" })).toHaveCount(1);
  // its backend's own routes, on its own origin
  const count = await notepadFrame(page).evaluate(() => {
    const { group, id } = (window as unknown as { notes: { instance: { group: string; id: string } } }).notes.instance;
    return fetch(`/api/w/${encodeURIComponent(group)}/${id}/count`).then((r) => r.json());
  });
  expect(count.notes).toBeGreaterThan(0);
});

test("an intent opens the app that takes it and tells its panel; one no app takes is refused", async ({ page }) => {
  await openActor(page, CLAUDE);
  await openNotepad(page);
  type Notes = { notes: { ui: { intent: (k: string, o: { data: object }) => Promise<unknown> } } };
  await notepadFrame(page).evaluate(() =>
    (window as unknown as Notes).notes.ui.intent("open-file", { data: { path: "/w/demo/plan.md" } }),
  );
  // Notepad has an instance per folder: the file's folder's opened beside it, and told
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(2);
  const there = page.locator("#top-row > .app-pane[aria-label='Notepad · demo']");
  await expect(there.frameLocator("iframe").locator("#intent")).toHaveText("open-file /w/demo/plan.md");
  const refused = await notepadFrame(page).evaluate(() =>
    (window as unknown as Notes).notes.ui.intent("explain-answer", { data: { channel: "c", turn: 1 } }).then(
      () => "opened",
      (e: Error) => e.message,
    ),
  );
  expect(refused).toContain("no app here takes explain-answer");
});

test("the panel follows the agent in focus, and the agents attached to it", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { panel, instance } = await openNotepad(page); // in a tab of its own, Claude's left in the first
  await side(page)
    .locator("#agents .agent:not([data-of-app])", { hasText: CODEX })
    .click({ modifiers: [beside] });
  await expect(page.locator("#pane-here")).toBeVisible(); // Codex under it, in this page's own pane
  await expect(page.locator("#panes > .pane")).toHaveCount(1);
  await expect(panel.locator("#focus")).toHaveText(CODEX_CHANNEL); // the actor's pane in focus now
  await attachTo(page, GATHERER, instance, CODEX_CHANNEL);
  await expect(panel.locator("#agents")).toContainText(CODEX_CHANNEL);
  await attachTo(page, GATHERER, instance, CODEX_CHANNEL, false); // detached again: as the other tests expect
  await expect(panel.locator("#agents")).not.toContainText(CODEX_CHANNEL);
});

test("a panel's own script asks for the keys, and the page gives its frame them", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, panel } = await openNotepad(page);
  await side(page)
    .locator("#agents")
    .click({ position: { x: 5, y: 5 } }); // the keys the page's
  expect(await pane.locator("iframe").evaluate((f) => document.activeElement === f)).toBe(false);
  // no click of the user's in the panel: its script asks the page (ui.request_focus), as Firefox lets no frame's
  // script take the keys from the page around it
  await notepadFrame(page).evaluate(async () => {
    await (window as unknown as { notes: { ui: { requestFocus: () => Promise<void> } } }).notes.ui.requestFocus();
    document.getElementById("text")!.focus();
  });
  await expect(panel.locator("#text")).toBeFocused();
  await page.keyboard.type("typed");
  await expect(panel.locator("#text")).toHaveValue("typed");
});

test("a panel that connects before the page has read its agents is told them when the read comes", async ({ page }) => {
  // a pane made reads who is attached to its instance while its frame loads; the panel connecting first is told the
  // agents known then -- none -- and the host's stream tells only of agents attached later (a busy server, or CI's
  // machine, whose answers come late at times, made app-links.spec.ts's test of another task's app fail so)
  await openApp(page, {
    data: { app: "notepad", gatherer: GATHERER, folder: "/w/late", channel: CODEX_CHANNEL },
  });
  // (a group's apps, as the page lists them: apps.list of it, on its own connection)
  await lighthouseHeld(page, (call, args) => call === "apps.list" && !!args.group && 800); // after the panel's hello
  await openActor(page, CODEX); // its task's app opened with it, above it
  const panel = page.locator("#top-row > .app-pane[data-app=notepad]").filter({ visible: true }).frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  await expect(panel.locator("#agents")).toHaveText(CODEX_CHANNEL);
});

test("an app's panel can be minimized and reopened or closed for good", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, panel, instance } = await openNotepad(page);
  const x = pane.locator(".app-x");
  await expect(x).toBeVisible(); // always shown, over its frame's corner
  const [p, b] = [(await pane.boundingBox())!, (await x.boundingBox())!];
  expect(p.x + p.width - (b.x + b.width)).toBeLessThan(10);
  expect(b.y - p.y).toBeLessThan(10);
  // the panel told to keep that corner clear (frontend/packages/kit/src/lighthouse.js)
  await expect
    .poll(() =>
      notepadFrame(page).evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--ag-corner")),
    )
    .toBe("104px"); // its ×, its minimize button and its handle
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  const row = side(page).locator(`#agents .dock-entry[data-instance="${instance}"]`);
  await pane.getByRole("button", { name: "Minimize Notepad", exact: true }).click();
  await expect(page.locator("#top-row > .app-pane:not([hidden])")).toHaveCount(0);
  await expect(row).toHaveCount(1);
  await row.locator(".dock-app").click();
  await expect(x).toBeVisible();
  await x.click();
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(0);
  await expect(row).toHaveCount(0);
  await expect(side(page).getByRole("button", { name: "Open Notepad", exact: true })).toBeVisible();
});

test("an app that ends its instance itself: its panel goes away and its dock icon stays, as the user's × closes them", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const { instance } = await openNotepad(page);
  const row = side(page).locator(`#agents .dock-entry[data-instance="${instance}"]`);
  await expect(row).toHaveCount(1);
  // the app's own call (lighthouse's instances.close: a Terminal's shell that exited), from its panel -- not waited for
  // there, its frame gone with it
  await notepadFrame(page).evaluate(() => {
    void (window as unknown as { notes: { instances: { close(): Promise<void> } } }).notes.instances.close();
  });
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(0, { timeout: 4000 });
  await expect(row).toHaveCount(0, { timeout: 4000 });
  await expect(side(page).getByRole("button", { name: "Open Notepad", exact: true })).toBeVisible();
});
test("an app's panel is kept in this browser", async ({ page }) => {
  await openActor(page, CLAUDE);
  await openNotepad(page); // in a tab of its own, alone
  // the apps' instances read late after the reload (the first read): its tab shown before the page knows them, as on a
  // slow server
  let held = false;
  await lighthouseHeld(page, (call, args) => {
    if (call !== "apps.list" || !args.group || held) return false;
    held = true;
    return 1500;
  });
  await page.reload();
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(1);
  await expect(page.locator("#top-row > .app-pane").frameLocator("iframe").locator("body[data-ready='1']")).toHaveCount(
    1,
  );
  // its tab shown as it was left, the app alone: the actor the page opens on by itself not put beside it
  await expect(page.locator("#pane-here")).toBeHidden();
  await expect(page.locator(".lay-tabs:visible .lay-tab")).toHaveCount(2);
  await expect(
    side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).locator(".tab-no"),
  ).toHaveCount(0);
});

test("an app opened shows the agent it is attached to below it", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { panel, instance } = await openNotepad(page);
  await attachTo(page, GATHERER, instance, CLAUDE_CHANNEL); // in Claude's task
  await expect(panel.locator("#agents")).toHaveText(CLAUDE_CHANNEL);
  type Notes = { notes: { ui: { intent: (k: string, o: { data: object }) => Promise<unknown> } } };
  const raise = () =>
    notepadFrame(page).evaluate(() =>
      (window as unknown as Notes).notes.ui.intent("open-file", { data: { path: "/w/attached/a.md" } }),
    );
  await raise(); // its own instance, no agent attached: the panes as they were
  const there = page.locator("#top-row > .app-pane[aria-label='Notepad · attached']");
  await expect(there).toHaveCount(1);
  await expect(
    side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])", { hasText: CLAUDE }),
  ).toHaveCount(1);
  const theirs = await instanceOf(there);
  await attachTo(page, GATHERER, theirs, CODEX_CHANNEL); // Codex attached to it
  await expect(there.frameLocator("iframe").locator("#agents")).toHaveText(CODEX_CHANNEL);
  // in Codex's task now, as the list has it too -- its home comes after the panel is told, and till then the app is still
  // listed open on its own: its row there, pressed for the panel's menu, goes from under the press
  await expect(side(page).locator(`#agents .dock-entry[data-instance="${theirs}"]`)).toHaveCount(0);
  await closePanel(page, there);
  // opened again: its agent shown below, in the pane in focus -- another task than Claude's, so Claude's Notes, whose
  // panel asked, goes out of sight with that task (kept for its tab: features/layout/panes.js's keepForTab)
  await raise().catch(() => null);
  await expect(there).toHaveCount(1);
  await expect(
    side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])", { hasText: CODEX }),
  ).toHaveCount(1);
  await expect(page.locator("#top-row > .app-pane:not([hidden])")).toHaveCount(1);
  await attachTo(page, GATHERER, theirs, CODEX_CHANNEL, false); // detached again
  await expect(there.frameLocator("iframe").locator("#agents")).toHaveText("none");
});

test("a menu from a row stays open while a Chat's history scrolls by itself; the list it hangs from scrolled, it closes", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const row = folderLine(page, GATHERER);
  await row.hover();
  await row.locator("button.new-more").click();
  const menu = popupPage(page).locator(".row-menu[role=menu]");
  await expect(menu).toHaveCount(1);
  // a Chat keeps its history at its end as its pane is resized: that scroll is no reason to close the menu
  await chat(page) // (in its frame: Chat's panel)
    .locator(".fl-talk")
    .first()
    .evaluate((e) => e.dispatchEvent(new Event("scroll")));
  await expect(menu).toHaveCount(1);
  await side(page)
    .locator("#agents")
    .evaluate((e) => e.dispatchEvent(new Event("scroll"))); // its button moved: closed
  await expect(menu).toHaveCount(0);
});

test("a panel with no native page over it is not woken each frame", async ({ page }) => {
  // every frame's requestAnimationFrame counted, the panels' among them
  await page.addInitScript(() => {
    const w = window as unknown as { __frames: number };
    w.__frames = 0;
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => (w.__frames++, raf(cb));
  });
  await open(page);
  const { pane } = await openNotepad(page);
  const frame = await (await pane.locator("iframe").elementHandle())!.contentFrame();
  const frames = () => frame!.evaluate(() => (window as unknown as { __frames: number }).__frames);
  await page.waitForTimeout(500); // settled
  const before = await frames();
  await page.waitForTimeout(1000);
  expect((await frames()) - before).toBeLessThan(5); // not one a frame (about 60 a second)
  await closePanel(page, pane);
});
