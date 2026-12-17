// A NEW TAB's "Where" chip -- the machine and the folder there, one box -- with a SSH or backend machine (1.28), on the
// same successful start, filing and first send as new-tab.spec.ts (newTabHome's fixture, not replaced): Browse lists the
// picked machine's folders (machines.listing asks that machine); the folder picked there is the commands' folder
// (commands_on + commands_folder) while the agent starts in this Lighthouse's folder; switching back to This Mac starts
// the agent with no commands machine; another Lighthouse of the server (1.30): Browse lists its own folders, asked for
// the start's group, and the agent starts there in the folder picked. An app never opens on a commands machine.
import type { Page } from "@playwright/test";
import { expect, test } from "./test";
import { launcher } from "./launcher";
import { box, chip, chipButton, FOLDER, newTabHome, pickWhere, STARTED, type Home } from "./new-tab-home";

type Args = Record<string, unknown>;
type Conn = {
  replies: ((call: string, args: Args, value: unknown) => unknown)[];
  answers: Record<string, (args: Args) => unknown>;
};

const REMOTE_HOME = "/home/vm";
const REMOTE_FOLDER = "/home/vm/work/proj/build"; // (neither the remote home nor This Mac's folder /work/demo)

test("a SSH machine's commands run there, picked in Browse: the agent here, its commands in the folder picked there; a peer's own folders", async ({
  page,
}: {
  page: Page;
}) => {
  const { asked, routed } = await newTabHome(page);
  const listed: { name: string; dir: string; group?: string }[] = [];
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
    const a = args as { name: string; dir?: string; group?: string };
    listed.push({ name: a.name, dir: String(a.dir ?? ""), ...(a.group ? { group: a.group } : {}) });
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

  // Where offers the SSH machine as commands, beside the peers; choosing it puts the folder at its home there; Browse
  // asks the picked machine, lists its folders; a folder gone into and used is the folder there
  await chipButton(page, "where").click();
  const where = launcher(page).getByRole("dialog", { name: "Where it works" });
  const machine = where.getByRole("combobox", { name: "Machine" });
  await expect(machine.locator("option")).toHaveText([/./, "Remote client · vm", "vm1 · commands"]);
  await machine.selectOption("vm1");
  await expect(where.getByRole("textbox", { name: "Working directory" })).toHaveValue("~");
  await where.getByRole("button", { name: "Browse…" }).click();
  const browse = where.getByRole("group", { name: "Browse folders" });
  await expect(browse.locator(".b-dir")).toHaveText(["work", "notes"]);
  await browse.getByRole("listitem").filter({ hasText: "work" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["proj"]);
  await browse.getByRole("listitem").filter({ hasText: "proj" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["build"]);
  expect(listed.at(-1)).toEqual({ name: "vm1", dir: `${REMOTE_HOME}/work/proj` }); // (no group: no launch there)
  await browse.getByRole("listitem").filter({ hasText: "build" }).click();
  await where.getByRole("button", { name: "Use" }).click();
  await expect(chip(page, "where")).toHaveText(`vm1 · commands · ${REMOTE_FOLDER}`);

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
  await pickWhere(page, "local");
  await box(page).fill("Back on this Mac");
  await box(page).press("Enter");
  await expect.poll(() => asked.filter((x) => x.path === "sessions").length).toBe(2);
  const local = asked.filter((x) => x.path === "sessions")[1].body;
  expect(local.commands_on).toBeUndefined();
  expect(local.commands_folder).toBeUndefined();
  // This Mac starts in the group's own folder here (the place's directory), the same kind of local folder
  expect(local.cwd).toBe("/work/demo");

  // the Lighthouse peer's run: its own folders browsed -- listed there, for the group the start goes in -- and the agent
  // started there in the folder picked, no commands folder (one form: nothing asked after)
  await page.getByRole("button", { name: "New tab", exact: true }).click();
  await expect(box(page)).toBeVisible();
  await chipButton(page, "where").click();
  await where.getByRole("combobox", { name: "Machine" }).selectOption("lighthouse:peer");
  await expect(where.locator(".folders")).toHaveCount(0); // (this Lighthouse's agents' folders are never the peer's)
  await where.getByRole("button", { name: "Browse…" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["work", "notes"]);
  expect(listed.at(-1)).toEqual({ name: "lighthouse:peer", dir: "~", group: "demo" });
  await browse.getByRole("listitem").filter({ hasText: "work" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["proj"]);
  await where.getByRole("button", { name: "Use" }).click();
  await expect(chip(page, "where")).toHaveText(`Remote client · vm · ${REMOTE_HOME}/work`);
  await box(page).fill("On the peer");
  await box(page).press("Enter");
  await expect.poll(() => asked.filter((x) => x.path === "sessions").length).toBe(3);
  const peer = asked.filter((x) => x.path === "sessions")[2].body;
  expect(peer.machine).toBe("lighthouse:peer");
  expect(peer.cwd).toBe(`${REMOTE_HOME}/work`);
  expect(peer.commands_on).toBeUndefined();
  expect(peer.commands_folder).toBeUndefined();

  // no app opens on a commands machine: its folder is not this Lighthouse's
  await page.getByRole("button", { name: "New tab", exact: true }).click();
  await expect(box(page)).toBeVisible();
  await pickWhere(page, "vm1");
  await expect(launcher(page).getByRole("button", { name: "Notepad" })).toBeDisabled();
});
