// A NEW TAB's "Run on" chip with a SSH or backend machine (1.28), on the same successful start, filing and first send as
// new-tab.spec.ts (newTabHome's fixture, not replaced): Browse lists the picked machine's folders (machines.listing asks
// that machine); the folder picked there is the commands' folder (commands_on + commands_folder) while the agent starts in
// this Lighthouse's folder; switching back to This Mac starts the agent with no commands machine; a peer launch keeps
// its own machine and folder. An app never opens on a commands machine.
import type { Page } from "@playwright/test";
import { expect, test } from "./test";
import { launcher } from "./launcher";
import { box, chip, FOLDER, newTabHome, STARTED, type Home } from "./new-tab-home";

type Args = Record<string, unknown>;
type Conn = {
  replies: ((call: string, args: Args, value: unknown) => unknown)[];
  answers: Record<string, (args: Args) => unknown>;
};

const REMOTE_HOME = "/home/vm";
const REMOTE_FOLDER = "/home/vm/work/proj/build"; // (neither the remote home nor This Mac's folder /work/demo)

test("a SSH machine's commands run there, picked in Browse: the agent here, its commands in the folder picked there", async ({
  page,
}: {
  page: Page;
}) => {
  const { asked, routed } = await newTabHome(page);
  const listed: { name: string; dir: string }[] = [];
  // the fixture's connection, its reply chain and answers (not in its public type: the same members new-tab.spec reads)
  const conn = routed as unknown as Conn;
  conn.replies.push((call, _args, value) =>
    call === "home.launch_options"
      ? {
          ...(value as Home),
          machines: [{ name: "vm1", state: "reachable", used: true, home_dir: REMOTE_HOME }],
          launch_instances: [{ id: "peer", name: "Remote client", machine: "vm", up: true }],
        }
      : value,
  );
  conn.answers["machines.listing"] = (args) => {
    const a = args as { name: string; dir?: string };
    listed.push({ name: a.name, dir: String(a.dir ?? "") });
    const folders: Record<string, string[]> = {
      [REMOTE_HOME]: ["work", "notes"],
      [`${REMOTE_HOME}/work`]: ["proj"],
      [`${REMOTE_HOME}/work/proj`]: ["build"],
      [REMOTE_FOLDER]: [],
    };
    const dir = a.dir && a.dir !== "~" ? a.dir : REMOTE_HOME;
    return { dir, home: REMOTE_HOME, folders: folders[dir] ?? [], more: false };
  };
  // the tab starts in the test folder, so the new agent is filed there (as new-tab.spec.ts's filing test does)
  await page.addInitScript((folder: number) => {
    localStorage.setItem("ag-platform-start-place", JSON.stringify({ g: "demo", folder }));
  }, FOLDER.id);
  await page.goto("/");
  await page.getByRole("button", { name: "New tab", exact: true }).click();

  // the chip offers the SSH machine as commands, beside the peers; choosing it puts the folder at its home
  await launcher(page).locator('.nt-chip[data-pop="nt:machine"]').click();
  await launcher(page)
    .getByRole("menuitem", { name: /vm1 · commands/ })
    .click();
  await expect(chip(page, "dir")).toHaveText("~");

  // Browse asks the picked machine, lists its folders; a folder gone into and used is the folder there
  await launcher(page).locator('.nt-chip[data-pop="nt:dir"]').click();
  await launcher(page).getByRole("button", { name: "Browse…" }).click();
  const browse = launcher(page).getByRole("group", { name: "Browse folders" });
  await expect(browse.locator(".b-dir")).toHaveText(["work", "notes"]);
  await browse.getByRole("listitem").filter({ hasText: "work" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["proj"]);
  await browse.getByRole("listitem").filter({ hasText: "proj" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["build"]);
  expect(listed.at(-1)).toEqual({ name: "vm1", dir: `${REMOTE_HOME}/work/proj` });
  await browse.getByRole("listitem").filter({ hasText: "build" }).click();
  await launcher(page).getByRole("button", { name: "Use" }).click();
  await expect(chip(page, "dir")).toHaveText(REMOTE_FOLDER);

  // the message starts the agent here, in this Lighthouse's own folder, its commands on vm1 in the folder picked there
  await box(page).fill("Check the build");
  await box(page).press("Enter");
  await expect.poll(() => asked.filter((x) => x.path === "send").length).toBe(1);
  const created = asked.find((x) => x.path === "sessions")!.body;
  expect(created.commands_on).toBe("vm1");
  expect(created.commands_folder).toBe(REMOTE_FOLDER);
  expect(created.machine).toBeUndefined();
  // the agent's own folder here: this Lighthouse's, absolute -- never the remote folder, nor "~" (the commands' folder)
  // the agent's own folder: the ordinary local default for this place (the same one a start here gets), never the
  // remote folder -- the selected remote folder belongs to the Executor alone
  expect(created.cwd).toBe("/work/demo");
  expect(created.cwd).not.toBe(REMOTE_FOLDER);
  // filed where it starts, and its first message sent to that agent
  expect(asked.some((x) => x.path === "folders")).toBe(true);
  expect(asked.find((x) => x.path === "send")!.body).toMatchObject({ channel: STARTED, text: "Check the build" });

  // a second start after switching back to This Mac: no commands machine at all, from a new tab (the first start's
  // tab now shows its agent)
  await page.getByRole("button", { name: "New tab", exact: true }).click();
  await expect(box(page)).toBeVisible();
  await launcher(page).locator('.nt-chip[data-pop="nt:machine"]').click();
  // This Mac is the menu's first item (its label is the home's own name for it)
  await launcher(page).getByRole("menu").getByRole("menuitem").first().click();
  await box(page).fill("Back on this Mac");
  await box(page).press("Enter");
  await expect.poll(() => asked.filter((x) => x.path === "sessions").length).toBe(2);
  const local = asked.filter((x) => x.path === "sessions")[1].body;
  expect(local.commands_on).toBeUndefined();
  expect(local.commands_folder).toBeUndefined();
  // This Mac starts in the group's own folder here (the place's directory), the same kind of local folder
  expect(local.cwd).toBe("/work/demo");

  // the Lighthouse peer's run keeps its own machine and no commands folder: the peer's folder is its own
  await page.getByRole("button", { name: "New tab", exact: true }).click();
  await expect(box(page)).toBeVisible();
  await launcher(page).locator('.nt-chip[data-pop="nt:machine"]').click();
  await launcher(page)
    .getByRole("menuitem", { name: /Remote client/ })
    .click();
  await box(page).fill("On the peer");
  await box(page).press("Enter");
  await expect.poll(() => asked.filter((x) => x.path === "sessions").length).toBe(3);
  const peer = asked.filter((x) => x.path === "sessions")[2].body;
  expect(peer.machine).toBe("galaxia:peer");
  expect(peer.commands_on).toBeUndefined();
  expect(peer.commands_folder).toBeUndefined();

  // no app opens on a commands machine: its folder is not this Lighthouse's
  await page.getByRole("button", { name: "New tab", exact: true }).click();
  await expect(box(page)).toBeVisible();
  await launcher(page).locator('.nt-chip[data-pop="nt:machine"]').click();
  await launcher(page)
    .getByRole("menuitem", { name: /vm1 · commands/ })
    .click();
  await expect(launcher(page).getByRole("button", { name: "Notepad" })).toBeDisabled();
});
