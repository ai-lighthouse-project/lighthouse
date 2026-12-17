// Chat's Details starts with the agent's own section (DESIGN.md, step 25.4): its harness; its executor -- (34c) "Its
// commands on <instance> · <folder>" -- and Change..., the picker the Sidebar's card opens (the instances, this first, a folder
// there, then Move: agents.executor, here answered by the test; a refusal said in the picker, which stays), the row
// following the home once moved; and the other apps given to it -- one with no panel only listed, one with a panel
// shown by a click (a link naming its instance: the page shows it, as it is). And (25.5) an agent with no executor of
// its own: the row says where its commands run now and that it is not its own, Change... giving it its own. (Step 35)
// Its group -- who it shares context with -- and Change…: the other groups and on its own, each saying what changes,
// one picked asked once, then tree.regroup (Chat's capability `regroup`), here answered by the test.
import type { Page } from "@playwright/test";
import { chat, closePanel, expect, lighthouseAs, homeAs, test, type Args } from "./test";
import { CLAUDE, GATHERER, NOW, openActor } from "./home";
import { Refused } from "./list-calls";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
/** the folder the agent works in, as the home lists it */
const CWD = "/w/demo";
type Home = Record<string, unknown>;
type Group = { name: string; agents: Record<string, unknown>[] };
type Instance = Record<string, unknown> & { id: string; app: string; attached?: string[] };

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
const notepad = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");
const instanceIn = async (page: Page) =>
  new URL((await notepad(page).locator("iframe").getAttribute("src")) || "").searchParams.get("instance") || "";

test("Details starts with the agent: its harness, its executor moved from there, the apps given to it", async ({
  page,
}) => {
  // the agent's own executor where the test says it is (`at`), a panel-less app given to it, and the Notepad opened
  // below attached to it
  let at: { machine: string; folder: string } = { machine: "local", folder: CWD },
    pad = "";
  const own = (): Instance => ({
    id: "x-demo",
    app: "executor",
    gatherer: GATHERER,
    folder: at.folder,
    title: "",
    data: {},
    name: "",
    attached: [CLAUDE_CHANNEL],
    agent: CLAUDE_CHANNEL,
    ...(at.machine === "local" ? {} : { machine: at.machine }),
  });
  const homes = await homeAs(page, (home: Home) => {
    for (const g of home.gatherers as Group[]) for (const a of g.agents) if (a.channel === CLAUDE_CHANNEL) a.cwd = CWD;
    const instances = { ...((home.instances as Record<string, Instance>) || {}) };
    instances["x-demo"] = own();
    instances["f-demo"] = { ...own(), id: "f-demo", app: "lighthouse", folder: CWD };
    delete instances["f-demo"].agent;
    delete instances["f-demo"].machine;
    if (pad && instances[pad]) instances[pad] = { ...instances[pad], attached: [CLAUDE_CHANNEL] };
    return { ...home, machines: MACHINES, instances };
  });
  const moved: Args[] = [];
  await lighthouseAs(page, {
    "agents.executor": (args) => {
      moved.push(args);
      if (args.machine === "vm")
        throw new Refused("gone", "Executor: machine vm is unreachable since 10:00: its link ended");
      return { id: "x-demo-2", app: "executor", gatherer: GATHERER, folder: args.folder, machine: args.machine };
    },
  });
  await openActor(page, CLAUDE);
  // a Notepad of the group (a link to it opened, then its panel closed): attached to the agent, as the home says next
  await chat(page)
    .locator("#pane-here")
    .evaluate((here) => {
      const ag = (window as unknown as { agChat: { ui: { markdown: (t: string) => HTMLElement } } }).agChat;
      const box = ag.ui.markdown("[note 1](ag://notepad/note/1?new=1&machine=local)");
      box.id = "said-pad";
      Object.assign(box.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
      here.append(box);
    });
  await chat(page).locator("#said-pad a").click();
  await expect(notepad(page)).toHaveCount(1);
  pad = await instanceIn(page);
  expect(pad).not.toBe("");
  await closePanel(page, notepad(page));
  await expect(notepad(page)).toHaveCount(0);
  homes.again();

  await chat(page).locator("#controls .details-btn").last().click();
  const section = chat(page).locator(".drawer .agent-own");
  await expect(section).toBeVisible();
  await expect(section.locator(".own-row .nm")).toHaveText([
    "Claude Code",
    "This Lighthouse", // (32.3d1: where it runs -- the home's own; 34c: by instance)
    `Its commands on This Lighthouse · ${CWD}`,
    GATHERER, // (step 35: its group)
  ]);
  await expect(section.locator(".own-apps .own-app .nm")).toHaveText([/^Notepad/, "Lighthouse"]);
  await expect(section.locator(".own-app.none .what")).toHaveText("no panel");

  // Change...: the picker under the row, its folder box given the keys
  await section.locator(".own-row.exec").getByRole("button", { name: "Change…" }).click();
  const box = section.locator(".executor-box");
  await expect(box.locator(".head")).toContainText(`now This Lighthouse · ${CWD}`);
  const radios = box.getByRole("radio");
  await expect(radios).toHaveText([
    "This Lighthousenow",
    "box · a backend-only client",
    /^vm · a backend-only clientunreachable since/,
  ]);
  const folder = box.getByRole("textbox", { name: "Folder" });
  await expect(folder).toHaveValue(CWD);
  await expect(folder).toBeFocused();
  // a machine it cannot reach: refused, said in the picker, which stays
  await radios.nth(2).click();
  await expect(folder).toHaveValue("~/demo");
  await box.getByRole("button", { name: "Move" }).click();
  await expect(box.locator(".err")).toHaveText("Executor: machine vm is unreachable since 10:00: its link ended");
  await expect(box).toBeVisible();
  // another, at a folder typed there: moved, the picker gone, and the row as the home says it next
  await radios.nth(1).click();
  await folder.fill("~/work/demo");
  await folder.press("Enter");
  await expect(box).toHaveCount(0);
  expect(moved).toEqual([
    { group: GATHERER, channel: CLAUDE_CHANNEL, machine: "vm", folder: "~/demo" },
    { group: GATHERER, channel: CLAUDE_CHANNEL, machine: "box", folder: "~/work/demo" },
  ]);
  at = { machine: "box", folder: "~/work/demo" };
  homes.again();
  await expect(section.locator(".own-row.exec .nm")).toHaveText("Its commands on box · ~/work/demo");

  // an app given to it with a panel: shown by a click, that instance
  await section.locator("button.own-app[data-app=notepad]").click();
  await expect(notepad(page)).toHaveCount(1);
  expect(await instanceIn(page)).toBe(pad);
  const panel = notepad(page).frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  await expect(panel.locator("#intent")).toHaveText(""); // (shown as it is: no place in it asked of it)
  await closePanel(page, notepad(page));
});

test("Details of an agent with no executor of its own says where its commands run now, and Change... gives it its own (25.5)", async ({
  page,
}) => {
  // the test home's agent, started before step 25: no executor of its own -- its commands go to a Local one at its folder
  await homeAs(page, (home: Home) => {
    for (const g of home.gatherers as Group[]) for (const a of g.agents) if (a.channel === CLAUDE_CHANNEL) a.cwd = CWD;
    return { ...home, machines: MACHINES };
  });
  const moved: Args[] = [];
  await lighthouseAs(page, {
    "agents.executor": (args) => {
      moved.push(args);
      return { id: "x-own", app: "executor", gatherer: GATHERER, folder: args.folder, agent: CLAUDE_CHANNEL };
    },
  });
  await openActor(page, CLAUDE);
  await chat(page).locator("#controls .details-btn").last().click();
  const section = chat(page).locator(".drawer .agent-own");
  const row = section.locator(".own-row.exec");
  await expect(row.locator(".nm")).toHaveText(`Its commands on This Lighthouse · ${CWD}`);
  await expect(row.locator(".via")).toHaveText("not its own yet");
  await expect(row).toHaveAttribute("title", /Change\.\.\. gives it its own/);
  // Change...: where it runs now offered, Move -- agents.executor, which opens its own there
  await row.getByRole("button", { name: "Change…" }).click();
  const box = section.locator(".executor-box");
  await expect(box.getByRole("textbox", { name: "Folder" })).toHaveValue(CWD);
  await box.getByRole("button", { name: "Move" }).click();
  await expect(box).toHaveCount(0);
  expect(moved).toEqual([{ group: GATHERER, channel: CLAUDE_CHANNEL, machine: "local", folder: CWD }]);
});

test("(step 35) Details' Group row: its group; Change… offers the others and on its own, asks once, then regroups", async ({
  page,
}) => {
  await homeAs(page, (home: Home) => {
    const groups = home.gatherers as Group[];
    const demo = groups.find((g) => g.name === GATHERER)!;
    const other = demo.agents.find((a) => a.channel !== CLAUDE_CHANNEL)!;
    groups.push({ ...demo, name: "lab", agents: [{ ...other, channel: "1ab00000-0000-4000-8000-0000000000a1" }] });
    return home;
  });
  const asked: Args[] = [];
  await lighthouseAs(page, {
    "tree.regroup": (args) => {
      asked.push(args);
      return { regrouped: { to: args.to, actors: args.items, apps: [] } };
    },
  });
  await openActor(page, CLAUDE);
  await chat(page).locator("#controls .details-btn").last().click();
  const section = chat(page).locator(".drawer .agent-own");
  const row = section.locator(".own-row.group");
  await expect(row.locator(".lbl")).toHaveText("Context Group:");
  await expect(row.locator(".nm")).toHaveText(GATHERER);
  await row.getByRole("button", { name: "Change…" }).click();
  const box = section.locator(".group-box");
  await expect(box.locator("button[data-to]")).toHaveText(["lab1 agent", "On its ownno one"]);
  await box.locator('button[data-to="lab"]').click();
  await expect(box.locator(".head")).toHaveText(/ in lab\?$/);
  await expect(box.locator(".said")).toHaveText(
    /^It shares context with lab's 1 agent, no longer demo's, from its next call/,
  );
  expect(asked).toEqual([]); // (asked first)
  await box.getByRole("button", { name: "Put it in lab" }).click();
  await expect(box).toHaveCount(0);
  expect(asked).toEqual([{ to: "lab", items: [CLAUDE_CHANNEL] }]);
});
