// An agent's hover card (DESIGN.md, step 25.3): its Chat and its executor -- (34c) "Its commands on <instance> ·
// <folder>", its trouble said -- and a click on the executor the picker (the start box's popup): the instances, this first,
// then a folder there, then Move -- agents.executor, here answered by the test; a refusal said in the picker. And (25.5)
// a task's card: each agent's executor on a small line under its row, a click on it the same picker for that agent.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { CLAUDE, GATHERER, NOW, open } from "./home";
import { Refused } from "./list-calls";
import { sideBox, sideCard, side, sidebarAs } from "./sidebar";
import { expect, openApp, test } from "./test";

/** the folder the test's actors work in, as the home lists them */
const CWD = "/w/demo";
type Home = Record<string, unknown>;
type Group = { name: string; agents: Record<string, unknown>[] };
type Args = Record<string, unknown>;

const MACHINES = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
  {
    name: "box",
    reach: ["sh"],
    home: "~/.lighthouse-node",
    state: "reachable",
    since: null,
    why: null,
    there: "/r/.g",
  },
  {
    name: "vm",
    reach: ["ssh", "vm"],
    home: "~/.lighthouse-node",
    state: "unreachable",
    since: NOW - 300,
    why: "its link ended",
    there: null,
  },
];

test("an agent's card shows its Chat and its executor; its executor picked onto another machine and folder", async ({
  page,
}) => {
  const moved: Args[] = [];
  await sidebarAs(page, {
    home: (home: Home) => {
      for (const g of home.gatherers as Group[]) for (const a of g.agents) a.cwd = CWD;
      return { ...home, machines: MACHINES };
    },
    answers: {
      "agents.executor": (args) => {
        moved.push(args);
        if (args.machine === "vm")
          throw new Refused("gone", "Executor: machine vm is unreachable since 10:00: its link ended");
        return { id: "e2", app: "executor", gatherer: GATHERER, folder: args.folder, machine: args.machine };
      },
    },
  });
  await open(page);
  const row = side(page).locator("#agents .agent:not([data-of-app])").filter({ hasText: CLAUDE });
  await row.hover();
  const card = sideCard(page);
  await expect(card).toBeVisible();
  // its Chat, and its executor: none of its own here (an agent from before step 25), so the Local one at its folder
  await expect(card.locator(".c-parts .c-row")).toHaveText(["Chat", `Its commands on This Lighthouse · ${CWD}`]);
  await card.locator(".c-parts .c-exec").click();
  const box = sideBox(page);
  await expect(box).toBeVisible();
  await expect(card).toBeHidden(); // (one popup at a time: the picker where the card was)
  await expect(box.locator(".head")).toContainText(`now This Lighthouse · ${CWD}`);
  const radios = box.getByRole("radio");
  await expect(radios).toHaveText([
    "This Lighthousenow",
    "box · a backend-only client",
    /^vm · a backend-only clientunreachable since/,
  ]);
  const folder = box.getByRole("textbox", { name: "Folder" });
  await expect(folder).toHaveValue(CWD);
  await expect(folder).toBeFocused(); // (the keys its own as it opens)
  // a machine it cannot reach: refused, said in the picker, which stays
  await radios.nth(2).click();
  await expect(folder).toHaveValue("~/demo"); // its folder's name under that machine's home
  await box.getByRole("button", { name: "Move" }).click();
  await expect(box.locator(".err")).toHaveText("Executor: machine vm is unreachable since 10:00: its link ended");
  // another, at a folder typed there: moved, the picker gone
  await radios.nth(1).click();
  await folder.fill("~/work/demo");
  await folder.press("Enter");
  await expect(box).toBeHidden();
  expect(moved).toEqual([
    { group: GATHERER, channel: expect.any(String), machine: "vm", folder: "~/demo" },
    { group: GATHERER, channel: moved[0].channel, machine: "box", folder: "~/work/demo" },
  ]);
});

test("a task's card shows each agent's executor under its row, and a click on it opens the picker for that agent (25.5)", async ({
  page,
}) => {
  // a real agent (POST /api/sessions, the "+"'s way: its own executor) with a Notepad it is put with (openApp, an app's
  // own agent as the harness makes one): a task row, whose card has the agent's row and its executor under it
  const cwd = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "task-exec-")));
  const moved: Args[] = [];
  await sidebarAs(page, {
    answers: {
      "agents.executor": (args) => {
        moved.push(args);
        return { id: "e2", app: "executor", gatherer: GATHERER, folder: args.folder, machine: args.machine };
      },
    },
  });
  const started = (await (
    await page.request.post("/api/sessions", { data: { gatherer: GATHERER, cwd, harness: "claude" } })
  ).json()) as { session_id: string };
  const agent = started.session_id;
  let pad = "";
  try {
    expect(agent).toBeTruthy();
    const opened = await openApp(page, {
      data: { app: "notepad", gatherer: GATHERER, folder: cwd, channel: agent },
    });
    pad = ((await opened.json()) as { id: string }).id;
    type Listed = { items: Record<string, string>; instances: Record<string, { app: string; agent?: string }> };
    const now = (await (await page.request.get("/api/home")).json()) as Listed;
    const task = now.items[agent];
    expect(task).toMatch(/^task:/);
    expect(now.items[`app:${pad}`]).toBe(task); // (the Notepad in the agent's task)
    const own = Object.entries(now.instances).find(([, i]) => i.app === "executor" && i.agent === agent);
    expect(own).toBeTruthy();
    expect(now.items[`app:${own![0]}`]).not.toBe(task); // (its executor in no task: DESIGN.md step 44)

    await open(page);
    const row = side(page).locator(`#agents .agent.task[data-key="${GATHERER}/${task}"]`);
    await row.hover();
    const card = sideCard(page);
    await expect(card).toBeVisible();
    // the agent's row, its executor under it -- its machine and folder (cut at its start, whole in its title) -- then
    // the Notepad's row; no row of the executor's own
    const shown = cwd.length > 20 ? "…" + cwd.slice(-19) : cwd;
    const under = card.locator(".c-tree .c-exec.c-under");
    await expect(under).toHaveText([`Its commands on This Lighthouse · ${shown}`]); // (34c: by instance, any machine)
    await expect(under).toHaveAttribute("title", new RegExp(`: ${cwd.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`));
    await expect(card.locator(".c-tree .c-task-row .nm")).toHaveText(["No message yet", /^Notepad/]);
    // a click on it: the picker of where that agent runs its commands, where the card was
    await under.click();
    const box = sideBox(page);
    await expect(box).toBeVisible();
    await expect(card).toBeHidden();
    await expect(box.locator(".head")).toContainText("now This Lighthouse");
    const folder = box.getByRole("textbox", { name: "Folder" });
    await expect(folder).toHaveValue(cwd);
    await folder.fill(path.join(cwd, "elsewhere"));
    await folder.press("Enter");
    await expect(box).toBeHidden();
    expect(moved).toEqual([{ group: GATHERER, channel: agent, machine: "local", folder: path.join(cwd, "elsewhere") }]);
  } finally {
    // the agent forgotten, its executor closed with it; the Notepad closed: the home as it was for the tests after
    if (pad) await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: pad } });
    if (agent) await page.request.post("/api/discard", { data: { session_id: agent } });
    fs.rmSync(cwd, { recursive: true, force: true });
  }
});
