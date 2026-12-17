// An app's own agent and its window, dragged in the list (@lighthouse/ui/home/drags.ts's dropOf; the platform's tree.move):
// an app's agent -- one it started, its role naming the app's window -- is one task with that window, as they start
// together, and a task moves whole: so the group's only one of its app goes with its own agent onto the list's head,
// the task filed at the list's top, each keeping its group (step 35: a drop only files), said under its name there.
import type { Locator, Page } from "@playwright/test";
import { expect, oneProcess, test } from "./test";
import { CLAUDE, GATHERER, open } from "./home";
import { appsFoundAs, listAppsAs, listCalls } from "./list-calls";
import { filedAlso, treeNow, withViews, type ListViews } from "./list-tree";
import { groupsHome, question, type Listed } from "./manage";
import { drag, folderLine, side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

type Agent = { channel: string; harness?: string; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };

const kidsOf = (line: Locator) => line.locator("xpath=following-sibling::*[1][contains(@class,'f-kids')]");

// The server's home, merged: Claude Code is the Notepad's own agent (its role names "Shopping list", n1, which it
// started), the two one task, the Notepad listed as its group's only one, demo's; the task in demo's folder -- or, once
// `state.filed`, at the list's top, each in its own group still: in the home, in each group's apps' list and in a
// change's answer (`tree`, returned).
type Own = { claude: string; filed: boolean };
async function ownApp(page: Page, state: Own) {
  const tree = (had: ListViews): Partial<ListViews> => ({
    ...filedAlso(had, [], state.filed ? { [state.claude]: null } : {}),
    tasks: { tasks: [{ id: 1, name: "" }], tasked: { [state.claude]: 1, "app:n1": 1 } },
  });
  await groupsHome(
    page,
    (home) => {
      const demo = home.gatherers.find((x) => x.name === GATHERER) as Group;
      const found = demo.agents.find((a) => a.harness === "claude")!;
      const claude = { ...found, role: JSON.stringify({ app: "notepad", key: "n1" }) };
      state.claude = claude.channel;
      demo.agents = demo.agents.map((a) => (a.channel === claude.channel ? claude : a));
      home.merged = true;
      home.app_groups = { ...(home.app_groups as object), n1: GATHERER };
      // (and as Manage groups reads the open apps: the home's)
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
      return withViews(home, tree);
    },
    (l: Listed) => ({ ...l, apps: l.apps.map((a) => (a.name === "notepad" ? { ...a, instances: "one" } : a)) }),
  );
  // the apps found (the page's, /api/apps) and a group's open (the list's, apps.list of its group): the Notepad of one
  // instance a group, n1 demo's
  const listed = (got: Record<string, unknown>, g: string | null) => {
    got.apps = ((got.apps || []) as { name: string }[]).map((a) =>
      a.name === "notepad" ? { ...a, instances: "one" } : a,
    );
    const n1 = { id: "n1", app: "notepad", gatherer: GATHERER, folder: null, title: "Shopping list", data: {} };
    got.instances = g === GATHERER ? [n1] : [];
    got.attached = g === GATHERER ? { n1: [state.claude] } : {};
    return g === null ? got : withViews(got, tree);
  };
  await appsFoundAs(page, (got) => listed(got, null));
  await listAppsAs(page, (got, g) => listed(got, g));
  return tree;
}

test("an app's own agent and its window, one task, its group's only one of the app, go onto the list's head together: filed at the top whole, each keeping its group", async ({
  page,
}) => {
  const state: Own = { claude: "", filed: false };
  const tree = await ownApp(page, state);
  const asked = await listCalls(
    page,
    async () => {
      state.filed = true;
      return await treeNow(page, tree); // (the list's tree after it)
    },
    /^tree\./,
  );
  await open(page);
  // The app and its lead share one row in the folder where they are filed.
  const task = side(page).locator(`#agents .agent.task[data-key="${GATHERER}/task:1"]`);
  await expect(task).toContainText(CLAUDE);
  await expect(task.locator(".app-face")).toHaveCount(0);
  await expect(task.locator(".t-face")).toHaveCount(1);
  await expect(side(page).locator("#agents .agent.app-row")).toHaveCount(0); // not a row of its own
  await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toHaveCount(1);
  await drag(page, task, side(page).locator("#agents .aside-head")); // at once, nothing asked
  await expect.poll(() => asked.length).toBe(1);
  expect(asked[0]).toEqual({
    call: "tree.move",
    to: "all",
    items: expect.arrayContaining([state.claude, "app:n1"]),
    group: GATHERER,
  });
  expect(asked[0].items).toHaveLength(2);
  await expect(question(page)).toHaveCount(0);
  await expect(kidsOf(folderLine(page, GATHERER)).locator(".agent", { hasText: CLAUDE })).toHaveCount(0); // out of it
  await expect(side(page).locator(`#agents > .agent.task[data-key="${GATHERER}/task:1"]`)).toBeVisible();
  await expect(side(page).locator(`#agents .agent[data-key="${GATHERER}/${state.claude}"]`)).toHaveCount(0);
  await expect(task.locator(".t-face")).toHaveCount(1);
  await expect(side(page).locator("#agents .agent.app-row")).toHaveCount(0);
});
