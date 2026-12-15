// The list head's "+" (the Sidebar's, as a folder's "+" is -- sidebar-starts.spec.ts): what starts at the list's top
// gets the home's start group (step 35); with none of the home's groups that (the test home's, "default"), on the home's
// one database its menu's Agent opens a box for an actor on its own and its Coordinator agent one over everything; its
// apps after its agents, each on its own -- one with no agent opened in a group of one of its own, one with an agent of
// its own started there with it -- each listed at the list's top, on its own. With the start group one of the home's
// groups, the "+" is that group's: its Agent starts one in it, at the list's top.
import { CLAUDE, GATHERER } from "./home";
import { folderLine, openSidebar, side, sideBox, sideMenu, sidePopup, sidebarAs, sidebarHeld, SIDE } from "./sidebar";
import { menuItem, moreOf, options, pick, startable, type Group, type Home } from "./sidebar-starts-kit";
import { expect, homeAs, oneProcess, test } from "./test";

oneProcess(); // (Esc in a popup of the Sidebar's, which closes it: e2e/test.ts)

test("on the home's one database, with no start group among its groups, the Sidebar's head + is a folder's: its menu's Agent opens a box for an agent on its own, its Coordinator agent one over everything", async ({
  page,
}) => {
  const started = "a1012e00-0000-4000-8000-0000000000f3";
  const state = { started: false };
  const asked: Record<string, unknown>[] = [];
  const routed = await sidebarAs(page, {
    home: startable("/work/demo", ["claude", "codex"], (home) => {
      home.merged = true;
      if (!state.started) return;
      const demo = (home.gatherers as Group[]).find((g) => g.name === GATHERER)!;
      const claude = demo.agents.find((a) => a.harness === "claude")!;
      const fresh = { ...claude, channel: started, status: "idle", last_user_message: null, name: null, last: null };
      (home.gatherers as Group[]).push({ ...demo, name: `self:${started}`, alone: true, agents: [fresh] });
    }),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        state.started = true;
        return { session_id: started, gatherer: `self:${started}`, harness: "claude" };
      },
    },
  });
  const held = await sidebarHeld(page, ["layout.set_start"]);
  await openSidebar(page);
  const lone = side(page).locator(`#agents > .agent[data-key="self:${started}/${started}"]`); // its row once started
  await expect(side(page).locator('#agents .agent[data-key^="self:"]')).toHaveCount(0);
  const plus = side(page).getByRole("button", { name: "New agent", exact: true });
  await expect(plus).toHaveAttribute("title", "New agent outside every group");
  await expect(side(page).locator("#agents .aside-head .act.crew")).toHaveCount(0); // its coordinator agent: in the menu
  await expect(plus).toHaveClass(/\bnew-more\b/); // a folder's "+", in look: the "+" icon alone
  await expect(plus).toHaveText("");
  await plus.click();
  await expect(sideMenu(page).locator(".hd")).toContainText("New agent outside every group"); // and in use: its menu
  const lines = sideMenu(page).locator("[role=menuitem] .nm");
  await expect(lines.nth(0)).toHaveText("Agent");
  await expect(lines).toHaveText(["Agent", "Coordinator agent"]);
  // their faces as a folder's "+" has them: the avatar one started on its own is given (the home's next_avatar_alone),
  // the coordinator agent's in its hexagon -- not a harness's mark
  const avatar = /\/avatars\/[a-z0-9_-]+\/[a-z0-9_-]+\.svg$/;
  await expect(menuItem(page, "Agent").locator(".nx img")).toHaveAttribute("src", avatar);
  await expect(sideMenu(page).getByRole("group", { name: "Coordinator agent" }).locator(".nx img")).toHaveAttribute(
    "src",
    /\/avatars\/[a-z0-9_-]+\/[a-z0-9_-]+\.svg\?frame=hexagon$/,
  );
  await expect(options(page, "Harness")).toHaveText(["Claude Code", "Codex"]);
  // (34b) nothing besides this Lighthouse to run on, and no group to pick for one on its own: no "…", no row
  await expect(moreOf(page)).toHaveCount(0);
  await expect(pick(page, "Runs on")).toHaveCount(0);
  await menuItem(page, "Agent").click(); // the box asks the directory first, as with no directory known
  const box = sideBox(page);
  await expect(box.locator(".head")).toHaveText("New agent on its own");
  await expect(box).toHaveClass(/alone-box/);
  await expect(box.getByRole("textbox", { name: "Working directory" })).toHaveValue("/work/demo");
  await expect(box.locator("button.go")).toHaveCount(2); // each harness that runs here
  await expect(box.locator("button.go").nth(0)).toContainText("Claude Code");
  await expect(box.locator("button.go").nth(1)).toContainText("Codex");
  await expect(box.locator(".note")).toHaveText(["Shares context with no group."]);
  const frame = (await page.locator(SIDE).boundingBox())!,
    b = (await plus.boundingBox())!,
    at = (await sidePopup(page).boundingBox())!;
  expect(at.y).toBeGreaterThanOrEqual(b.y + b.height); // below its button
  expect(at.x + at.width).toBeGreaterThan(frame.x + frame.width); // past the column's edge
  await expect(plus).toHaveAttribute("aria-expanded", "true");
  await box.locator("button.go", { hasText: "Claude Code" }).click();
  await expect.poll(() => asked).toEqual([{ group: GATHERER, cwd: "/work/demo", harness: "claude", alone: true }]);
  await expect(sidePopup(page)).toHaveCount(0); // started: closed
  await expect(plus).toHaveAttribute("aria-expanded", "false");
  // (kept as where it started: the list's top, on its own -- not what the top gives, the start group)
  await expect.poll(() => held.made("layout.set_start")).toEqual([{ place: { folder: null, group: "self:" } }]);
  routed.again();
  await expect(lone).toBeVisible();
});

test("the Apps + offers only apps, each on its own: one with no agent opened in a group of one of its own", async ({
  page,
}) => {
  const id = "a1012e00a1012e00";
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], (home) => {
      home.merged = true;
    }),
    answers: {
      "apps.open": (a) => {
        asked.push(a);
        return { id, app: "notepad", gatherer: `self:app:${id}`, folder: "/work/demo", title: "demo", data: {} };
      },
    },
  });
  const held = await sidebarHeld(page, ["layout.show"]);
  await openSidebar(page);
  await side(page).getByRole("button", { name: "New app", exact: true }).click();
  const lines = sideMenu(page).locator("[role=menuitem] .nm");
  await expect(lines.filter({ hasText: /^(Agent|Coordinator agent)$/ })).toHaveCount(0);
  await expect(lines.filter({ hasText: /^Notepad$/ })).toHaveCount(1); // opened at once: no agent of its own
  await expect(lines.filter({ hasText: /^Scribe…$/ })).toHaveCount(1); // a box first: its agent's harness, its folder
  await expect(sideMenu(page).locator("[role=separator]")).toHaveCount(0);
  await menuItem(page, "Notepad").click();
  // on its own: the group it names unread, at the latest active actor's directory
  await expect.poll(() => asked).toEqual([{ app: "notepad", group: GATHERER, folder: "/work/demo", alone: true }]);
  await expect
    .poll(async () => (await held.made("layout.show")).map((s) => [s.group, s.item]).at(-1))
    .toEqual([`self:app:${id}`, `app:${id}`]); // shown in its own group of one, no group of the home's
});

test("the Apps + starts an app with an agent of its own on its own: its box, then both in the agent's group of one", async ({
  page,
}) => {
  const sid = "a1012e00-0000-4000-8000-0000000000f4",
    id = "b1012e00b1012e00";
  const state = { started: false };
  const asked: Record<string, unknown>[] = [];
  // once started, its actor in its group of one (the app's own agent), as the homes then list it -- the Sidebar's and
  // the page's, which shows it
  const withIt = (home: Home) => {
    home.merged = true;
    if (!state.started) return home;
    const demo = (home.gatherers as Group[]).find((g) => g.name === GATHERER)!;
    const claude = demo.agents.find((a) => a.harness === "claude")!;
    const fresh = { ...claude, channel: sid, status: "idle", last_user_message: null, name: null, last: null };
    (home.gatherers as Group[]).push({ ...demo, name: `self:${sid}`, alone: true, agents: [fresh] });
    return home;
  };
  await homeAs(page, withIt);
  await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], withIt),
    answers: {
      "apps.start": (a) => {
        asked.push(a);
        state.started = true;
        return {
          instance: { id, app: "scribe", gatherer: `self:${sid}` },
          session: { session_id: sid, gatherer: `self:${sid}` },
        };
      },
    },
  });
  const held = await sidebarHeld(page, ["layout.set_start", "layout.show"]);
  await openSidebar(page);
  await side(page).getByRole("button", { name: "New app", exact: true }).click();
  await menuItem(page, "Scribe…").click();
  const box = sideBox(page);
  await expect(box.locator(".head")).toHaveText("New Scribe on its own");
  await expect(box).toHaveClass(/alone-box/);
  await expect(box.getByRole("textbox", { name: "Folder" })).toHaveValue("/work/demo");
  await box.locator("button.go").first().click();
  // its agent on its own, run under the group the head's Agent would run one under; the app in its group of one
  await expect
    .poll(() => asked)
    .toEqual([{ app: "scribe", group: GATHERER, cwd: "/work/demo", harness: "claude", alone: true }]);
  await expect.poll(() => held.made("layout.set_start")).toEqual([{ place: { folder: null, group: "self:" } }]);
  await expect
    .poll(async () => (await held.made("layout.show")).map((s) => [s.group, s.item]))
    .toEqual([
      [`self:${sid}`, sid],
      [`self:${sid}`, `app:${id}`],
    ]);
});

test("with the start group one of the home's groups, the Sidebar's head + is that group's: its Agent starts one in it, at the list's top", async ({
  page,
}) => {
  const started = "a1012e00-0000-4000-8000-0000000000f5";
  const state = { started: false };
  const asked: Record<string, unknown>[] = [];
  const routed = await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], (home) => {
      home.merged = true;
      home.start_group = GATHERER;
      if (!state.started) return;
      const demo = (home.gatherers as Group[]).find((g) => g.name === GATHERER)!;
      const claude = demo.agents.find((a) => a.harness === "claude")!;
      demo.agents.push({
        ...claude,
        channel: started,
        status: "idle",
        last_user_message: null,
        name: null,
        last: null,
      });
    }),
    answers: {
      "agents.create": (a) => {
        asked.push(a);
        state.started = true;
        return { session_id: started, gatherer: GATHERER, harness: "claude" };
      },
    },
  });
  const held = await sidebarHeld(page, ["layout.set_start"]);
  await openSidebar(page);
  const plus = side(page).getByRole("button", { name: "New agent", exact: true });
  await expect(plus).toHaveAttribute("data-pop", "start:top");
  await expect(plus).toHaveAttribute("title", `New agent in ${GATHERER} · /work/demo`);
  await plus.click();
  await expect(sideMenu(page).locator(".hd")).toContainText(`New agent in ${GATHERER}`);
  const lines = sideMenu(page).locator("[role=menuitem] .nm");
  await expect(lines.nth(0)).toHaveText("Agent");
  await expect(lines.nth(1)).toHaveText("Coordinator agent");
  await expect(lines.filter({ hasText: /^Coordinator agent/ })).toHaveCount(1);
  await menuItem(page, "Agent").click(); // its one harness, its directory known: started at once
  await expect.poll(() => asked).toEqual([{ group: GATHERER, cwd: "/work/demo", harness: "claude" }]);
  await expect.poll(() => held.made("layout.set_start")).toEqual([{ place: { folder: null } }]); // the top: its group
  routed.again();
  const fresh = side(page).locator(`#agents > .agent[data-key="${GATHERER}/${started}"]`); // at the list's top
  await expect(fresh).toBeVisible();
  await expect(folderLine(page, GATHERER)).toBeVisible(); // demo's folder, as it was
  await expect(side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE })).toHaveCount(1);
});
