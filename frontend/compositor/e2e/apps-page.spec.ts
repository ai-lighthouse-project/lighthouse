// THE APP MANAGER (apps/settings, Settings' Apps: its panel) -- opened from the logo's menu's "Manage apps", or a new
// tab's "Apps…" -- listing every app installed (each on in every folder), what it gives agents and costs them, the apps
// to install and those that couldn't load; a row's details beside the list; installing from a folder or git URL (staged,
// checked, then asked with what it may do), updating an app from git and uninstalling one, each asked first; one of
// Lighthouse's apps a new home installs in the background said installing, then failed with why, and retried; an agent's
// request to install one put to the reader. The server's side (the panel's `lighthouse`'s apps.* calls, over its own
// connection) is the test's own here: the run's home is shared, and installing would change it.
import type { Page } from "@playwright/test";
import { expect, holdCalls, pageHomeRouted, test } from "./test";
import { GATHERER, open } from "./home";
import { openSettings, settings, settingsPane } from "./settings-app";
import { launcher } from "./launcher";

type App = Record<string, unknown> & { name: string; label: string; origin: string };
const tool = (n: number, app: string) => Array.from({ length: n }, (_, i) => `${app}_t${i}`);
const BROWSER: App = {
  name: "browser",
  label: "Browser",
  version: "1",
  description: "a browser you and an agent use together",
  origin: "home",
  kind: "git",
  source: "https://github.com/ai-lighthouse-project/lighthouse-browser",
  commit: "a92852cd",
  access: "task",
  with_agent: true,
  opens_with_agent: true,
  instances: "many",
  on_task: "join",
  on_task_own: "join",
  on_task_can: ["join", "folder", "no"],
  tools: tool(19, "browser"),
  tokens: 8873,
  can: ["a native web view over its panel, in the desktop app"],
  schedules: [],
  open: { demo: 3, other: 1 },
  data: { path: "~/.lighthouse/apps/browser/data", bytes: 393216, there: true },
};
const STANDUP: App = {
  name: "standup",
  label: "Standup",
  version: "0.4.1",
  description: "collects what each agent did today",
  origin: "home",
  kind: "git",
  source: "https://github.com/someone/ag-standup",
  commit: "9c1e04a11",
  access: "group",
  on_task: "no",
  on_task_own: "no",
  on_task_can: ["folder", "no"],
  tools: ["standup_today"],
  tokens: 820,
  can: [],
  schedules: ["at 18:00"],
  open: {},
  data: { path: "~/.lighthouse/apps/standup/data", bytes: 0, there: false },
};
// Lighthouse's own executor (step 23): every agent started has its own (step 25), so its details choose no executor
const EXECUTOR: App = {
  name: "executor",
  label: "Executor",
  version: "1",
  description: "runs agents' commands and file tools on its machine",
  origin: "lighthouse",
  kind: "",
  source: "",
  commit: "",
  access: "task",
  instances: "per-folder",
  tools: [],
  tokens: 0,
  can: ["running processes of its own under its machine's supervisor"],
  schedules: [],
  open: {},
  data: { path: "~/.lighthouse/apps/executor/data", bytes: 0, there: false },
};
// one of Lighthouse's index, a new home's: being installed by its first run (state), or failed there (error)
const NEWS: App = {
  name: "paper_news",
  label: "Paper news",
  description: "each weekday's new arXiv papers",
  origin: "index",
  kind: "git",
  source: "https://github.com/ai-lighthouse-project/lighthouse-paper-news",
  needs: "",
  default: true,
  state: "installing",
  error: "",
  data: { path: "~/.lighthouse/apps/paper_news/data", bytes: 7340032, there: true },
};
const PAGER = {
  name: "pager",
  label: "Pager",
  version: "0.2.0",
  description: "pages you when an agent needs you",
  origin: "staged",
  kind: "folder",
  source: "/work/pager",
  commit: "",
  access: "group",
  tools: ["pager_page"],
  tokens: 110,
  can: ["sending you notifications"],
  own_process: true,
  schedules: [],
  id: "a".repeat(32),
};

// The catalog as the test changes it, and each call Settings' panel makes of the app manager (its `lighthouse`'s apps.*,
// the system tier's manage_apps), answered here and kept. Before the panel opens: its connection's calls held so.
async function appsHome(page: Page) {
  const state = {
    installed: [BROWSER, STANDUP],
    available: [NEWS] as App[],
    requests: [] as Record<string, unknown>[],
    asked: [] as [string, unknown][],
  };
  const kept =
    (call: string, fn: (args: Record<string, unknown>) => unknown) =>
    (args: Record<string, unknown>): unknown => {
      state.asked.push([call, args]);
      return fn(args);
    };
  await holdCalls(page, {
    "apps.catalog": () => ({
      installed: state.installed,
      available: state.available,
      broken: [{ folder: "/h/apps/kanban", name: "kanban", error: "app.toml: panels: not a key here", origin: "home" }],
      requests: state.requests,
    }),
    "apps.updates": () => ({ standup: "e7d2b13" }),
    "apps.stage": kept("apps.stage", (b) =>
      b.source === STANDUP.source
        ? {
            ...STANDUP,
            version: "0.5.0",
            id: "b".repeat(32),
            installed: STANDUP,
            changes: {
              version: ["0.4.1", "0.5.0"],
              tools_added: ["standup_post"],
              tools_gone: [],
              can_added: [],
              own_process: false,
            },
          }
        : PAGER,
    ),
    "apps.discard": kept("apps.discard", () => null),
    "apps.retry": kept("apps.retry", (b) => {
      state.available = state.available.map((a) => (a.name === b.name ? { ...a, state: "installing", error: "" } : a));
      return { name: b.name, state: "waiting" };
    }),
    "apps.install": kept("apps.install", (b) => {
      if (b.id === PAGER.id) state.installed = [...state.installed, { ...PAGER, origin: "home" }];
      return { name: "pager" };
    }),
    "apps.choose": kept("apps.choose", (b) => {
      const now = (a: App) => ({
        ...a,
        ...("agent" in b ? { opens_with_agent: b.agent } : {}),
        ...("on_task" in b ? { on_task: b.on_task } : {}),
      });
      state.installed = state.installed.map((a) => (a.name === b.app ? now(a) : a));
      return { ...("agent" in b ? { agent: b.agent } : {}), ...("on_task" in b ? { on_task: b.on_task } : {}) };
    }),
    "apps.uninstall": kept("apps.uninstall", (b) => {
      state.installed = state.installed.filter((a) => a.name !== b.name);
      return { name: b.name, how: "home" };
    }),
    "apps.decide": kept("apps.decide", (b) => {
      const r = state.requests.find((x) => x.id === b.id)!;
      state.requests = [];
      return { ...r, state: b.approve ? "approved" : "declined" };
    }),
  });
  return state;
}

const appsPage = (page: Page) => settings(page).locator("#part-apps");
const appRow = (page: Page, name: string) => appsPage(page).locator(`.ap-row[data-app="${name}"]`);
const dialog = (page: Page) => settings(page).getByRole("dialog");
const menuItem = (page: Page, name: string) => settings(page).getByRole("menuitem", { name });
const tabNames = (page: Page) => page.locator(".lay-tabs:visible .lay-tab .lay-name");

async function fromSettings(page: Page) {
  await openSettings(page, "manage-apps");
  await expect(appsPage(page)).toBeVisible();
}

test("the menu's Manage apps opens Settings' Apps in its dialog: every app, what agents get, its details", async ({
  page,
}) => {
  const state = await appsHome(page);
  await open(page);
  await fromSettings(page);
  await expect(page.locator("#about")).toBeHidden(); // the menu closed
  await expect(page.locator(".settings-dialog")).toBeVisible(); // over the page, in no tab
  await expect(tabNames(page).filter({ hasText: /^Settings$/ })).toHaveCount(0);
  await expect(settings(page).locator("#nav-apps")).toHaveAttribute("aria-selected", "true");
  const browser = appRow(page, "browser");
  await expect(browser).toContainText("Every agent of a group");
  await expect(browser).toContainText("19 tools");
  await expect(browser.locator(".ap-big")).toHaveText("≈8.9k tokens per agent"); // a large cost, marked
  await expect(browser.locator(".ap-badge.open")).toHaveText("4 open");
  await expect(appRow(page, "standup")).toContainText("1 tool");
  await expect(appRow(page, "standup").locator(".ap-badge.upd")).toHaveText("update"); // a newer commit
  await expect(appsPage(page).locator(".ap-row.broken")).toContainText("app.toml: panels: not a key here");
  await browser.click();
  const side = appsPage(page).locator(".ap-side");
  await expect(side.locator("h2")).toHaveText("Browser");
  await expect(side).toContainText("every agent of the group");
  // one Open, the way chosen under it: with an agent of its own (until the reader says not), or on its own
  await expect(side.getByRole("button", { name: /^Open/ })).toHaveCount(1);
  const opens = side.getByRole("group", { name: "How Browser opens" });
  await expect(opens.getByRole("button", { name: "With its own agent" })).toHaveAttribute("aria-pressed", "true");
  await opens.getByRole("button", { name: "On its own" }).click();
  await expect(opens.getByRole("button", { name: "On its own" })).toHaveAttribute("aria-pressed", "true");
  expect(state.asked.at(-1)).toEqual(["apps.choose", { app: "browser", agent: false }]);
  await expect(side).toContainText("A native web view over its panel, in the desktop app");
  await expect(side.locator(".ap-kv").last()).toContainText("demo3 open");
  await expect(side.locator(".ap-tools code")).toHaveCount(5);
  await side.getByRole("button", { name: "+14" }).click();
  await expect(side.locator(".ap-tools code")).toHaveCount(19);
  await side.getByRole("button", { name: "fewer" }).press("Escape"); // (in its frame: its details closed)
  await expect(side).toHaveCount(0);
  await appsPage(page).getByLabel("Search apps").fill("standup_today"); // its tools are searched too
  await expect(appsPage(page).locator(".ap-row")).toHaveCount(1);
});

test("the search box keeps its caret where it is typed, though the page is drawn again on each key", async ({
  page,
}) => {
  await appsHome(page);
  await open(page);
  await fromSettings(page);
  const search = appsPage(page).getByLabel("Search apps");
  await search.fill("brwser");
  // its start (not by Home: on a Mac, Firefox leaves the caret where it is, as the system's own text boxes do)
  await search.evaluate((e: HTMLInputElement) => e.setSelectionRange(0, 0));
  await search.press("ArrowRight");
  await search.press("ArrowRight");
  await search.pressSequentially("o"); // mid-word: "brwser" made "browser"
  await expect(appsPage(page).getByLabel("Search apps")).toHaveValue("browser");
  expect(
    await appsPage(page)
      .getByLabel("Search apps")
      .evaluate((e: HTMLInputElement) => e.selectionStart),
  ).toBe(3);
  await expect(appsPage(page).locator(".ap-row")).toHaveCount(1);
});

test('an app\'s details say how it opens, and nothing of a "+" adding it to a task (DESIGN.md step 44)', async ({
  page,
}) => {
  await appsHome(page);
  await open(page);
  await fromSettings(page);
  await appRow(page, "browser").click();
  const side = appsPage(page).locator(".ap-side");
  await expect(side.getByRole("group", { name: "How Browser opens" })).toBeVisible();
  await expect(side.getByRole("group", { name: /What \+ on an actor or a task does/ })).toHaveCount(0);
  await expect(side.locator(".ap-on-task")).toHaveCount(0);
});

test("the executor's details choose no executor for every agent: each agent is started with its own", async ({
  page,
}) => {
  const state = await appsHome(page);
  state.installed = [...state.installed, EXECUTOR];
  await open(page);
  await fromSettings(page);
  await appRow(page, "executor").click();
  const side = appsPage(page).locator(".ap-side");
  await expect(side.getByText("runs agents' commands and file tools on its machine")).toBeVisible();
  await expect(side.getByRole("group", { name: "Give every agent a local executor" })).toHaveCount(0);
  await expect(side.locator(".ap-every-agent")).toHaveCount(0);
});

test("a new tab's Apps… opens Settings' Apps over the page, the tab as it was; opened again, the same dialog", async ({
  page,
}) => {
  await appsHome(page);
  await open(page);
  await page.locator(".lay-tab-add:visible").click();
  const names = await tabNames(page).allTextContents();
  await launcher(page).locator(".nt-app.manage").click(); // (the Launcher's: its link to the apps)
  await expect(appsPage(page)).toBeVisible();
  await expect(tabNames(page)).toHaveText(names); // the new tab left a new tab
  await page.keyboard.press("Escape"); // (closed: Esc in Settings' frame, handed the page)
  await expect(settingsPane(page)).toBeHidden();
  await fromSettings(page);
  await expect(tabNames(page)).toHaveText(names);
  await expect(settingsPane(page)).toHaveCount(1);
});

test("installing from a folder: checked, then asked with what it may do; Cancel discards it", async ({ page }) => {
  const state = await appsHome(page);
  await open(page);
  await fromSettings(page);
  await appsPage(page).getByRole("button", { name: "+ Install from a folder or git URL…" }).click();
  await dialog(page).getByLabel("Folder or git URL").fill("/work/pager");
  await dialog(page).getByRole("button", { name: "Check" }).click();
  await expect(dialog(page).locator("h2")).toHaveText("Install Pager?");
  await expect(dialog(page)).toContainText("Run its own process on this computer");
  await expect(dialog(page)).toContainText("Sending you notifications");
  await expect(dialog(page)).toContainText("1 tool, ≈100 tokens per agent");
  await expect(dialog(page)).toContainText("Every agent of the group, when it next starts");
  await expect(dialog(page).locator(".ap-warn")).toContainText("Only install apps you trust");
  await dialog(page).getByRole("button", { name: "Cancel" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(state.asked.map(([p]) => p)).toEqual(["apps.stage", "apps.discard"]); // staged, then discarded
  await appsPage(page).getByRole("button", { name: "+ Install from a folder or git URL…" }).click();
  await dialog(page).getByLabel("Folder or git URL").fill("/work/pager");
  await dialog(page).getByLabel("Folder or git URL").press("Enter");
  await dialog(page).getByRole("button", { name: "Install" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(state.asked.at(-1)).toEqual(["apps.install", { id: PAGER.id }]);
  await expect(appsPage(page).locator(".ap-note")).toContainText("Installed Pager. Agents get its tools");
  await expect(appRow(page, "pager")).toHaveClass(/sel/); // shown, its details beside the list
});

test("an app uninstalled: its windows said, its data kept unless ticked", async ({ page }) => {
  const state = await appsHome(page);
  await open(page);
  await fromSettings(page);
  await appRow(page, "browser").locator(".ap-more").click();
  await menuItem(page, "Uninstall…").click();
  await expect(dialog(page)).toContainText("Its 4 open windows close (demo 3, other 1).");
  await dialog(page)
    .getByLabel(/Also delete its data/)
    .check();
  await dialog(page).getByRole("button", { name: "Uninstall" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(state.asked.at(-1)).toEqual(["apps.uninstall", { name: "browser", data: true }]);
  await expect(appsPage(page).locator(".ap-note")).toContainText("Uninstalled Browser. Its data was deleted.");
  await expect(appRow(page, "browser")).toHaveCount(0);
});

test("an app a new home installs in the background: said installing, then why it failed, retried, then installed", async ({
  page,
}) => {
  const state = await appsHome(page);
  await open(page);
  await fromSettings(page);
  const news = appRow(page, "paper_news");
  await expect(news.locator(".ap-badge.upd")).toHaveText("installing…");
  await expect(news.getByRole("button", { name: "Installing…" })).toBeDisabled();
  await expect(news).toContainText("comes with a new home");
  // its clone failed: why, read again as the page looks while one is being installed
  const why =
    "no access to https://github.com/ai-lighthouse-project/lighthouse-paper-news: the repository is private or gone";
  state.available = state.available.map((a) => ({ ...a, state: "failed", error: why }));
  await expect(news.locator(".ap-badge.bad")).toHaveText("couldn't install");
  await expect(news.locator(".ap-desc")).toHaveText(why);
  await news.getByRole("button", { name: "Retry" }).click();
  expect(state.asked.at(-1)).toEqual(["apps.retry", { name: "paper_news" }]);
  await expect(dialog(page)).toHaveCount(0); // installed as the first run installs it: not asked
  await expect(news.locator(".ap-badge.upd")).toHaveText("installing…");
  // installed: in the list of those installed, gone from those to install
  state.available = [];
  state.installed = [...state.installed, { ...STANDUP, name: "paper_news", label: "Paper news", source: NEWS.source }];
  await expect(appRow(page, "paper_news")).toHaveCount(1);
  await expect(appsPage(page).locator(".ap-sec").nth(1)).toContainText("Available to install");
  await expect(appsPage(page).locator(".ap-rows").nth(1)).toContainText("Nothing else to install yet.");
});

test("an app from git with a newer commit: Update says only what changes, then updates it in place", async ({
  page,
}) => {
  const state = await appsHome(page);
  await open(page);
  await fromSettings(page);
  await appRow(page, "standup").locator(".ap-more").click();
  await menuItem(page, "Update…").click();
  await expect(dialog(page).locator("h2")).toHaveText("Update Standup to 0.5.0?");
  await expect(dialog(page)).toContainText("New tool: standup_post");
  await dialog(page).getByRole("button", { name: "Update" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(state.asked.at(-1)).toEqual(["apps.install", { id: "b".repeat(32), update: true }]);
});

test("an agent's request to install an app: the page opens Settings at it, put to the reader, answered", async ({
  page,
}) => {
  const state = await appsHome(page);
  const request = {
    id: "r1",
    actor: "c1",
    gatherer: "demo",
    who: "Parser fixes (demo)",
    op: "install",
    args: { id: PAGER.id },
    about: PAGER,
    state: "waiting",
    said: "",
    at: 1,
  };
  state.requests = [request];
  // the home lists it, as the agent's `ag apps install` made it (app_requests.py): the page's first home
  (await pageHomeRouted(page)).change.push((home) => ({ ...home, app_requests: [request] }));
  await open(page);
  await expect(settingsPane(page)).toHaveCount(1); // opened by the page, at the request
  await expect(dialog(page).locator("h2")).toHaveText("Parser fixes (demo) asks to install Pager");
  await expect(dialog(page)).toContainText("Sending you notifications"); // what it may do, as an install says it
  await dialog(page).getByRole("button", { name: "Install" }).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(state.asked.at(-1)).toEqual(["apps.decide", { id: "r1", approve: true }]);
});

test("an app's details open it: put in the group at work last, then shown as a click on its row shows it", async ({
  page,
  request,
}) => {
  await open(page); // (the apps as the home has them: Notepad, Scribe, Shelf)
  await fromSettings(page);
  await appRow(page, "notepad").click();
  await appsPage(page)
    .locator(".ap-side")
    .getByRole("button", { name: /^Open (a )?Notepad$/ })
    .click();
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane).toBeVisible(); // in a tab of its own, Settings' dialog closed
  await expect(settingsPane(page)).toBeHidden();
  await expect(page.locator(".settings-dialog")).toBeHidden();
  await expect(page.locator(".lay-tabs:visible .lay-tab[aria-selected=true]")).not.toContainText("Settings");
  await expect(appsPage(page).locator(".ap-note")).toHaveCount(0); // nothing said: opened
  const src = new URL((await pane.locator("iframe").getAttribute("src")) || "").searchParams;
  expect(src.get("gatherer")).toBe(GATHERER); // in the group at work last: Settings' own is none
  const id = src.get("instance");
  expect((await request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } })).ok()).toBe(true);
});
