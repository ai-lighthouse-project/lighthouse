// SETTINGS' MACHINES (apps/settings: its Machines page; DESIGN.md, step 25, 1): the machines Lighthouse reaches -- This
// Mac first, each one added with its kind, connected or since when, its Python, the folder copied in -- adding one by
// its kind (a container on a machine added, a folder of this Mac copied in), the job's steps as it goes and what it
// asks answered (a folder there already), and removing one Lighthouse added, asked first; one added otherwise says how to
// take it off instead. The machines service's side (the panel's `lighthouse`'s machines.* calls, over its own connection)
// is the test's own here: adding a machine is the service's unit tests' and the live check's.
import type { Page } from "@playwright/test";
import { expect, holdCalls, test } from "./test";
import { open } from "./home";
import { openSettings, settings } from "./settings-app";

type Row = Record<string, unknown>;
const NOW = Date.now() / 1000;
const LOCAL = { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" };
const VM = {
  name: "vm",
  reach: ["gcloud", "compute", "ssh", "--zone", "z", "vm", "--project", "p", "--quiet", "--", "python3"],
  home: "~/.lighthouse-node",
  state: "reachable",
  since: NOW - 600,
  why: null,
  there: "/home/u/.lighthouse-node",
};
const BOX = {
  name: "box",
  reach: ["ssh", "box", "python3"],
  home: "~/.lighthouse-node",
  state: "unreachable",
  since: NOW - 60,
  why: "ssh: connect to host box port 22: Connection refused",
  there: null,
};
const known = (name: string, more: Row = {}): Row => ({
  name,
  listed: true,
  made: false,
  kind: null,
  python: null,
  hostname: null,
  home_dir: null,
  made_home: null,
  added: null,
  container: null,
  copied: null,
  ...more,
});

/** The machines service as the test plays it: its list, what it knows, its jobs -- each call the page makes of it
 * answered here and kept. */
async function machinesHome(page: Page) {
  const state = {
    listed: [LOCAL, VM, BOX] as Row[],
    details: [
      known("vm", { made: true, kind: "gcloud", python: "3.11.2", hostname: "instance-1", home_dir: "/home/u" }),
      known("box", { python: "3.9.6", hostname: "box" }),
    ] as Row[],
    jobs: [] as Row[],
    asked: [] as [string, Row][],
  };
  const kept =
    (call: string, fn: (args: Row) => unknown) =>
    (args: Row): unknown => {
      state.asked.push([call, args]);
      return fn(args);
    };
  await holdCalls(page, {
    "machines.list": () => state.listed,
    "machines.details": () => state.details,
    "machines.jobs": () => state.jobs,
    "machines.create": kept("machines.create", (a) => {
      const job = {
        id: "j1",
        what: "add",
        machine: a.name,
        title: `Adding ${String(a.name)}, a container on vm`,
        state: "running",
        error: "",
        steps: [
          { text: "Starting a container from python:3.11-slim", state: "done", said: "" },
          { text: "Checking Python there", state: "done", said: "Python 3.11.16 on c0ffee" },
          { text: "Asking where to copy it: /root/project is there already", state: "doing", said: "" },
        ],
        started: NOW,
        ended: null,
        result: {},
        asking: { id: "q1", kind: "folder_there", folder: "/root/project", machine: a.name, source: a.folder },
      };
      state.jobs = [job];
      return job;
    }),
    "machines.answer": kept("machines.answer", (a) => {
      const job = state.jobs[0] as Row & { steps: Row[] };
      state.jobs = [
        {
          ...job,
          state: "done",
          asking: null,
          ended: NOW,
          steps: [
            ...job.steps.slice(0, 2),
            { text: "Asking where to copy it: /root/project is there already", state: "done", said: `to ${a.folder}` },
            { text: "Copying /work/project", state: "done", said: `4 files (52 bytes) to ${a.folder}` },
            { text: "Adding it to Lighthouse", state: "done", said: "" },
            { text: "Connecting", state: "done", said: "connected" },
          ],
        },
      ];
      state.listed = [
        ...state.listed,
        { ...VM, name: "c2", reach: ["docker", "exec", "-i", "lighthouse-c2", "python3"] },
      ];
      state.details = [
        ...state.details,
        known("c2", {
          made: true,
          kind: "container",
          python: "3.11.16",
          hostname: "c0ffee",
          container: { name: "lighthouse-c2", host: "vm", image: "python:3.11-slim" },
          copied: { from: "/work/project", to: a.folder, how: "git", files: 4, bytes: 52 },
        }),
      ];
      return state.jobs[0];
    }),
    "machines.delete": kept("machines.delete", (a) => {
      state.listed = state.listed.filter((m) => m.name !== a.name);
      state.details = state.details.filter((m) => m.name !== a.name);
      state.jobs = [
        {
          id: "j2",
          what: "remove",
          machine: a.name,
          title: `Removing ${String(a.name)}`,
          state: "done",
          error: "",
          steps: [
            { text: "Taking it off Lighthouse's list", state: "done", said: "" },
            { text: "Deleting the container lighthouse-c2", state: "done", said: "lighthouse-c2 deleted" },
          ],
          started: NOW,
          ended: NOW,
          result: {},
          asking: null,
        },
      ];
      return state.jobs[0];
    }),
  });
  return state;
}

const machinesPage = (page: Page) => settings(page).locator("#part-machines");
const row = (page: Page, name: string) => machinesPage(page).locator(`.mc-row[data-machine="${name}"]`);

test("Settings' Machines: This Mac first, each machine connected or since when, Remove on each but This Mac", async ({
  page,
}) => {
  await machinesHome(page);
  await open(page);
  await openSettings(page);
  await settings(page).locator("#nav-machines").click();
  await expect(machinesPage(page)).toBeVisible();
  await expect(machinesPage(page).locator(".mc-row")).toHaveCount(3);
  await expect(machinesPage(page).locator(".mc-row").first()).toHaveAttribute("data-machine", "local");
  await expect(row(page, "local")).toContainText("This Mac");
  await expect(row(page, "vm")).toContainText("a gcloud VM");
  await expect(row(page, "vm")).toContainText(/connected since/);
  // (step 34) its Details, closed to begin with, each fact under its own heading
  await row(page, "vm").locator("details.mc-more > summary").click();
  await expect(row(page, "vm").locator(".mc-dl dt")).toContainText(["Host", "Python"]);
  await expect(row(page, "vm").locator(".mc-dl dd").first()).toHaveText("instance-1");
  await expect(row(page, "vm").getByRole("button", { name: "Remove" })).toBeVisible();
  await expect(row(page, "box")).toContainText(/unreachable since/);
  await expect(row(page, "box")).toContainText("Connection refused");
  await expect(row(page, "box").getByRole("button", { name: "Remove" })).toBeVisible(); // (step 34: on each one)
  await expect(row(page, "local").getByRole("button", { name: "Remove" })).toHaveCount(0);
});

test("adding a container on a machine with a folder copied in: the job's steps, its question answered, then removed", async ({
  page,
}) => {
  const state = await machinesHome(page);
  await open(page);
  await openSettings(page);
  await settings(page).locator("#nav-machines").click();
  await expect(row(page, "vm")).toBeVisible();
  await machinesPage(page).getByRole("button", { name: "Add a machine" }).click();
  const form = machinesPage(page).getByRole("form", { name: "Add a machine" });
  await expect(form).toContainText("Needs: Name, Server");
  await form.getByText("A container", { exact: true }).click();
  await form.locator('[name="name"]').fill("c2");
  await form.locator('[name="on"]').selectOption("vm");
  await form.locator('[name="folder"]').fill("/work/project");
  await expect(form.locator('[name="on"] option')).toHaveText(["This Mac", "vm"]); // (connected, not containers)
  await form.getByRole("button", { name: "Add", exact: true }).click();
  await expect(form).toBeHidden();
  expect(state.asked[0]).toEqual([
    "machines.create",
    { name: "c2", kind: "container", fields: { on: "vm" }, folder: "/work/project" },
  ]);

  // the job asks: /root/project is there already -- another folder there
  const job = machinesPage(page).locator('.mc-job[data-machine="c2"]');
  await expect(job).toContainText("Adding c2, a container on vm");
  await expect(job).toContainText("Python 3.11.16 on c0ffee");
  const ask = job.getByRole("group", { name: "Where to copy it" });
  await expect(ask).toContainText("/root/project is already on c2. Copy /work/project into it?");
  await ask.getByRole("button", { name: "Another folder" }).click();
  await ask.getByRole("textbox", { name: "Folder there" }).fill("/root/project-2");
  await ask.getByRole("button", { name: "Copy there" }).click();
  await expect(job).toContainText("4 files (52 bytes) to /root/project-2");
  await expect(job.locator(".mc-state")).toHaveText("done");
  expect(state.asked[1]).toEqual(["machines.answer", { job: "j1", choice: "other", folder: "/root/project-2" }]);
  await expect(row(page, "c2")).toContainText("a container on vm");
  await expect(row(page, "c2").locator(".mc-dl")).toContainText("/work/project → /root/project-2");

  // removed, asked first: its container goes with it
  await row(page, "c2").getByRole("button", { name: "Remove" }).click();
  const sure = row(page, "c2").getByRole("group", { name: "Remove c2" });
  await expect(sure).toContainText("Remove c2? Its container is deleted.");
  await sure.getByRole("button", { name: "Remove" }).click();
  await expect(row(page, "c2")).toHaveCount(0);
  expect(state.asked[2]).toEqual(["machines.delete", { name: "c2" }]);
  await expect(machinesPage(page).locator('.mc-job[data-machine="c2"]')).toContainText("lighthouse-c2 deleted");
});

test("Settings prepares a server move before enabling the switch", async ({ page }) => {
  let prepared = false;
  let paused = false;
  let ready = false;
  const calls = await holdCalls(page, {
    "machines.list": () => [LOCAL, VM],
    "machines.details": () => [known("vm", { made: true, kind: "gcloud" })],
    "machines.jobs": () => [],
    "machines.starting": () => ({
      available: true,
      ready,
      can_resume: paused,
      why: "",
      standbys: prepared ? [{ name: "standby", machine: "vm", folder: "/home/u/standby" }] : [],
    }),
    "machines.start": (args) => {
      if (args.what === "prepare-move") prepared = true;
      if (args.what === "abort-move") paused = false;
      return null;
    },
  });
  await open(page);
  await openSettings(page);
  await settings(page).locator("#nav-lighthouses").click();
  const panel = settings(page).locator("#part-lighthouses");
  await panel.getByRole("button", { name: "Move server…" }).click();
  const move = panel.getByRole("group", { name: "Move server" });
  await expect(move).toContainText("Copies every group and its history.");
  await expect(move.getByRole("combobox")).toHaveValue("vm");
  await move.getByLabel("New folder on the destination").fill("/home/u/standby");
  await move.getByRole("button", { name: "Prepare", exact: true }).click();
  const switchNow = move.getByRole("button", { name: "Switch now" });
  await expect(switchNow).toBeDisabled();
  expect(calls.filter((c) => c.call === "machines.start").map((c) => c.args)).toEqual([
    { what: "prepare-move", machine: "vm", folder: "/home/u/standby" },
  ]);
  await expect(move.getByRole("button", { name: "Resume source writes" })).toHaveCount(0);
  paused = true;
  await move.getByRole("button", { name: "Resume source writes" }).click();
  await expect(move.getByRole("button", { name: "Resume source writes" })).toHaveCount(0);
  ready = true;
  await expect(switchNow).toBeEnabled();
  await switchNow.click();
  await expect
    .poll(() => calls.filter((c) => c.call === "machines.start").map((c) => c.args))
    .toEqual([
      { what: "prepare-move", machine: "vm", folder: "/home/u/standby" },
      { what: "abort-move", machine: "local", path: "standby" },
      { what: "switch-move", machine: "local", path: "standby" },
    ]);
});

test("Settings stages a registered whole client, then switches to it", async ({ page }) => {
  let prepared = false;
  const calls = await holdCalls(page, {
    "machines.list": () => [LOCAL, VM],
    "machines.details": () => [known("vm", { made: true, kind: "gcloud" })],
    "machines.jobs": () => [],
    "machines.starting": (args) => ({
      available: true,
      ready: args.path === "existing" && prepared,
      can_prepare: args.path === "existing" && !prepared,
      why: "",
      standbys: [{ name: "existing", machine: "vm", folder: "/home/u/client", client: true }],
    }),
    "machines.start": (args) => {
      if (args.what === "prepare-client") prepared = true;
      return null;
    },
  });
  await open(page);
  await openSettings(page);
  await settings(page).locator("#nav-lighthouses").click();
  const panel = settings(page).locator("#part-lighthouses");
  await panel.getByRole("button", { name: "Move server…" }).click();
  const move = panel.getByRole("group", { name: "Move server" });
  await expect(move.getByLabel("Move destination")).toHaveValue("existing");
  const prepare = move.getByRole("button", { name: "Prepare client" });
  await expect(prepare).toBeVisible();
  await expect(move.getByRole("button", { name: "Switch now" })).toHaveCount(0);
  await prepare.click();
  await move.getByRole("button", { name: "Switch now" }).click();
  await expect
    .poll(() => calls.filter((c) => c.call === "machines.start").map((c) => c.args))
    .toEqual([
      { what: "prepare-client", machine: "local", path: "existing" },
      { what: "switch-move", machine: "local", path: "existing" },
    ]);
});
