// Groups, Lighthouse's first party app of the overlay slot (apps/groups): Manage groups is its panel, in a frame of its own
// over the screen below the top bar -- opened from the settings panel, closed by Esc (its frame's own, kept from the
// page while a box or a question in it takes it) and by its × -- and what a change made there takes, the page follows
// (layout.follow): the list reads its home again and says what was done (notify.say) -- nothing moved in it (step 35: a
// group has no place in the list), each actor where it is filed, in its group now.
import type { Page } from "@playwright/test";
import { expect, test } from "./test";
import { GATHERER, open } from "./home";
import { newFolder, noFolders } from "./folder-tree";
import { groupsCalls, groupsHome, manage, mgRow, panel, question } from "./manage";
import { side } from "./sidebar";

const LAB = "lab";
const LAB_CHANNEL = "1ab00000-0000-4000-8000-0000000000a1";
type Agent = { channel: string; harness?: string; [k: string]: unknown };

// The home on its one database, with a second group, lab, of one actor, "Lab"; once `merged.done`, lab merged into
// demo: gone, its actor demo's
async function twoGroups(page: Page, merged: { done: boolean }) {
  await groupsHome(page, (home) => {
    const demo = home.gatherers.find((x) => x.name === GATHERER)!;
    const codex = demo.agents.find((a: Agent) => a.harness === "codex")!;
    const lab: { name: string; agents: Agent[]; [k: string]: unknown } = {
      ...demo,
      name: LAB,
      agents: [{ ...codex, channel: LAB_CHANNEL, name: null, last_user_message: "Lab" }],
    };
    delete lab.became; // (demo's own folder: not lab's)
    if (merged.done) demo.agents = [...demo.agents, ...lab.agents];
    else home.gatherers.push(lab);
    home.merged = true;
    return home;
  });
}
// lab's actor, "Lab", at the list's top (filed nowhere), in group `g`: its group said under its name there (the top
// starts things in the start group, "default")
const labAtTop = (page: Page, g: string) =>
  side(page).locator(`#agents > .agent[data-key="${g}/${LAB_CHANNEL}"]`, { hasText: "Lab" });

test("Manage groups is Groups' panel over the screen: opened from the settings panel, closed by Esc and its ×", async ({
  page,
}) => {
  await twoGroups(page, { done: false });
  await open(page);
  const overlay = page.locator("#slot-overlay");
  const pane = overlay.locator(".app-pane[data-app=groups]");
  await expect(pane).toHaveCount(1); // (placed, out of sight)
  await expect(overlay).toBeHidden();
  // laid out while its button is in sight (the settings panel open), so it draws in the page's first frame once pressed
  await expect(pane).not.toHaveAttribute("data-warm");
  await page.locator("#about-btn").click();
  await expect(pane).toHaveAttribute("data-warm", "");
  await expect(overlay).toBeHidden();
  await page.locator("#about-btn").click();
  await expect(pane).not.toHaveAttribute("data-warm");
  await manage(page);
  await expect(page.locator("html")).toHaveAttribute("data-overlay", "groups");
  await expect(mgRow(page, LAB)).toBeVisible();
  // Esc in a box being named closes that box; then Esc closes the overlay (Groups' own, as ui.close)
  await mgRow(page, LAB)
    .getByRole("button", { name: `Rename ${LAB}` })
    .click();
  const box = panel(page).locator(".mg-input");
  await expect(box).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(box).toHaveCount(0);
  await expect(overlay).toBeVisible();
  await panel(page).locator("h3").click(); // (the keyboard in its frame)
  await page.keyboard.press("Escape");
  await expect(overlay).toBeHidden();
  await expect(page.locator("html")).not.toHaveAttribute("data-overlay", "groups");
  // opened again: there as it was, and closed by its own ×
  await manage(page);
  await expect(mgRow(page, GATHERER)).toBeVisible();
  await panel(page).getByRole("button", { name: "Close", exact: true }).click();
  await expect(overlay).toBeHidden();
});

test("a merge made in Manage groups is followed by the page: its list read again, what was done said", async ({
  page,
}) => {
  const merged = { done: false };
  await twoGroups(page, merged);
  const calls = await groupsCalls(page, (c) => {
    if (c.plan) return { merge: { apps: [] } };
    merged.done = true;
    return { merged: { actors: [LAB_CHANNEL], apps: [], joined: {} } };
  });
  await open(page);
  await expect(labAtTop(page, LAB)).toBeVisible();
  await manage(page);
  await mgRow(page, LAB).locator("select.mg-merge").selectOption(GATHERER);
  await expect(question(page).locator("h3")).toHaveText(`Merge ${LAB} into ${GATHERER}?`);
  await question(page).getByRole("button", { name: "Merge" }).click();
  await expect(question(page)).toHaveCount(0);
  expect(calls).toEqual([
    { call: "tree.regroup", to: GATHERER, from_group: LAB, plan: true },
    { call: "tree.regroup", to: GATHERER, from_group: LAB },
  ]);
  await expect(page.locator(".pane-note")).toHaveText(`${LAB} is merged into ${GATHERER}`); // (notify.say)
  // the list's home read again (layout.follow): its actor demo's now, where it was
  await expect(labAtTop(page, GATHERER)).toBeVisible();
  await expect(labAtTop(page, LAB)).toHaveCount(0);
  await expect(mgRow(page, LAB)).toHaveCount(0); // and Manage groups' own: lab gone, its actor demo's
  await expect(mgRow(page, GATHERER).locator(".mg-n")).toHaveText("3 agents");
});

test("Manage groups, drawn out of sight, takes no keys as the home changes: the frame that has them keeps them", async ({
  page,
}) => {
  const made = { lab: false }; // (lab in the home, as the test makes it, once made)
  await groupsHome(page, (home) => {
    const demo = home.gatherers.find((x) => x.name === GATHERER)!;
    if (made.lab) home.gatherers.push({ ...demo, name: LAB, agents: [] });
    return home;
  });
  await open(page);
  const focused = () =>
    page.evaluate(() => (document.activeElement?.closest(".app-pane") as HTMLElement | null)?.dataset.app ?? null);
  // the keys in the Sidebar's frame (its list pressed)
  await side(page).locator("#agents .agent:not([data-of-app])").first().click();
  await expect.poll(focused).toBe("sidebar");
  try {
    // a row of Manage groups made, then taken out, as the home changes -- the panel out of sight all along (each
    // change of the home a folder of the server's, lab in it or not as the test says then)
    made.lab = true;
    await newFolder(page, "Later");
    await expect(mgRow(page, LAB)).toHaveCount(1);
    made.lab = false;
    await noFolders(page);
    await expect(mgRow(page, LAB)).toHaveCount(0);
    await page.waitForTimeout(200);
    expect(await focused()).toBe("sidebar");
  } finally {
    await noFolders(page);
  }
});
