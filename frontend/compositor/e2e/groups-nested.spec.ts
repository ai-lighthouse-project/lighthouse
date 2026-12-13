// Folders hold agents from any group, with each agent shown where it is filed.
// Manage groups lists the groups alone, with no
// folders, actors or switches: each one's title and counts, its Rename and "Merge into…", a new group named at its head.
import type { Locator, Page } from "@playwright/test";
import { expect, test } from "./test";
import { CLAUDE, GATHERER, open } from "./home";
import { groupFolder } from "./folder-tree";
import { appsTreeAs, filedAlso, withViews, type ListViews } from "./list-tree";
import { groupsCalls, groupsHome, manage, mgRow, panel } from "./manage";
import { folderLine, side } from "./sidebar";

const LAB = "lab";
const LAB_ACTOR = "Lab notes: read every paper on the reading list, sum each one up, and file the summaries by topic";
const LAB_TITLE = "Reading group: every paper on the list, summed up and filed by topic, for the lab's weekly meeting";
const LAB_CHANNEL = "1ab00000-0000-4000-8000-0000000000a1";
const ALONE_ACTOR = "Reads alone";
const WORK = 51; // in demo's folder
const ALONE = "self:a1000000-0000-4000-8000-0000000000a2";

type Agent = { channel: string; harness?: string; [k: string]: unknown };
type Group = { name: string; agents: Agent[]; [k: string]: unknown };

// The home on its one database: demo, its folder holding the folder Work; lab, of one actor; an actor on its own --
// `titles`, the groups' titles given. Work holds demo's Claude actor and, with `filed`, lab's actor and the one on its
// own. Its tree so in the home and in each group's apps' list.
async function home(page: Page, o: { filed?: boolean; titles?: Record<string, string> } = {}) {
  const own = await groupFolder(page);
  let claudeActor = ""; // (demo's Claude actor's channel, as the home lists it)
  const tree = (had: ListViews) =>
    filedAlso(had, [{ id: WORK, parent: own, name: "Work", closed: null }], {
      [claudeActor]: WORK,
      ...(o.filed ? { [LAB_CHANNEL]: WORK, [ALONE.slice(5)]: WORK } : {}),
    });
  await groupsHome(page, (home) => {
    const demo = home.gatherers.find((x) => x.name === GATHERER) as Group;
    const codex = demo.agents.find((a) => a.harness === "codex")!;
    claudeActor = demo.agents.find((a) => a.harness !== "codex")!.channel;
    const one = (channel: string, said: string) => ({
      ...codex,
      channel,
      session: null,
      status: "idle",
      last_user_message: said,
      name: null,
    });
    const like = (name: string, agents: Agent[], more: Record<string, unknown> = {}): Group => {
      const g: Group = { ...demo, name, agents, ...more };
      delete g.became; // (demo's own folder: not theirs)
      delete g.title;
      if (o.titles?.[name]) g.title = o.titles[name];
      return g;
    };
    home.gatherers.push(like(LAB, [one(LAB_CHANNEL, LAB_ACTOR)]));
    home.gatherers.push(like(ALONE, [one(ALONE.slice(5), ALONE_ACTOR)], { alone: true }));
    home.merged = true;
    return withViews(home, tree);
  });
  await appsTreeAs(page, tree);
}

/** What a folder's line has under it, open: its box. */
const kidsOf = (line: Locator) => line.locator("xpath=following-sibling::*[1][contains(@class,'f-kids')]");

test("a folder holds every group's agents: each drawn where it is filed, with no inline group labels", async ({
  page,
}) => {
  await home(page, { filed: true, titles: { [LAB]: LAB_TITLE } });
  await open(page);
  const workLine = folderLine(page, "Work");
  await workLine.locator(".fbtn").click(); // folded at first: opened, to show what is in it
  const work = kidsOf(workLine);
  const [claude, lab, alone] = [CLAUDE, LAB_ACTOR, ALONE_ACTOR].map((text) =>
    work.locator(".agent", { hasText: text }),
  );
  await expect(lab).toHaveAttribute("data-key", `${LAB}/${LAB_CHANNEL}`); // lab's, in demo's folder's folder
  await expect(alone).toHaveAttribute("data-key", `${ALONE}/${ALONE.slice(5)}`);
  await expect(claude).toBeVisible();
  for (const text of [LAB_ACTOR, ALONE_ACTOR])
    await expect(side(page).locator("#agents .agent:not([data-of-app])", { hasText: text })).toHaveCount(1); // not at the top too
  // nothing else of groups in the list: no labels, marks, or switches on a folder or a row
  await expect(
    side(page).locator(
      "#agents :is(.g-mark, .alone-mark, .group-btn, .act.own, .act.above, .guest-of, .row-group, .f-group)",
    ),
  ).toHaveCount(0);
  await workLine.hover();
  await expect(workLine.locator(".f-acts button[aria-label*='group of its own']")).toHaveCount(0);
});

test("Manage groups lists the groups alone: each one's title, agents counted, its Rename and Merge into…; no agents or switches", async ({
  page,
}) => {
  await home(page, { filed: true, titles: { [LAB]: LAB_TITLE } });
  await open(page);
  await manage(page);
  // a row for each group, by its title -- none for the actor on its own -- and nothing else (the folders apart, below:
  // their group setting, step 35)
  await expect(panel(page).locator(".mg-groups .mg-row")).toHaveCount(2);
  await expect(panel(page).locator(".mg-row.group .mg-name > b")).toHaveText([GATHERER, LAB_TITLE]);
  await expect(panel(page).locator(":is(.mg-switch, .mg-opt, .mg-fold, .mg-where, .outside-drop, .agent)")).toHaveCount(
    0,
  );
  const demo = mgRow(page, GATHERER),
    lab = mgRow(page, LAB_TITLE);
  await expect(demo.locator(".mg-n")).toHaveText("2 agents");
  await expect(lab.locator(".mg-n")).toHaveText("1 agent");
  await expect(demo.getByRole("button", { name: `Rename ${GATHERER}` })).toBeVisible(); // in sight, not on hover alone
  await expect(lab.getByRole("button", { name: `Rename ${LAB_TITLE}` })).toBeVisible();
  await expect(lab.locator("select.mg-merge option")).toHaveText(["Merge into…", GATHERER]);
  // each row's "Merge into…" inside the panel, whatever the length of its title: none pushed past its edge
  const edge = (await panel(page).boundingBox())!;
  for (const b of await panel(page).locator(".mg-merge").all()) {
    const box = (await b.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(edge.x + edge.width);
  }
});

test("Manage groups opens from the settings panel: a new group named at its head, a group renamed in its row", async ({
  page,
}) => {
  await home(page, { titles: { [LAB]: "Lab work" } });
  const asked = await groupsCalls(page, (c) => (c.call === "tree.make" ? { made: `group:${String(c.name)}` } : {}));
  await open(page);
  await expect(side(page).locator("#agents .aside-head .manage-groups")).toHaveCount(0); // not in the list's head
  await manage(page); // from the settings panel
  await expect(page.locator("#about")).toBeHidden(); // closed as the panel opens

  const box = panel(page).locator(".mg-input");
  const made = panel(page).locator(".br-title button.mg-new");
  await expect(made).toHaveText("New group");
  await made.click();
  await expect(box).toBeFocused();
  await expect(box).toHaveAttribute("placeholder", "Group name");
  await box.press("Escape"); // the box closed, not the panel
  await expect(box).toHaveCount(0);
  await expect(panel(page)).toBeVisible();
  await made.click();
  await box.fill("Ideas");
  await box.press("Enter");
  await expect.poll(() => asked).toEqual([{ call: "tree.make", name: "Ideas", kind: "group" }]); // a group: no folder
  await expect(box).toHaveCount(0);

  // renamed in its row: its title in the box; its own name again, its title dropped
  const rename = mgRow(page, "Lab work").getByRole("button", { name: "Rename Lab work" });
  await rename.click();
  await expect(box).toBeFocused();
  await expect(box).toHaveValue("Lab work");
  await box.fill("Papers");
  await box.press("Enter");
  await expect.poll(() => asked.slice(1)).toEqual([{ call: "tree.rename", node: `group:${LAB}`, name: "Papers" }]);
  await rename.click();
  await box.fill(LAB);
  await box.press("Enter");
  await expect.poll(() => asked.slice(2)).toEqual([{ call: "tree.rename", node: `group:${LAB}`, name: "" }]);
  // another group's title: refused, said why, nothing asked
  await rename.click();
  await box.fill(GATHERER.toUpperCase());
  await box.press("Enter");
  await expect(page.locator(".pane-note", { hasText: `A group called "${GATHERER}" is already there` })).toBeVisible();
  expect(asked).toHaveLength(3);
});
