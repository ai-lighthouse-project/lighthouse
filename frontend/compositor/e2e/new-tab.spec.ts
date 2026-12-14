// A NEW TAB's page (the Launcher's: apps/launcher, the new_tab slot): "+" on the tabs' bar, or ⌃T (⌘T in the ag app),
// opens a tab showing a message box for a new actor -- Enter starts one where its line says (In: a folder of the list,
// or its top; Group: the group it starts in, the place's or another, or on its own; a directory; a harness), what was
// typed its first message, in this tab -- and the apps to open in it instead. Where it goes to start with: the place
// last started in. What is typed is kept with the tab: left with
// something typed, the tab stays, and a task clicked in the list goes in a tab of its own. ⌃W closes the tab shown; the
// only one, emptied, is a new tab again.
import type { Page } from "@playwright/test";
import { appFrame, chat, expect, galaxiaHeld, galaxiaRouted, homeStill, pageHomeRouted, PASS, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { launcher, launcherAs, newTabBox } from "./launcher";
import { withViews } from "./list-tree";
import { panelRouted } from "./panel-as";
import { side } from "./sidebar";

type Agent = { channel: string; harness?: string; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };
type Home = Record<string, unknown> & { gatherers: Group[] };
const STARTED = "a1012e00-0000-4000-8000-0000000000e1";
/** A folder "fixes" in the test group's folder (what starts in it, the test group's): its parent set as the home has it. */
const FOLDER = { id: 7, name: "fixes", closed: null };
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const page_ = newTabBox;
const box = (page: Page) => launcher(page).getByRole("textbox", { name: "Message a new actor" });
const chip = (page: Page, which: "in" | "group" | "dir" | "on") =>
  launcher(page).locator(`.nt-chip[data-pop="nt:${which}"] .val`);
const chipButton = (page: Page, which: "in" | "group" | "dir" | "on") =>
  launcher(page).locator(`.nt-chip[data-pop="nt:${which}"]`);
const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const menuItem = (page: Page, text: string) =>
  launcher(page)
    .locator(".row-menu[role=menu] [role=menuitem]")
    .filter({ has: launcher(page).locator(".nm", { hasText: new RegExp(`^${text}$`) }) });

// The page on a Mac (where ⌃T and ⌃W are the page's); the server's home -- as the page reads it and as the Launcher and
// the list follow it -- with both harnesses running, every actor in /work/demo, a folder "fixes" in the test group's
// folder, on the home's one database (`merged`) or not. Once started, the new actor is listed: in demo (filed in fixes),
// or on its own (at the list's top). Each call a start makes, kept (`asked`), and the Launcher's connection as routed
// (`routed`).
async function newTabHome(page: Page, merged = false) {
  await page.addInitScript(() => Object.defineProperty(Navigator.prototype, "platform", { get: () => "MacIntel" }));
  const state = { started: "", harness: "" };
  const asked: { path: string; body: Record<string, unknown> }[] = [];
  let tree = {}; // (the tree as the home was last made: what tree.move answers, the new actor filed in fixes)
  const fixes = (home: Home, filed: boolean) =>
    withViews(home, (had) => {
      const own = had.tree.folders.find((f) => f.name === GATHERER)?.id ?? null;
      return {
        tree: {
          folders: [...had.tree.folders.filter((f) => f.id !== FOLDER.id), { ...FOLDER, parent: own }],
          filed: filed ? { ...had.tree.filed, [STARTED]: FOLDER.id } : had.tree.filed,
        },
      };
    });
  const made = (home: Home): Home => {
    const demo = home.gatherers.find((x: Group) => x.name === GATHERER) as Group;
    for (const a of demo.agents) a.cwd = "/work/demo";
    home.harnesses = ["claude", "codex"];
    const info = home.harness_info as Record<string, Record<string, unknown>>;
    for (const h of home.harnesses as string[]) info[h] = { ...info[h], runs: true };
    fixes(home, state.started === "group");
    tree = { nodes: home.nodes, items: home.items };
    if (state.started) {
      const claude = demo.agents.find((a) => a.harness === "claude")!;
      const gname = state.started === "alone" ? `self:${STARTED}` : GATHERER;
      const fresh = {
        ...claude,
        channel: STARTED,
        harness: state.harness,
        status: "idle",
        last_user_message: null,
        name: null,
        last: null,
        chattable: true,
        session: {
          session_id: STARTED,
          gatherer: gname,
          harness: state.harness,
          status: "idle",
          terminal: false,
          cwd: "/work/demo",
          created_at: "2030-01-01T00:00:00Z",
        },
      };
      if (state.started === "alone")
        home.gatherers.push({
          ...demo,
          name: gname,
          alone: true,
          agents: [fresh],
          title: undefined,
          became: undefined,
        });
      else demo.agents.push(fresh);
    }
    home.merged = merged;
    return home;
  };
  (await pageHomeRouted(page)).change.push((h) => made(h as Home));
  await homeStill(page);
  const list = await panelRouted(page, "sidebar"); // (and as the list follows it: the Sidebar's)
  list.change.push((h) => made(h as Home));
  // (started, filed and its first message sent over the Launcher's own connection: agents.create, tree.move,
  // agents.send)
  const routed = await launcherAs(page, {
    home: (h) => {
      const home = h as Home;
      const demo = home.gatherers.find((g) => g.name === GATHERER);
      const recent = { channel: CLAUDE, cwd: "/work/demo", last: 1, harness: "claude" };
      if (!demo) home.gatherers.push({ name: GATHERER, agents: [recent] });
      else if (!demo.agents.length) demo.agents.push(recent);
      return made({ ...home, start_group: GATHERER });
    },
    answers: {
      "agents.create": (body) => {
        asked.push({ path: "sessions", body });
        state.started = body.alone ? "alone" : "group";
        state.harness = String(body.harness);
        const gatherer = body.alone ? `self:${STARTED}` : String(body.group);
        return { session_id: STARTED, gatherer, harness: body.harness, cwd: body.cwd };
      },
      "tree.move": (body) => {
        asked.push({ path: "folders", body });
        routed.again(); // (the home as it is now: the actor in its folder)
        list.again();
        return fixes({ ...tree } as Home, true); // (the tree after it)
      },
      "agents.send": (body) => {
        asked.push({ path: "send", body });
        routed.again();
        list.again();
        return { channel: body.channel, queued: false, terminal: false };
      },
    },
  });
  return { asked, routed };
}

test("a new tab opens and sends while the full workspace is unavailable", async ({ page }) => {
  const { asked } = await newTabHome(page);
  let release = () => {};
  const pending = new Promise<void>((resolve) => (release = resolve));
  const held = await galaxiaHeld(page, (call) => (call === "home.watch" || call === "home.read" ? pending : false));
  try {
    await page.goto("/");
    const start = Date.now();
    await page.getByRole("button", { name: "New tab", exact: true }).click();
    await expect(box(page)).toBeFocused({ timeout: 3000 });
    console.log(`New Tab accepted input in ${Date.now() - start} ms with the workspace request held`);
    await box(page).fill("Send before the workspace arrives");
    await expect(chip(page, "on")).toHaveText("Claude Code");
    await box(page).press("Enter");
    await expect.poll(() => asked.map((x) => x.path)).toEqual(["sessions", "send"]);
    await expect(page_(page)).toHaveCount(0);
    await expect
      .poll(() => held.made("requests.stream").some(({ path }) => path === `chat/${STARTED}/watch`))
      .toBe(true);
    await expect(page.locator("#main.stale")).toBeAttached();
    expect(held.made("home.read")).toHaveLength(0);
  } finally {
    release();
  }
  await expect(page.locator("#main.stale")).toHaveCount(0);
  await expect(side(page).locator(`#agents .agent[data-key="${GATHERER}/${STARTED}"] .a-main`)).toHaveAttribute(
    "aria-current",
    "true",
  );
  await expect(page_(page)).toHaveCount(0);
});

test("a remembered folder and a selected remote executor survive failure and retry before workspace loads", async ({
  page,
}) => {
  const { asked } = await newTabHome(page);
  await page.addInitScript((folder) => {
    localStorage.setItem("ag-platform-start-place", JSON.stringify({ g: "demo", folder }));
  }, FOLDER.id);
  const routed = await panelRouted(page, "launcher");
  routed.replies.push((call, _args, value) =>
    call === "home.launch_options"
      ? {
          ...(value as Home),
          gatherers: [...(value as Home).gatherers, { name: "another", agents: [] }],
          launch_instances: [{ id: "peer", name: "Remote client", machine: "vm", up: true }],
        }
      : value,
  );
  let staging = 0;
  routed.answers["agents.stage_images"] = () => {
    if (++staging === 1) throw Error("Remote client unavailable");
    return { text: "Read [Image: /remote/uploads/shot.png]" };
  };
  let release = () => {};
  const pending = new Promise<void>((resolve) => (release = resolve));
  const held = await galaxiaHeld(page, (call) => (call === "home.watch" || call === "home.read" ? pending : false));
  try {
    await page.goto("/");
    await page.getByRole("button", { name: "New tab", exact: true }).click();
    await expect(chip(page, "in")).toHaveText("demo › fixes");
    await expect(chip(page, "group")).toHaveText(GATHERER);

    // An explicit choice overrides the remembered filing folder for this send.
    await chipButton(page, "in").click();
    await menuItem(page, "Top of the list").click();
    await expect(chip(page, "in")).toHaveText("Top of the list");
    await chipButton(page, "group").click();
    await menuItem(page, "another").click();
    await expect(chip(page, "group")).toHaveText("another");
    await launcher(page).locator('.nt-chip[data-pop="nt:machine"]').click();
    await menuItem(page, "Remote client · vm").click();

    const draft = "Read [Image: /origin/uploads/draft-shot.png]";
    await box(page).fill(draft);
    await box(page).press("Enter");
    await expect(launcher(page).getByRole("alert")).toContainText("Remote client unavailable");
    await expect(box(page)).toHaveValue(draft);
    expect(asked).toEqual([]);
    expect(routed.calls.find(({ call }) => call === "agents.stage_images")?.args).toMatchObject({
      group: "another",
      machine: "galaxia:peer",
    });

    await chipButton(page, "in").click();
    await menuItem(page, "fixes").click();
    await expect(chip(page, "group")).toHaveText(GATHERER);
    await box(page).press("Enter");
    await expect
      .poll(() => asked)
      .toEqual([
        { path: "sessions", body: { group: GATHERER, cwd: "~", harness: "claude", machine: "galaxia:peer" } },
        { path: "folders", body: { to: `folder:${FOLDER.id}`, items: [STARTED], group: GATHERER } },
        { path: "send", body: { channel: STARTED, group: GATHERER, text: "Read [Image: /remote/uploads/shot.png]" } },
      ]);
    await expect(page_(page)).toHaveCount(0);
    expect(held.made("home.read")).toHaveLength(0);
  } finally {
    release();
  }
  await expect(page_(page)).toHaveCount(0);
});

test("+ opens a new tab: Enter starts an actor where its line says, what was typed its first message, in this tab", async ({
  page,
}) => {
  const { asked } = await newTabHome(page);
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await expect(tabs(page)).toHaveCount(2);
  await expect(box(page)).toBeFocused();
  // nothing started yet: at the list's top, in the group of the actor last shown
  await expect(chip(page, "in")).toHaveText("Top of the list");
  await expect(chip(page, "group")).toHaveText(GATHERER);
  await expect(chip(page, "dir")).toHaveText("/work/demo"); // its latest active actor's
  await expect(chip(page, "on")).toHaveText("Claude Code");
  await expect(launcher(page).locator(".nt-app", { hasText: "Notepad" })).toBeVisible();
  await chipButton(page, "group").click();
  await expect(menuItem(page, GATHERER)).toHaveCount(1);
  await expect(menuItem(page, "On its own")).toHaveCount(0); // a database per gatherer: no actor on its own
  await page.keyboard.press("Escape");
  await chipButton(page, "in").click();
  await expect(menuItem(page, "Top of the list")).toHaveCount(1);
  await menuItem(page, "fixes").click(); // a folder in the test group's
  await expect(chip(page, "in")).toHaveText(`${GATHERER} › fixes`);
  await expect(chip(page, "group")).toHaveText(GATHERER); // what starts in it: its parent's setting
  await chipButton(page, "on").click();
  await menuItem(page, "Codex").click();
  await expect(chip(page, "on")).toHaveText("Codex");
  await box(page).fill("Look at the parser");
  await box(page).press("Enter");
  await expect.poll(() => asked.map((x) => x.path)).toEqual(["sessions", "folders", "send"]);
  expect(asked[0].body).toEqual({
    group: GATHERER,
    cwd: "/work/demo",
    harness: "codex",
    initial_folder: `folder:${FOLDER.id}`,
  });
  expect(asked[1].body).toEqual({ to: `folder:${FOLDER.id}`, items: [STARTED], group: GATHERER });
  expect(asked[2].body).toEqual({ channel: STARTED, text: "Look at the parser", group: GATHERER });
  await expect(page_(page)).toHaveCount(0); // the tab shows the actor now
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true");
  await page.locator(".lay-tab-add").click(); // the next new tab: where the last one started, on the default harness
  await expect(chip(page, "in")).toHaveText(`${GATHERER} › fixes`);
  await expect(chip(page, "on")).toHaveText("Claude Code"); // (step 25: the home's, as "+ Agent" starts)
  // kept by the page, for every start box of it (layout.set_start), not in the Launcher's own frame's storage: the
  // folder alone, its group the one it gives
  expect(
    await page.evaluate(() => ["place", "harness"].map((k) => localStorage.getItem(`ag-platform-start-${k}`))),
  ).toEqual([JSON.stringify({ folder: FOLDER.id }), null]);
});

test("an image chosen in New Tab is saved in its draft and sent with the first message", async ({ page }) => {
  const { asked } = await newTabHome(page);
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();

  const chooser = page.waitForEvent("filechooser");
  await launcher(page).getByRole("button", { name: "Attach image" }).click();
  await (
    await chooser
  ).setFiles({
    name: "shot.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg==",
      "base64",
    ),
  });
  const tag = /^\[Image: .*\/uploads\/draft-[\w-]+-[\da-f]+\.png\] $/;
  await expect(box(page)).toHaveValue(tag);
  const draft = await box(page).inputValue();

  await tabs(page).first().click();
  await tabs(page).nth(1).click();
  await expect(box(page)).toHaveValue(draft);
  await page.reload();
  await expect(box(page)).toHaveValue(draft);
  await box(page).press("Enter");
  await expect
    .poll(() => asked.find((call) => call.path === "send")?.body)
    .toEqual({
      channel: STARTED,
      text: draft.trim(),
      group: GATHERER,
    });
});

test("an upload that finishes in another tab updates only the original draft", async ({ page }) => {
  const { routed } = await newTabHome(page);
  const path = "/tmp/uploads/shot.png";
  const draft = "[Image: " + path + "] ";
  let finish: (() => void) | undefined;
  (await panelRouted(page, "launcher")).takers.push((call, _args, go) => {
    if (call !== "agents.upload") return false;
    finish = () => go.answer({ path });
    return true;
  });

  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await launcher(page)
    .locator("input[type=file]")
    .setInputFiles({
      name: "shot.png",
      mimeType: "image/png",
      buffer: Buffer.from([137, 80, 78, 71]),
    });
  await expect.poll(() => !!finish).toBe(true);
  await tabs(page).first().click();
  await page.locator(".lay-tab-add").click();
  await expect(box(page)).toHaveValue("");

  finish!();
  await expect(launcher(page).getByRole("button", { name: "Attach image" })).toBeEnabled();
  await expect(box(page)).toHaveValue("");
  expect(routed.calls.filter((call) => call.call === "agents.create")).toHaveLength(0);

  await tabs(page).filter({ hasText: "New tab" }).last().click();
  await expect(box(page)).toHaveValue(draft);
});

test("a launch fills its New Tab even if another tab is selected before startup returns", async ({ page }) => {
  const { asked } = await newTabHome(page);
  const routed = await panelRouted(page, "launcher");
  const create = routed.answers["agents.create"];
  routed.answers["agents.create"] = () => PASS;
  let finish: (() => void) | undefined;
  routed.takers.push((call, args, go) => {
    if (call !== "agents.create") return false;
    finish = () => go.answer(create(args));
    return true;
  });

  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await box(page).fill("Open only in this tab");
  await box(page).press("Enter");
  await expect.poll(() => !!finish).toBe(true);
  await tabs(page).first().click();
  await expect(tabs(page).first()).toHaveAttribute("aria-selected", "true");

  finish!();
  await expect.poll(() => asked.map((x) => x.path)).toEqual(["sessions", "send"]);
  await expect(tabs(page).nth(1)).not.toContainText("New tab");
  await expect(tabs(page)).toHaveCount(2);
  await expect(tabs(page).first()).toHaveAttribute("aria-selected", "true");

  await tabs(page).nth(1).click();
  await expect(side(page).locator(`#agents .agent[data-key="${GATHERER}/${STARTED}"] .a-main`)).toHaveAttribute(
    "aria-current",
    "true",
  );
  await expect(page_(page)).toHaveCount(0);
});

test("keeps the Launcher visible until the first Chat view is ready", async ({ page }) => {
  await newTabHome(page);
  const routed = await galaxiaRouted(page);
  let showChat: (() => void) | undefined;
  routed.calls.push((call, args, go) => {
    if (call !== "requests.stream" || args.path !== `chat/${STARTED}/watch`) return false;
    showChat = () =>
      go.stream({
        head: {
          view: {
            turns: [],
            opening: null,
            current: { state: "idle", turn: null },
            waiting: [{ text: "Start in this tab", cid: "test-send", how: "chat" }],
          },
        },
      });
    return true;
  });
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await box(page).fill("Start in this tab");
  await box(page).press("Enter");
  await expect.poll(() => !!showChat).toBe(true);

  const cover = page.locator(".work > .lay-empty.slotted");
  try {
    await expect(chat(page).getByText("Loading…", { exact: true })).toHaveCount(1);
    await expect(cover).toBeVisible();
    await expect(cover.frameLocator("iframe.app-frame").getByText("Starting…", { exact: true })).toBeVisible();
    await expect(cover).toHaveCSS("z-index", "4");
  } finally {
    showChat!();
  }
  await expect(cover).toBeHidden({ timeout: 1000 });
  await expect(chat(page).getByText("Start in this tab", { exact: true })).toBeVisible();
});

test("a new tab starts where the page's start pick says, on the home's default harness -- not a harness kept before", async ({
  page,
}) => {
  await newTabHome(page);
  await page.addInitScript(
    ([g, folder]) => {
      // (as the page kept it before step 35: a group and a folder of it -- read as the folder)
      localStorage.setItem("ag-platform-start-place", JSON.stringify({ g, folder }));
      localStorage.setItem("ag-platform-start-harness", JSON.stringify("codex"));
    },
    [GATHERER, FOLDER.id] as const,
  );
  await open(page);
  await page.locator(".lay-tab-add").click();
  await expect(chip(page, "in")).toHaveText(`${GATHERER} › fixes`);
  await expect(chip(page, "group")).toHaveText(GATHERER);
  await expect(chip(page, "on")).toHaveText("Claude Code");
});

test("on the home's one database, a new tab starts an actor on its own, on any harness", async ({ page }) => {
  const { asked } = await newTabHome(page, true);
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await chipButton(page, "group").click();
  await menuItem(page, "On its own").click();
  await expect(chip(page, "group")).toHaveText("On its own");
  await expect(chip(page, "in")).toHaveText("Top of the list");
  await expect(chip(page, "on")).toHaveText("Claude Code");
  await chip(page, "on").click(); // Codex too: its session is kept under the platform's id from its start
  await menuItem(page, "Codex").click();
  await expect(chip(page, "on")).toHaveText("Codex");
  await expect(launcher(page).locator(".nt-app").first()).toBeDisabled(); // apps open in a group
  await box(page).fill("Something of its own");
  await box(page).press("Enter");
  await expect.poll(() => asked.map((x) => x.path)).toEqual(["sessions", "send"]); // filed in no folder
  expect(asked[0].body).toEqual({ group: GATHERER, cwd: "/work/demo", harness: "codex", alone: true });
  // listed at the list's top, in no folder
  const alone = side(page).locator(`#agents .agent[data-key="self:${STARTED}/${STARTED}"]`);
  await expect(alone).toHaveCount(1);
  await expect(side(page).locator(`#agents .f-kids .agent[data-key="self:${STARTED}/${STARTED}"]`)).toHaveCount(0);
});

test("⌃T opens a new tab, its box in focus; ⌃W closes the tab shown -- the only one emptied, a new tab", async ({
  page,
}) => {
  await newTabHome(page);
  await open(page);
  await row(page, CLAUDE).click();
  await expect(tabs(page)).toHaveCount(1);
  await page.keyboard.press("Control+t");
  await expect(tabs(page)).toHaveCount(2);
  await expect(box(page)).toBeFocused();
  await page.keyboard.press("Control+t"); // a new tab's page shown already: its box, no other
  await expect(tabs(page)).toHaveCount(2);
  await page.keyboard.press("Control+w"); // from its box: the tab closed, Claude's shown
  await expect(tabs(page)).toHaveCount(1);
  await expect(row(page, CLAUDE).locator(".a-main")).toHaveAttribute("aria-current", "true");
  await expect(page_(page)).toHaveCount(0);
  await page.keyboard.press("Control+w"); // the only tab: emptied, Claude kept as it was (open nowhere now)
  await expect(tabs(page)).toHaveCount(1);
  await expect(page_(page)).toHaveCount(1);
  await expect(box(page)).toBeFocused();
  await row(page, CLAUDE).click(); // into the tab showing nothing
  await expect(tabs(page)).toHaveCount(1);
  await expect(page_(page)).toHaveCount(0);
});

test("what a new tab's box holds is kept with it: a task clicked goes in a tab of its own, and the tab stays", async ({
  page,
}) => {
  await newTabHome(page);
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await box(page).fill("half a thought");
  await row(page, CODEX).click(); // open nowhere: a tab of its own, not this one
  await expect(tabs(page)).toHaveCount(3);
  await expect(tabs(page).nth(2)).toHaveAttribute("aria-selected", "true");
  await expect(tabs(page).nth(1)).toContainText("New tab");
  await tabs(page).nth(1).click();
  await expect(box(page)).toHaveValue("half a thought");
  await page.reload(); // kept in this browser, with the tabs
  await expect(side(page).locator("#agents")).toContainText(GATHERER);
  await expect(box(page)).toHaveValue("half a thought");
});

test("a new tab's app opens in it, in the group its line says", async ({ page }) => {
  await newTabHome(page);
  await open(page);
  await row(page, CLAUDE).click();
  await page.locator(".lay-tab-add").click();
  await launcher(page).locator(".nt-app", { hasText: "Notepad" }).click();
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane).toHaveCount(1);
  await expect(page_(page)).toHaveCount(0);
  await expect(tabs(page)).toHaveCount(2); // in this tab
  await expect(tabs(page).nth(1)).toHaveAttribute("aria-selected", "true");
});

test("a new tab's page is one frame, never loaded again: the same after Settings' page has had its box", async ({
  page,
}) => {
  await newTabHome(page);
  await open(page);
  await page.locator(".lay-tab-add").click();
  await expect(box(page)).toBeFocused();
  const frame = appFrame(page, "launcher")!;
  await frame.evaluate(() => Object.assign(window, { kept: "the same document" }));
  await launcher(page).locator(".nt-app.manage").click(); // the apps installed: Settings' Apps, in this tab
  await expect(page.locator(".work > .lay-empty.st:not([hidden]) > .settings-pane:not([hidden])")).toBeVisible();
  await expect(page.locator(".work > .lay-empty > .app-pane[data-app=launcher]")).toBeHidden(); // kept in its box
  await page.locator(".lay-tab-add").click();
  await expect(box(page)).toBeFocused();
  expect(await frame.evaluate(() => (window as unknown as { kept?: string }).kept)).toBe("the same document");
});
