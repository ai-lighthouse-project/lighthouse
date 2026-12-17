// (step 27.3) Where an app opens, picked in the Sidebar's "+": each app's line of the menu has the Lighthouse instance it
// opens on picked in its Runs on chip (step 34b: by instance) -- This Lighthouse first, then the instances it may
// run on -- where the home lists one besides its own, as the Agent line has (sidebar-starts.spec.ts). An app opened alone goes to apps.open with that machine and no folder
// (the home's are not there); one with an agent of its own carries the pick into its start box and on to apps.start.
// (32.4a) An app with a panel -- Notepad's, Scribe's -- is offered only where the platform runs: this server and its full
// clients ("mac", a client of this home), never a backend-only client ("vm", reached by the server).
import { GATHERER } from "./home";
import { openSidebar, side, sideBox, sidebarAs, openAppsMenu } from "./sidebar";
import {
  CLAUDE_CHANNEL,
  chipValue,
  lineChip,
  lineOf,
  lineOption,
  lineOptions,
  lineStart,
  machine,
  startable,
} from "./sidebar-starts-kit";
import { expect, oneProcess, test } from "./test";

oneProcess(); // (Esc in a popup of the Sidebar's, which closes it: e2e/test.ts)

test("the Apps menu with a start group (step 27.3): the instance picked in each one's '…' where the home lists another, the app opened or started there", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  const listed: string[] = []; // (what a box's Browse… listed, and where)
  await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], (home) => {
      home.start_group = GATHERER;
      home.machines = [machine("local"), { ...machine("mac"), client: true }, machine("vm")];
    }),
    answers: {
      "docs.listing": (a) => {
        listed.push(`here ${String(a.dir)}`);
        return { dir: String(a.dir), entries: [{ name: "api", dir: true }] };
      },
      "machines.listing": (a) => {
        listed.push(`${String(a.name)} ${String(a.dir)}`);
        return { dir: String(a.dir), home: "~", folders: [], more: false };
      },
      "apps.open": (a) => {
        asked.push(a);
        return { id: "app-1" };
      },
      "apps.start": (a) => {
        asked.push(a);
        return { instance: { id: "app-2" }, session: { session_id: CLAUDE_CHANNEL, gatherer: GATHERER } };
      },
    },
  });
  await openSidebar(page);
  await openAppsMenu(page);
  const line = lineOf(page, "Notepad");
  // (an app picks no harness and no folder: where it runs alone, its chip)
  await expect(lineChip(page, "Harness", "Notepad")).toHaveCount(0);
  await expect(lineChip(page, "Where", "Notepad")).toHaveCount(0);
  await expect(chipValue(page, "Runs on", "Notepad")).toHaveText("This Lighthouse");
  await lineChip(page, "Runs on", "Notepad").click();
  await expect(lineOptions(page, "Notepad")).toHaveText(["This Lighthouse", "mac · a full client"]);
  // on This Lighthouse, as before: no machine named
  await line.getByRole("menuitem").click();
  await expect.poll(() => asked).toEqual([{ app: "notepad", group: GATHERER, folder: "/work/demo" }]);
  // on mac, a full client: (32.4c) Notepad works in a folder (per-folder), so the one an agent there would -- ~/<its
  // last part>, made there by the platform -- never the home's
  await openAppsMenu(page);
  await lineChip(page, "Runs on", "Notepad").click();
  await lineOption(page, "mac · a full client", "Notepad").click();
  await lineStart(page, "Notepad").click();
  await expect.poll(() => asked.at(-1)).toEqual({ app: "notepad", group: GATHERER, folder: "~/demo", machine: "mac" });
  // an app with an agent of its own: the instance picked in its "…", then its box -- the app there, its agent here
  await openAppsMenu(page);
  const scribe = lineOf(page, "Scribe…");
  await lineChip(page, "Runs on", "Scribe…").click();
  await lineOption(page, "mac · a full client", "Scribe…").click();
  await scribe.getByRole("menuitem").click();
  const box = sideBox(page);
  await expect(box.locator(".head")).toHaveText("New Scribe · on mac");
  // (the app's machine was picked once, by Runs on: no second picker in its box. Its agent runs here, in its group's
  // folder, so Browse… walks this machine's folders -- never mac's)
  await expect(box.getByRole("combobox")).toHaveCount(0);
  await expect(box.getByRole("textbox", { name: "Folder" })).toHaveValue("/work/demo");
  await box.getByRole("button", { name: "Browse…" }).click();
  await expect(box.getByRole("group", { name: "Browse folders" }).locator(".b-dir")).toHaveText(["api"]);
  expect(listed).toEqual(["here /work/demo"]);
  await box.locator("button.go").first().click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "scribe", group: GATHERER, cwd: "/work/demo", harness: "claude", machine: "mac" });
});

// (step 43) An app with an agent of its own started on another Lighthouse of this server: its agent runs there, so its
// box offers none of this one's folders -- no suggestions -- and starts from ~ there, as the agent box does; (1.30) its
// Browse… walks that Lighthouse's own folders, listed there for the start's group.
test("an app with an agent of its own started on another Lighthouse: its box starts from ~ there, browsing its folders, none of this one's offered", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  const listed: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], (home) => {
      home.start_group = GATHERER;
      home.launch_instances = [{ id: "peer", name: "Remote client", machine: "vm", up: true }];
    }),
    answers: {
      "machines.listing": (a) => {
        listed.push(a);
        return { dir: "/home/vm", home: "/home/vm", folders: ["proj"], more: false };
      },
      "apps.start": (a) => {
        asked.push(a);
        return { instance: { id: "app-2" }, session: { session_id: CLAUDE_CHANNEL, gatherer: GATHERER } };
      },
    },
  });
  await openSidebar(page);
  await openAppsMenu(page);
  const scribe = lineOf(page, "Scribe…");
  await lineChip(page, "Runs on", "Scribe…").click();
  await lineOption(page, "Remote client · vm", "Scribe…").click();
  await scribe.getByRole("menuitem").click();
  const box = sideBox(page);
  await expect(box.getByRole("textbox", { name: "Folder" })).toHaveValue("~");
  await expect(box.getByRole("combobox")).toHaveCount(0);
  await expect(box.locator(".folders")).toHaveCount(0);
  await box.getByRole("button", { name: "Browse…" }).click();
  await expect(box.getByRole("group", { name: "Browse folders" }).locator(".b-dir")).toHaveText(["proj"]);
  expect(listed).toEqual([{ name: "lighthouse:peer", dir: "~", group: GATHERER }]);
  await box.locator("button.go").first().click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "scribe", group: GATHERER, cwd: "~", harness: "claude", machine: "lighthouse:peer" });
});

test("the list head's + app lines (step 31) keep the instance picked in each one's '…': an app on its own opened or started there", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: (h) => ({
      ...startable("/work/demo", ["claude"], (home) => {
        home.machines = [machine("local"), { ...machine("mac"), client: true }, machine("vm")];
      })(h),
      merged: true,
    }),
    answers: {
      "apps.open": (a) => {
        asked.push(a);
        return { id: "app-3", gatherer: "self:app:app-3" };
      },
      "apps.start": (a) => {
        asked.push(a);
        const own = `self:${CLAUDE_CHANNEL}`;
        return { instance: { id: "app-4", gatherer: own }, session: { session_id: CLAUDE_CHANNEL, gatherer: own } };
      },
    },
  });
  await openSidebar(page);
  const plus = side(page).getByRole("button", { name: "New app", exact: true });
  await plus.click();
  const line = lineOf(page, "Notepad");
  await lineChip(page, "Runs on", "Notepad").click();
  await expect(lineOptions(page, "Notepad")).toHaveText(["This Lighthouse", "mac · a full client"]); // as a group's "+"
  await lineOption(page, "mac · a full client", "Notepad").click();
  await line.getByRole("menuitem").click();
  // on its own, on mac: (32.4c) the folder an agent there would work in
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "notepad", group: GATHERER, folder: "~/demo", machine: "mac", alone: true });
  await plus.click();
  const scribe = lineOf(page, "Scribe…");
  await lineChip(page, "Runs on", "Scribe…").click();
  await lineOption(page, "mac · a full client", "Scribe…").click();
  await scribe.getByRole("menuitem").click();
  const box = sideBox(page);
  await expect(box.locator(".head")).toHaveText("New Scribe on its own · on mac");
  await box.locator("button.go").first().click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "scribe", group: GATHERER, cwd: "/work/demo", harness: "claude", machine: "mac", alone: true });
});
