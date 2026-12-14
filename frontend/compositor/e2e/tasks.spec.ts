// TASKS (apps/sidebar/panel/src/list/list.ts, tasks.py): an app and its own agents kept together as one task (DESIGN.md
// step 44: only the app makes one; task-home.ts's helpers make one as the harness's in_task does) -- one row in the list,
// its app's face at its right (one icon; with no app shown, its actors' faces), opened as one layout (its app above, its actors side by side), its
// card listing them -- and an app in no task a row of its own. Nothing is added to a task or taken from one in the list:
// no "+" on a row, no "take out" in a card, nothing dropped on a row (app-own-agents.spec.ts: an app making its own).
import type { Page } from "@playwright/test";
import { closePanel, expect, oneProcess, openApp, paneChat, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { channelOf, newFolder, noFolders, treeOf } from "./folder-tree";
import { listAppsAs, listCalls, PASS } from "./list-calls";
import { addNotepad, cardOf, taskHome, taskRow, withAgents } from "./task-home";
import { panelRouted } from "./panel-as";
import { drag, folderLine, popupPage, side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

test("a task is one row, its agents' faces at its right; opened, its agents side by side; its card lists them, nothing to take out", async ({
  page,
}) => {
  await taskHome(page, true);
  await open(page);
  const row = side(page).locator("#agents .agent.task");
  await expect(row).toHaveCount(1);
  await expect(row.locator(".name")).toHaveText("Parser work");
  await expect(row.locator(".t-face")).toHaveCount(2);
  // (DESIGN.md 44.8) its row in the Apps part; its actors each their own row too, under Agents
  await expect(row.locator("xpath=ancestor::*[@id='apps-part']")).toHaveCount(0);
  await expect(side(page).locator("#agents .agent:not(.task)", { hasText: CLAUDE })).toHaveCount(1);

  await row.click(); // opened: both, side by side, the task the one shown
  await expect(page.locator("#panes > .pane")).toHaveCount(2); // this page's own pane, and one beside it
  await expect(row.locator(".a-main")).toHaveAttribute("aria-current", "true");

  await page.mouse.move(0, 0);
  await row.hover(); // its card: live, its two actors -- nothing in it to take out, no "+"
  const card = popupPage(page).locator("#actor-card.live");
  await expect(card).toHaveAttribute("aria-label", "The task Parser work");
  await expect(card.locator(".c-task-row")).toHaveCount(2);
  await expect(card.locator(".take-out, .task-add")).toHaveCount(0);
  await expect(row.locator(".task-add")).toHaveCount(0);
});

test("a task opened again is as it was left: an agent's pane closed in it stays closed", async ({ page }) => {
  await taskHome(page, true);
  await open(page);
  const row = side(page).locator("#agents .agent.task");
  const panes = page.locator("#panes > .pane");
  await side(page)
    .locator("#agents")
    .hover({ position: { x: 5, y: 5 } });
  await row.click(); // at first: both, side by side
  await expect(panes).toHaveCount(2);
  await paneChat(panes.nth(1)).getByRole("button", { name: "Minimize pane", exact: true }).click();
  await expect(panes).toHaveCount(1);
  await row.click(); // the task shown already: as it is
  await expect(panes).toHaveCount(1);
});

test("a task's card lists its agents and its app; the app closed from there, its panel goes", async ({ page }) => {
  await taskHome(page, true);
  await open(page);
  const row = taskRow(page);
  await addNotepad(page, row);
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(1);
  await expect(row.locator(".app-face")).toHaveCount(0);
  await expect(row.locator(".t-face")).toHaveCount(2);
  await expect(row.locator(".t-caret")).toHaveCount(0); // a group, not a folder: nothing opened in the list
  const card = await cardOf(page, row);
  await expect(card.locator(".c-task-row:not(.c-app-row)")).toHaveCount(2); // its actors
  await expect(card.locator(".c-app-row", { hasText: "Notepad" })).toHaveCount(1); // and its app
  await card.locator(".c-app-row .close-btn").click(); // closed from its card: its face gone, its actors' back, its panel gone
  await expect(row.locator(".app-face")).toHaveCount(0);
  await expect(row.locator(".t-faces .t-face")).toHaveCount(2);
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(0);
  await expect(side(page).locator("#agents .agent.app-row")).toHaveCount(0); // (no row of its own: closed)
});

test("a minimized app in a task stays hidden when the task is opened again and can be restored from Apps", async ({
  page,
}) => {
  await taskHome(page, false); // each actor a task of its own
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude); // Claude and Notepad: one task, its row Claude's
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  await expect(taskRow(page)).toHaveCount(1);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click(); // another task: Claude's Notepad goes with its own
  await expect(notes).toHaveCount(0);
  await claude.click(); // back: as it was left, Notepad with it
  await expect(notes).toHaveCount(1);
  const appAgent = side(page).locator("#agents .agent[data-of-app]", { hasText: CLAUDE });
  const dock = side(page).getByRole("button", { name: "Open Notepad", exact: true });
  await closePanel(page, notes);
  await expect(notes).toHaveCount(0);
  await expect(dock).toBeVisible();
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  await appAgent.click(); // back to the agent, with Notepad still minimized
  await expect(appAgent.locator("> .a-main")).toHaveAttribute("aria-current", "true");
  await page.waitForTimeout(1500); // what the task opens comes after a read of its apps: none came
  await expect(notes).toHaveCount(0);
  await dock.click();
  await expect(notes).toHaveCount(1);
  await dock.click({ button: "right" });
  await popupPage(page)
    .getByRole("menuitem", { name: /^Close (?!All)/ })
    .click();
  await expect(notes).toHaveCount(0);
});

test("in the folded rail, a task is one tile: its lead's face, and how many it holds on a badge", async ({ page }) => {
  await taskHome(page, true);
  await open(page);
  await side(page).locator("#agents .lb-fold").click();
  const rail = side(page).locator("#rail");
  const tile = rail.locator(".r-task");
  await expect(tile).toHaveCount(1);
  await expect(tile.locator(".r-group > .logo")).toHaveCount(1); // one face: its lead's
  await expect(tile.locator(".r-many")).toHaveText("2"); // and how many it holds
  await expect(rail.locator(".r-top .r-task")).toHaveCount(1); // (DESIGN.md 44.8) over the agents' tiles
  await expect(rail.locator(".r-actor:not(.r-task)")).toHaveCount(2); // its actors, each a tile of its own too
  const [group, face, count] = [
    await tile.locator(".r-group").boundingBox(),
    await tile.locator(".r-group > .logo").boundingBox(),
    await tile.locator(".r-many").boundingBox(),
  ];
  expect(Math.round(group!.width)).toBe(30); // the room of one avatar
  expect(Math.round(face!.width)).toBe(30);
  expect(Math.round(count!.x)).toBeGreaterThanOrEqual(Math.round(group!.x)); // at its top left, clear of the bookmark
  expect(count!.y).toBeLessThan(group!.y);
  await tile.click(); // opened: both side by side
  await expect(page.locator("#panes > .pane")).toHaveCount(2);
});

test("an app-linked task uses agent faces in both sidebar layouts", async ({ page }) => {
  await taskHome(page, false);
  await open(page);
  const claude = side(page).locator("#agents .agent:not(.task)", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  const row = taskRow(page);
  await expect(row).toHaveCount(1);
  await expect(row.locator(".name")).toHaveText(CLAUDE); // named by its actor
  await expect(row.locator(".app-face")).toHaveCount(0);
  await expect(row.locator(".t-face")).toHaveCount(1);
  await expect(side(page).locator('#apps-part [data-dock-app="notepad"]')).toBeVisible();
  const card = await cardOf(page, row); // its card: Claude, and Notepad -- headed by the app's face
  await expect(card.locator(".c-task-row:not(.c-app-row)", { hasText: CLAUDE })).toHaveCount(1);
  await expect(card.locator(".c-app-row", { hasText: "Notepad" })).toHaveCount(1);
  await expect(card.locator(".c-who > .app-face")).toHaveCount(1);
  await expect(card.locator(".c-who .t-face")).toHaveCount(0);
  await page.mouse.move(0, 0);
  await closePanel(page, notes); // its panel closed: the app still in it
  await expect(notes).toHaveCount(0);
  await expect(row.locator(".t-face")).toHaveCount(1);
  await (await cardOf(page, row)).locator(".c-app-row .c-row").click(); // selected from its card: its panel back
  await expect(notes).toHaveCount(1);
  await expect(notes).toHaveClass(/focused/);

  await side(page).locator("#agents .lb-fold").click();
  const tile = side(page).locator("#rail .r-task");
  await expect(tile.locator(".r-group > .logo")).toHaveCount(1);
  await expect(tile.locator(".app-face, .r-many")).toHaveCount(0);
  await expect(side(page).locator('#rail [data-dock-app="notepad"]')).toBeVisible();
});

test("an app picked in a task's card is shown, however late the card's word reaches the list: the card put away after", async ({
  page,
}) => {
  // every panel's port messages each 80 ms after the one before -- as they can come behind the page's own word (in
  // Firefox): the card closed for its "put away" is said to the list before what the same click said after it, its
  // port then closed
  await page.context().addInitScript(() => {
    if (window === window.top || location.search.includes("popup=1")) return;
    const d = Object.getOwnPropertyDescriptor(MessagePort.prototype, "onmessage")!;
    Object.defineProperty(MessagePort.prototype, "onmessage", {
      set(fn) {
        let next = 0;
        const late = (ev: MessageEvent) => {
          const at = Math.max(Date.now(), next);
          next = at + 80;
          setTimeout(() => fn.call(this, ev), at - Date.now());
        };
        d.set!.call(this, fn ? late : fn);
      },
      get() {
        return d.get!.call(this);
      },
    });
  });
  await taskHome(page, false);
  await open(page);
  const claude = side(page).locator("#agents .agent:not(.task)", { hasText: CLAUDE });
  await claude.click();
  await addNotepad(page, claude);
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  await page.mouse.move(0, 0);
  await closePanel(page, notes);
  await expect(notes).toHaveCount(0);
  await (await cardOf(page, taskRow(page))).locator(".c-app-row .c-row").click(); // its panel back
  await expect(notes).toHaveCount(1);
  await expect(popupPage(page).locator("#actor-card")).toHaveCount(0); // and the card put away
});

test("a task's card lists its app: selected by a click, its panel back", async ({ page }) => {
  await taskHome(page, true);
  await open(page);
  const row = taskRow(page);
  await addNotepad(page, row);
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(1);
  await closePanel(page, notes);
  await expect(notes).toHaveCount(0);
  await page.mouse.move(0, 0);
  await row.hover();
  const card = popupPage(page).locator("#actor-card.live");
  const app = card.locator(".c-app-row", { hasText: "Notepad" });
  await expect(app).toHaveCount(1);
  await expect(card.locator(".c-sub")).toHaveText(/2 agents, 1 app/);
  await app.locator(".c-row").click(); // selected: its panel back
  await expect(notes).toHaveCount(1);
});

// the gatherer's apps as `instances` (Notepads, each {id, title}), the host's own left out -- as they are listed to the
// list (apps.list of its group)
async function fakeApps(page: Page, instances: { id: string; title: string }[]) {
  await listAppsAs(page, (got) => ({
    ...got,
    instances: instances.map((i) => ({ ...i, app: "notepad", gatherer: GATHERER, folder: null, data: {} })),
    attached: {},
  }));
}

test("a task with several apps still shows its agent in the Agents list", async ({ page }) => {
  await taskHome(page, false);
  const home = await (await page.request.get("/api/home")).json();
  const claude = home.gatherers[0].agents.find((a: { harness?: string }) => a.harness === "claude").channel;
  for (const folder of ["/w/notes-1", "/w/notes-2"]) {
    const r = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder, channel: claude } });
    expect(r.ok(), await r.text()).toBe(true); // (each put with Claude, as an app puts its own: its task)
  }
  await open(page);
  const row = taskRow(page);
  await expect(row.locator(".app-face")).toHaveCount(0);
  await expect(row.locator(".t-face")).toHaveCount(1);
  await expect(side(page).locator('#apps-part [data-dock-app="notepad"]')).toHaveCount(1);
  await expect((await cardOf(page, row)).locator(".c-app-row")).toHaveCount(2); // both, in its card
});

test("an app on the dock dropped on an agent does not create a task", async ({ page }) => {
  await taskHome(page, false);
  await fakeApps(page, [{ id: "n1", title: "Shopping list" }]);
  await open(page);
  const app = side(page).locator('#agents .dock-entry[data-instance="n1"]');
  await expect(app.getByRole("button", { name: "Open Notepad" })).toBeVisible();
  const asked = await listCalls(page, () => PASS, /^tree\./);
  await drag(page, app, side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX })); // dropped on an actor: nothing asked
  await page.waitForTimeout(500);
  expect(asked).toEqual([]);
  await expect(taskRow(page)).toHaveCount(0);
  await expect(app).toHaveCount(1);
});

test("a task dragged onto a folder goes in it whole: every agent in it filed there, its group kept", async ({
  page,
}) => {
  const fid = await newFolder(page, "Trips"); // (at the list's top: what starts in it goes in the start group)
  try {
    await taskHome(page, true);
    await open(page);
    const line = folderLine(page, "Trips");
    const [claudeCh, codexCh] = [await channelOf(page, "claude"), await channelOf(page, "codex")];
    await drag(page, side(page).locator("#agents .agent.task", { hasText: "Parser work" }), line);
    await expect
      .poll(async () => {
        const filed = (await treeOf(page)).filed;
        return [filed[claudeCh], filed[codexCh]];
      })
      .toEqual([fid, fid]);
    // (DESIGN.md 44.8) its actors, each its own row, in it -- its row stays in the Apps part
    const claude = side(page).locator(`#agents .folder-line[data-key="folder:${fid}"] + .f-kids .agent`, {
      hasText: CLAUDE,
    });
    await expect(claude).toHaveCount(1);
    await expect(claude).toHaveAttribute("data-key", `${GATHERER}/${claudeCh}`);
    await expect(side(page).locator("#agents .agent.task", { hasText: "Parser work" })).toHaveCount(1);
  } finally {
    await noFolders(page);
  }
});

test("⌘/Ctrl+click on a task opens it whole beside the one shown: its agent and its apps, nothing closed", async ({
  page,
}) => {
  const beside = process.platform === "darwin" ? "Meta" : "Control";
  await taskHome(page, false); // each actor a task of its own
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  const panes = page.locator("#panes > .pane");
  await codex.click();
  await addNotepad(page, codex);
  await expect(notes).toHaveCount(1); // Codex's app, in its task
  await claude.click({ modifiers: ["Alt"] }); // another task in its place (⌥): Codex's Notepad goes with Codex
  await expect(notes).toHaveCount(0);
  await expect(panes).toHaveCount(1);
  await codex.click({ modifiers: [beside] }); // Codex's task beside Claude's: Codex in a pane of its own, its Notepad above
  await expect(panes).toHaveCount(2);
  await expect(notes).toHaveCount(1);
  await expect(
    side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])", { hasText: CODEX }),
  ).toHaveCount(1);
  await expect(claude).toHaveAttribute("data-open", "true"); // Claude's still open, beside
});

test("the agent the page opens on, given an app since, gets it once clicked, and keeps it when left and come back to", async ({
  page,
}) => {
  await taskHome(page, false);
  await open(page);
  const shown = side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])");
  await expect(shown).toHaveCount(1); // the one the page opened on: its apps not opened with it
  const channel = ((await shown.getAttribute("data-key")) || "").split("/").pop();
  const list = await panelRouted(page, "sidebar");
  list.still = true; // (the list's home held still too: as it is)
  await withAgents(page, [channel!]); // an app's own now (its stream held back: the page not told yet)
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  await expect(notes).toHaveCount(0);
  await shown.click(); // laid out now: its app with it
  await expect(notes).toHaveCount(1);
  list.anew(); // (the list told: its task listed)
  const other = side(page).locator("#agents .agent:not(.task):has(> .a-main[aria-current=false])").first();
  await other.click(); // another task: its app goes
  await expect(notes).toHaveCount(0);
  await taskRow(page).click(); // back: as it was left, its app with it
  await expect(notes).toHaveCount(1);
});

test("an app is selected as an agent is: one thing selected, the panes below left as they are, ⌘ beside", async ({
  page,
}) => {
  const beside = process.platform === "darwin" ? "Meta" : "Control";
  await taskHome(page, false); // each actor a task of its own
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  const codex = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX });
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  const panes = page.locator("#panes > .pane");
  await claude.click();
  await addNotepad(page, claude);
  const task = taskRow(page);
  const app = async () => (await cardOf(page, task)).locator(".c-app-row .c-row");
  await (await app()).click();
  await expect(notes).toHaveClass(/focused/); // selected from its card
  await expect(task.locator(".a-main")).toHaveAttribute("aria-current", "true"); // its task's row
  await expect(panes.and(page.locator(".focused"))).toHaveCount(0); // the actor's pane not, while it is
  await (await cardOf(page, task)).locator(".c-task-row:not(.c-app-row) .c-row").click(); // the actor: selected again
  await expect(panes.and(page.locator(".focused"))).toHaveCount(1);
  await expect(notes).not.toHaveClass(/focused/);
  await (await app()).click(); // the app: selected, its panel marked, the pane below as it was
  await expect(notes).toHaveClass(/focused/);
  await expect(panes).toHaveCount(1);
  await page.mouse.move(0, 0);
  await codex.click(); // another task: Claude's Notepad goes
  await expect(notes).toHaveCount(0);
  await (await app()).click(); // Claude's app selected from Codex's task: Claude's task entered, it selected
  await expect(notes).toHaveCount(1);
  await expect(notes).toHaveClass(/focused/);
  await expect(task.locator(".a-main")).toHaveAttribute("aria-current", "true");
  await page.mouse.move(0, 0);
  await codex.click({ modifiers: ["Alt"] }); // Codex in Claude's task's place (⌥): Claude's open in no tab
  await expect(notes).toHaveCount(0);
  await (await app()).click({ modifiers: [beside] }); // ⌘: beside, no task entered
  await expect(notes).toHaveCount(1);
  await expect(notes).toHaveClass(/focused/);
  await expect(side(page).locator("#agents .agent[data-open=true]", { hasText: CODEX })).toHaveCount(1); // Codex still below
});

test("a row's buttons show over its face while it is hovered, its face alone at rest", async ({ page }) => {
  await taskHome(page, false);
  await open(page);
  const row = side(page).locator("#agents .agent:not(.task)", { hasText: CLAUDE });
  const acts = row.locator(".a-acts"),
    face = row.locator(".a-face");
  await page.mouse.move(0, 0);
  await expect(acts).toHaveCSS("opacity", "0"); // at rest: its face alone
  await expect(face).toHaveCSS("visibility", "visible");
  await row.hover();
  await expect(acts).toHaveCSS("opacity", "1"); // hovered: its buttons, where its face was
  await expect(face).toHaveCSS("visibility", "hidden");
  const [a, f] = [(await acts.boundingBox())!, (await face.boundingBox())!];
  expect(Math.abs(a.x + a.width - (f.x + f.width))).toBeLessThan(2); // over it, at the row's right edge
  expect(a.y).toBeLessThan(f.y + f.height);
  await expect(acts.locator(".task-add")).toHaveCount(0); // (no "+": DESIGN.md step 44)
  await expect(acts.locator(".save-btn")).toBeVisible();
});

test("a row is one line; a click on the agent shown shows it, a double-click on its name names it", async ({
  page,
}) => {
  await taskHome(page, false);
  await open(page);
  const row = side(page).locator("#agents .agent:not(.task)", { hasText: CLAUDE });
  await row.click();
  await expect(row.locator(".a-main")).toHaveAttribute("aria-current", "true");
  await expect(row.locator(".meta")).toHaveCount(0); // one line: its state, its name, its face
  expect((await row.boundingBox())!.height).toBeLessThan(44);
  await row.click(); // the one shown, clicked again: shown, not named
  await expect(side(page).locator("#agents input.name-box")).toHaveCount(0);
  await row.locator(".name").dblclick(); // its name double-clicked: a box to name it in
  const box = side(page).locator("#agents input.name-box");
  await expect(box).toBeFocused();
  await page.keyboard.press("Escape"); // left as it was
  await expect(box).toHaveCount(0);
});
