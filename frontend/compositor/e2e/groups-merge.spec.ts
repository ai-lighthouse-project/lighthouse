// A group merged into another, and a folder made at the list's top (Groups' groups/ask.ts's askMergeInto and
// model/words.ts's mergeIntoLines; the platform's tree.regroup with `from_group`, tree.make): in Manage groups, a
// group's "Merge into…" asks first -- the group removed, who joins whom and shares context from their next call, that
// nothing moves in the list (step 35's untie: a group has no place in it), what becomes of its coordinator agent -- then
// merges it; the list's head's folder button makes a folder at the list's top, named as typed: a folder, no group.
import type { Page } from "@playwright/test";
import { expect, test } from "./test";
import { CLAUDE, CODEX, GATHERER, open } from "./home";
import { groupFolder, homeOf, noFolders, treeOf } from "./folder-tree";
import { listCalls, PASS } from "./list-calls";
import { closeManage, groupsCalls, groupsHome, manage, mgRow, panel, question } from "./manage";
import { side } from "./sidebar";

const LAB = "lab";
const LAB_ACTOR = "Lab notes";

type Agent = { channel: string; harness?: string; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };

// The server's home on its one database, with a second group, `lab`, of one actor
async function withLab(page: Page) {
  await groupsHome(page, (home) => {
    const demo = home.gatherers.find((x) => x.name === GATHERER) as Group;
    const codex = demo.agents.find((a) => a.harness === "codex")!;
    const lab: Group = {
      ...demo,
      name: LAB,
      agents: [
        {
          ...codex,
          channel: "1ab00000-0000-4000-8000-0000000000a1",
          session: null,
          status: "idle",
          last_user_message: LAB_ACTOR,
          name: null,
        },
      ],
    };
    delete lab.became; // (demo's own folder: not lab's)
    home.gatherers.push(lab);
    home.merged = true;
    return home;
  });
}

test("the list head's folder button makes a folder at the list's top, named as typed: a folder, no group", async ({
  page,
}) => {
  try {
    const groups = (await homeOf(page)).gatherers.map((g) => g.name);
    const asked = await listCalls(page, () => PASS, /^tree\./); // (passed on: the platform's own)
    await open(page);
    const button = side(page).locator("#agents-part").getByRole("button", { name: "New folder", exact: true });
    await expect(button).toHaveAttribute("title", "New folder");
    await button.click();
    const box = side(page).locator("#agents .folder-box");
    await expect(box).toHaveAttribute("placeholder", "Folder name");
    await expect(side(page).locator("#agents .gf-kind")).toHaveCount(0); // no "Folder only" switch: a folder is a folder
    await box.fill(GATHERER.toUpperCase()); // a folder beside it has that name (demo's): refused, nothing asked
    await box.press("Enter");
    await expect(box).toHaveCount(0);
    await button.click();
    await box.fill("  Paper   figures ");
    await box.press("Enter");
    const made = side(page).locator("#agents > .folder-line", { hasText: "Paper figures" });
    await expect(made).toBeVisible(); // at the list's top
    await expect(made.locator(".fname")).toHaveText("Paper figures");
    await expect(made.locator(".f-group")).toHaveCount(0); // no group setting of its own
    expect(asked).toEqual([{ call: "tree.make", name: "Paper figures", parent: "all" }]);
    await expect
      .poll(async () => (await treeOf(page)).folders.filter((f) => f.name === "Paper figures"))
      .toEqual([expect.objectContaining({ parent: null })]);
    expect((await treeOf(page)).folders.find((f) => f.name === "Paper figures")?.group).toBeUndefined();
    expect((await homeOf(page)).gatherers.map((g) => g.name)).toEqual(groups); // no group made
  } finally {
    await noFolders(page);
  }
});

// The merge's plan and its answer, as the server gives them: demo into lab
const merging = (merged: string[]) => (c: Record<string, unknown>) =>
  c.plan ? { merge: { apps: [] } } : { merged: { actors: merged, apps: [], joined: {} } };

test("Manage groups: a group's Merge into… asks first -- nothing moves in the list -- then merges it into the group chosen", async ({
  page,
}) => {
  await withLab(page);
  const merged: string[] = []; // (demo's actors, by their channels)
  const calls = await groupsCalls(page, merging(merged));
  await open(page);
  for (const actor of [CLAUDE, CODEX])
    merged.push(
      (await side(page)
        .locator("#agents .agent:not([data-of-app])", { hasText: actor })
        .getAttribute("data-key"))!.slice(GATHERER.length + 1),
    );
  await manage(page);
  const merge = mgRow(page, GATHERER).locator("select.mg-merge");
  await expect(merge.locator("option")).toHaveText(["Merge into…", LAB]); // the other groups: never itself
  await merge.selectOption(LAB);
  const dialog = question(page);
  await expect(dialog.locator("h3")).toHaveText(`Merge ${GATHERER} into ${LAB}?`);
  expect(calls).toEqual([{ call: "tree.regroup", to: LAB, from_group: GATHERER, plan: true }]); // asked: nothing done
  await expect(dialog.locator(".mv-line")).toHaveText([
    `${GATHERER} will be removed. Its 2 agents join ${LAB} and share context with its 1 agent from their next call.`,
    "Each rebuilds its context when it next runs.",
    "Nothing moves in the list: each agent and app stays where it is filed.",
    `The folder ${GATHERER} starts new agents in ${LAB} from now on.`, // (demo's box made a folder: its setting demo)
    "Its agents' history stays as it is.",
  ]); // (no coordinator agent: nothing said of one)
  const names = dialog.locator(".mv-names li"); // who moves, by name
  await expect(names).toHaveCount(2);
  for (const actor of [CLAUDE, CODEX]) await expect(names.filter({ hasText: actor })).toHaveCount(1);
  await dialog.getByRole("button", { name: "Merge" }).click();
  await expect(dialog).toBeHidden();
  expect(calls).toEqual([
    { call: "tree.regroup", to: LAB, from_group: GATHERER, plan: true },
    { call: "tree.regroup", to: LAB, from_group: GATHERER },
  ]);
  await expect(page.locator(".pane-note")).toHaveText(`${GATHERER} is merged into ${LAB}`); // (notify.say)
});

test("(step 35) Manage groups' Folders: the list's top's group read only; a folder's setting changed at once, no one moved", async ({
  page,
}) => {
  await withLab(page);
  const own = await groupFolder(page); // (demo's folder, its setting demo's)
  const asked = await groupsCalls(page);
  await open(page);
  await manage(page);
  const part = panel(page).locator(".mg-folders-part");
  await expect(part.locator(".mg-row.top b")).toHaveText("The list's top");
  await expect(part.locator(".mg-row.top select")).toHaveCount(0);
  const setting = part.locator(`.mg-row.folder[data-key="f:${own}"] select.mg-setting`);
  await expect(setting).toHaveValue(GATHERER);
  await setting.selectOption(LAB);
  await expect.poll(() => asked).toEqual([{ call: "tree.set_group", node: `folder:${own}`, group: LAB }]);
  await expect(question(page)).toHaveCount(0); // (no one moves: nothing asked)
  await closeManage(page);
});
