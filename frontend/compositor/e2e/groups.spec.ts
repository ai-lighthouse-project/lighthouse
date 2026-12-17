// Moves in the list between groups' actors (apps/sidebar/panel/src/list/drag.ts and folders.ts; @lighthouse/ui/home/drags.ts;
// the platform's tree.move): the list is one tree from its top, whatever group each actor or app is in (step 35's
// untie), and its drags only FILE -- no one's group changes by a drop, nothing is asked. An actor dragged into a folder
// that starts things in another group keeps its group. The same applies at the list's top and to agents on their own.
// A folder moves whole, with the groups of its contents and any open app panes intact. Groups change only in an agent's Chat Details (its Group row,
// tree.regroup) and in Manage groups (a folder's setting, tree.set_group; a merge: groups-merge.spec.ts). With a database per gatherer, the list's head has no "+"
// for an actor on its own; on the home's one database, one on its own closed at the list's top is in the top's closed
// line.
import type { Locator, Page } from "@playwright/test";
import { expect, homeRouted, homeStill, oneProcess, test } from "./test";
import { CLAUDE, GATHERER, open } from "./home";
import { channelOf, fileIn, groupFolder, newFolder, noFolders, treeOf } from "./folder-tree";
import { appsFoundAs, listAppsAs, listCalls, PASS } from "./list-calls";
import { appsTreeAs, filedAlso, treeNow, withViews, type ListViews, type ViewsChange } from "./list-tree";
import { groupsHome, question, type HomeJson, type Listed } from "./manage";
import { drag, folderLine, side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const LAB = "lab";
const LAB_ACTOR = "Lab notes";
const LAB_CHANNEL = "1ab00000-0000-4000-8000-0000000000a1";
const READING = 60; // the folder that starts things in lab
const WORK = 7;

type Agent = { channel: string; harness?: string; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };

const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
/** What a folder's line has under it, open: its box. */
const kidsOf = (line: Locator) => line.locator("xpath=following-sibling::*[1][contains(@class,'f-kids')]");
const head = (page: Page) => side(page).locator("#agents .aside-head h2");
/** The list's calls of the tree (tree.*) taken here, each kept as {call, ...its arguments}: passed on to the platform
 * (PASS), or answered as `answer` makes it. */
const treeCalls = (page: Page, answer: () => unknown = () => PASS) => listCalls(page, answer, /^tree\./);

/** A group made of demo's, named `name`, with `agents` -- demo's own folder (`became`) not its. */
function groupLike(demo: Group, name: string, agents: Agent[], more: Record<string, unknown> = {}): Group {
  const g: Group = { ...demo, name, agents, ...more };
  delete g.became;
  delete g.title;
  return g;
}
// demo's group, and its Codex and Claude Code actors, as the server lists them
const demoOf = (home: HomeJson) => home.gatherers.find((x) => x.name === GATHERER) as Group;
const demoClaude = (home: HomeJson) => demoOf(home).agents.find((a) => a.harness === "claude")!;

// The server's home with a second group, `lab`, of one actor, "Lab notes", in the folder Reading, which starts things
// in lab; `state.filed`, items filed in Reading too, as the server lists them after a drop: in the home, in each group's
// apps' list (both carry the tree) and in a change's answer (`tree`, returned).
async function withLab(page: Page, state: { filed: string[] }): Promise<ViewsChange> {
  const tree = (had: ListViews) =>
    filedAlso(
      had,
      [{ id: READING, parent: null, name: "Reading", closed: null, group: LAB }],
      Object.fromEntries([LAB_CHANNEL, ...state.filed].map((c) => [c, READING])),
    );
  await groupsHome(page, (home) => {
    const codex = demoOf(home).agents.find((a) => a.harness === "codex")!;
    const lab = {
      ...codex,
      channel: LAB_CHANNEL,
      session: null,
      status: "idle",
      last_user_message: LAB_ACTOR,
      name: null,
    };
    home.gatherers.push(groupLike(demoOf(home), LAB, [lab]));
    home.merged = true;
    return withViews(home, tree);
  });
  await appsTreeAs(page, tree);
  return tree;
}

test("an agent dragged into a folder that starts things in another group is filed there at once, keeping its group", async ({
  page,
}) => {
  const state = { filed: [] as string[] };
  const tree = await withLab(page, state);
  let claude = "";
  const asked = await treeCalls(page, async () => {
    state.filed = [claude];
    return await treeNow(page, tree); // (the list's tree after it)
  });
  await open(page);
  claude = (await row(page, CLAUDE).getAttribute("data-key"))!.slice(GATHERER.length + 1); // `${group}/${channel}`
  const reading = folderLine(page, "Reading");
  await expect(reading.locator(".fbtn")).toHaveAccessibleName("Reading");
  await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toBeVisible();

  await drag(page, row(page, CLAUDE), reading); // filed there at once, nothing asked
  await expect
    .poll(() => asked)
    .toEqual([{ call: "tree.move", to: `folder:${READING}`, items: [claude], group: GATHERER }]);
  await expect(question(page)).toHaveCount(0);
  const there = kidsOf(reading).locator(".agent", { hasText: CLAUDE }); // (opened, to show where it went)
  await expect(there).toHaveAttribute("data-key", `${GATHERER}/${claude}`); // demo's still
  await expect(there.locator(".row-sub")).toHaveCount(0);
  await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toHaveCount(0); // not in demo's too
  await expect(row(page, CLAUDE)).toHaveCount(1);
});

test("an agent dragged onto the list's head is filed at the list's top at once, keeping its group", async ({
  page,
}) => {
  try {
    const claude = await channelOf(page, "claude");
    const asked = await treeCalls(page); // (passed on: the platform's own)
    await open(page);
    await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toBeVisible();
    await drag(page, row(page, CLAUDE), head(page));
    await expect.poll(() => asked).toEqual([{ call: "tree.move", to: "all", items: [claude], group: GATHERER }]);
    await expect(question(page)).toHaveCount(0);
    const top = side(page).locator(`#agents > .agent[data-key="${GATHERER}/${claude}"]`); // at the top: demo's still
    await expect(top).toContainText(CLAUDE);
    await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toHaveCount(0);
    await expect.poll(async () => claude in (await treeOf(page)).filed).toBe(false); // as the server keeps it
  } finally {
    await noFolders(page);
  }
});

test("a folder dragged onto the list's head goes to the list's top whole: what is in it keeps its group", async ({
  page,
}) => {
  try {
    const claude = await channelOf(page, "claude");
    const work = await newFolder(page, "Work", await groupFolder(page)); // in demo's folder: it starts things in demo
    await fileIn(page, GATHERER, [claude], work);
    const asked = await treeCalls(page);
    await open(page);
    const line = folderLine(page, "Work");
    await line.locator(".fbtn").click(); // opened
    const inWork = kidsOf(line).locator(".agent", { hasText: CLAUDE });
    await expect(inWork).toBeVisible();
    await drag(page, line, head(page));
    await expect.poll(() => asked).toEqual([{ call: "tree.move", to: "all", nodes: [`folder:${work}`] }]);
    await expect(question(page)).toHaveCount(0);
    await expect(side(page).locator(`#agents > .folder-line[data-key="folder:${work}"]`)).toBeVisible(); // at the top
    await expect(inWork).toHaveAttribute("data-key", `${GATHERER}/${claude}`); // with it, demo's still
    await expect
      .poll(async () => (await treeOf(page)).folders.find((f) => f.id === work))
      .toMatchObject({ parent: null, name: "Work" });
    expect((await treeOf(page)).folders.find((f) => f.id === work)?.group).toBeUndefined(); // no setting given it
  } finally {
    await noFolders(page);
  }
});

test("on the home's one database, an agent on its own dragged onto the list's head is filed at its top, on its own still", async ({
  page,
}) => {
  const state = { claude: "", moved: false };
  // (Claude Code on its own, in its group of one; filed in demo's folder, as the platform has it, till moved)
  const tree = (had: ListViews) => filedAlso(had, [], state.moved ? { [state.claude]: null } : {});
  await groupsHome(page, (home) => {
    const demo = demoOf(home);
    const claude = demoClaude(home);
    state.claude = claude.channel;
    home.gatherers.push(groupLike(demo, `self:${claude.channel}`, [claude], { alone: true }));
    demo.agents = demo.agents.filter((a) => a.channel !== claude.channel);
    home.merged = true;
    return withViews(home, tree);
  });
  await appsTreeAs(page, tree);
  const asked = await treeCalls(page, async () => {
    state.moved = true;
    return await treeNow(page, tree);
  });
  await open(page);
  const lone = row(page, CLAUDE);
  await expect(lone).toHaveAttribute("data-key", `self:${state.claude}/${state.claude}`);
  await drag(page, lone, head(page)); // filed at the top: nothing asked, no group changed
  await expect
    .poll(() => asked)
    .toEqual([{ call: "tree.move", to: "all", items: [state.claude], group: `self:${state.claude}` }]);
  await expect(question(page)).toHaveCount(0);
  const top = side(page).locator(`#agents > .agent[data-key="self:${state.claude}/${state.claude}"]`);
  await expect(top).toBeVisible();
  await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toHaveCount(0);
});

test("with a database per gatherer, the list head has no + for an agent on its own", async ({ page }) => {
  await homeRouted(page, (home) => {
    home.merged = false;
    return home;
  });
  await homeStill(page);
  await open(page);
  await expect(
    side(page).locator("#agents-part").getByRole("button", { name: "New folder", exact: true }),
  ).toBeVisible();
  await expect(side(page).getByRole("button", { name: "New agent", exact: true })).toHaveCount(0);
  await expect(side(page).getByRole("button", { name: "New app", exact: true })).toHaveCount(0);
});

// An actor on its own at the list's top (its row where its node is: none, the top), closed: it leaves the top's open
// rows for the top's closed line, under them and above the top's folders (step 35), "1 closed", folded till opened (kept
// in this browser); in the rail,
// that line only once its foot shows the closed ones
test("an agent on its own at the list's top, closed, goes into the top's closed line", async ({ page }) => {
  const state = { closed: false, claude: "" };
  const tree = (had: ListViews) => filedAlso(had, [], { [state.claude]: null }); // (at the top)
  await homeRouted(page, (home) => {
    const demo = home.gatherers.find((x: Group) => x.name === GATHERER) as Group;
    const claude = demo.agents.find((a) => a.harness === "claude")!;
    state.claude = claude.channel;
    const name = `self:${claude.channel}`;
    const lone = state.closed
      ? { ...claude, status: "closed", running: false, session: null, last: 0, user_turn_last: 0 } // seen since: not
      : // "Finished"
        {
          ...claude,
          status: "idle",
          running: false,
          chattable: true,
          session: { session_id: claude.channel, gatherer: name, status: "idle", pid: 4242, terminal: false, kept: 0 },
        };
    home.gatherers.push(groupLike(demo, name, [lone], { alone: true, last: home.now - 30 * 86400 }));
    demo.agents = demo.agents.filter((a) => a.channel !== claude.channel);
    home.merged = true;
    return withViews(home, tree);
  });
  await appsTreeAs(page, tree);
  await homeStill(page);
  const stopped: string[] = [];
  await listCalls(
    page,
    (c) => {
      stopped.push(String(c.channel));
      state.closed = true;
      return null;
    },
    /^agents\.close$/,
  );
  await open(page);
  const top = side(page).locator(`#agents > .agent[data-key="self:${state.claude}/${state.claude}"]`);
  const line = side(page).locator("#agents > .fold-line");
  await expect(top).toContainText(CLAUDE);
  await expect(line).toHaveCount(0);
  await top.locator(".a-main").click();
  await expect(top.locator(".a-main")).toHaveAttribute("aria-current", "true");
  await top.hover();
  await top.getByRole("button", { name: "Minimize agent" }).click();
  await expect(top.locator(".a-main")).not.toHaveAttribute("aria-current", "true");
  expect(stopped).toEqual([]);
  await top.locator(".a-main").click();
  await expect(top.locator(".a-main")).toHaveAttribute("aria-current", "true");
  await top.hover();
  await top.locator(".close-btn").click();
  await expect.poll(() => stopped).toEqual([state.claude]); // (asked on the Sidebar's own connection)

  await page.reload();
  await expect(folderLine(page, GATHERER)).toBeVisible();
  await expect(top).toHaveCount(0);
  await expect(line).toHaveText("▸ 1 closed");
  await expect(row(page, CLAUDE)).toHaveCount(0);
  await line.click();
  await expect(line).toHaveText("▾ 1 closed");
  const shut = side(page).locator(`#agents > .fold-line ~ .agent[data-key="self:${state.claude}/${state.claude}"]`);
  await expect(shut).toBeVisible();
  await expect(shut).toHaveAttribute("data-group", "Closed");
  const order = await side(page)
    .locator("#agents")
    .evaluate((n) => [...n.children].map((c) => c.className.split(" ")[0]));
  const at = order.indexOf("agent-group");
  expect(order.slice(at, at + 2)).toEqual(["agent-group", "agent"]); // its line and it, together
  expect(order.indexOf("folder-line")).toBeGreaterThan(at + 1); // under the top's rows, above its folders (step 35)
  await page.reload();
  await expect(shut).toBeVisible(); // kept open in this browser

  // the rail: nothing of it till the foot shows the closed ones; then the top's line, open as the list's is
  await side(page).locator("#agents .lb-fold").click();
  const rail = side(page).locator("#rail");
  await expect(rail.locator(".r-top .r-fold")).toHaveCount(0);
  await expect(rail.locator(".r-actor", { hasText: CLAUDE })).toHaveCount(0);
  await rail.locator(".r-show-hd").hover();
  await rail.locator(".r-check", { hasText: "closed" }).click();
  await expect(rail.locator(".r-top .r-fold")).toHaveText("▾ 1 closed");
  await expect(rail.locator(".r-top .r-actor", { hasText: CLAUDE })).toBeVisible();
});

// The Notepad's manifest saying it has `mode` instances
const notepadOf = (mode: string) => (l: Listed) => ({
  ...l,
  apps: l.apps.map((a) => (a.name === "notepad" ? { ...a, instances: mode } : a)),
});

// The home with a second group, lab, of no actor, and a folder Reading starting things in it; in demo's folder, the
// folder Work holding Claude Code and the Notepad "Shopping list" (n1), demo's, listed as an app of `mode` instances --
// and once `state.carried`, Work in Reading: in the home, in each group's apps' list and in a change's answer (`tree`)
async function appInFolder(page: Page, mode: string, state: { carried: boolean; claude: string }) {
  let own = 0; // (demo's folder)
  const tree = (had: ListViews) =>
    filedAlso(
      had,
      [
        { id: READING, parent: null, name: "Reading", closed: null, group: LAB },
        { id: WORK, parent: state.carried ? READING : own, name: "Work", closed: null },
      ],
      { [state.claude]: WORK, "app:n1": WORK },
    );
  own = await groupFolder(page);
  await groupsHome(
    page,
    (home) => {
      const demo = demoOf(home);
      const claude = demoClaude(home);
      state.claude = claude.channel;
      home.gatherers.push(groupLike(demo, LAB, []));
      home.merged = true;
      // (and as Manage groups reads its open apps: the home's)
      home.instances = {
        n1: {
          id: "n1",
          app: "notepad",
          gatherer: GATHERER,
          folder: null,
          title: "Shopping list",
          name: "",
          attached: [claude.channel],
        },
      };
      home.app_groups = { ...(home.app_groups as Record<string, string> | undefined), n1: GATHERER };
      return withViews(home, tree);
    },
    notepadOf(mode),
  );
  // the apps found (the page's, /api/apps), and a group's open (the list's, apps.list of its group): Notepad's
  // manifest saying it has `mode` instances, n1 open in demo
  const listed = (got: Record<string, unknown>, g: string | null) => {
    got.apps = ((got.apps || []) as { name: string }[]).map((a) =>
      a.name === "notepad" ? { ...a, instances: mode } : a,
    );
    got.instances =
      g === GATHERER
        ? [{ id: "n1", app: "notepad", gatherer: GATHERER, folder: null, title: "Shopping list", data: {} }]
        : [];
    got.attached = g === GATHERER ? { n1: [state.claude] } : {};
    return got;
  };
  await appsFoundAs(page, (got) => listed(got, null));
  await listAppsAs(page, (got, g) => withViews(listed(got, g), tree));
  return tree;
}

// (an app of either kind: the group's only one of it, or one of many -- a drop never takes it out of its group)
for (const mode of ["many", "one"])
  test(`a folder holding an app (${mode === "one" ? "its group's only one" : "one of many"}), dragged into a folder that starts things in another group, goes there whole at once: its agent and app keep their group, the app's pane as it was`, async ({
    page,
  }) => {
    const state = { carried: false, claude: "" };
    const tree = await appInFolder(page, mode, state);
    const asked = await treeCalls(page, async () => {
      state.carried = true;
      return await treeNow(page, tree); // (the list's tree after it)
    });
    await open(page);
    const work = folderLine(page, "Work");
    await work.locator(".fbtn").click(); // opened: what is in it shown
    // (DESIGN.md 44.8) the app in the list's Apps part, in no folder, no group said there; its actor in Work
    const shopping = side(page).locator('#agents .dock-entry[data-instance="n1"] .dock-app');
    await shopping.click(); // its pane open
    const frame = page.locator("#top-row .app-frame"); // (its pane's, above the actors': not an agent pane's, Chat's)
    await expect(frame).toHaveAttribute("src", new RegExp(`gatherer=${GATHERER}&instance=n1`));
    await drag(page, work, folderLine(page, "Reading")); // at once, nothing asked
    await expect.poll(() => asked).toEqual([{ call: "tree.move", to: `folder:${READING}`, nodes: [`folder:${WORK}`] }]);
    await expect(question(page)).toHaveCount(0);
    await expect(kidsOf(folderLine(page, "Reading")).locator(".folder-line", { hasText: "Work" })).toBeVisible();
    await expect(shopping).toBeVisible();
    await expect(kidsOf(work).locator(".agent", { hasText: CLAUDE })).toHaveAttribute(
      "data-key",
      `${GATHERER}/${state.claude}`,
    );
    await expect(frame).toHaveCount(1); // the same pane, not opened again for lab: its app is demo's still
    await expect(frame).toHaveAttribute("src", new RegExp(`gatherer=${GATHERER}&instance=n1`));
  });
