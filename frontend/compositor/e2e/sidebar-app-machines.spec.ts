// (step 27.3) Where an app opens, picked in the Sidebar's "+": each app's line of the menu has the Lighthouse instance it
// opens on picked in its "…" form's Runs on (step 34b: by instance) -- This Lighthouse first, then the instances it may
// run on -- where the home lists one besides its own, as the Agent line has (sidebar-starts.spec.ts). An app opened alone goes to apps.open with that machine and no folder
// (the home's are not there); one with an agent of its own carries the pick into its start box and on to apps.start.
// (32.4a) An app with a panel -- Notepad's, Scribe's -- is offered only where the platform runs: this server and its full
// clients ("mac", a client of this home), never a backend-only client ("vm", reached by the server).
import { GATHERER } from "./home";
import { openSidebar, side, sideBox, sideMenu, sidebarAs, openAppsMenu } from "./sidebar";
import { CLAUDE_CHANNEL, machine, moreOf, startable, startWith } from "./sidebar-starts-kit";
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
  const line = sideMenu(page).getByRole("group", { name: "Notepad", exact: true });
  const where = line.getByRole("combobox", { name: "Runs on", exact: true });
  await expect(line.getByRole("combobox")).toHaveCount(0); // (an app picks no harness, and where it runs in its "…")
  await moreOf(page, "Notepad").click();
  await expect(where).toHaveValue("local");
  await expect(where.locator("option")).toHaveText(["This Lighthouse", "mac · a full client"]);
  await expect(line.getByRole("combobox", { name: "Its commands on" })).toHaveCount(0); // (an agent's alone)
  // on This Lighthouse, as before: no machine named
  await line.getByRole("menuitem").click();
  await expect.poll(() => asked).toEqual([{ app: "notepad", group: GATHERER, folder: "/work/demo" }]);
  // on mac, a full client: (32.4c) Notepad works in a folder (per-folder), so the one an agent there would -- ~/<its
  // last part>, made there by the platform -- never the home's
  await openAppsMenu(page);
  await moreOf(page, "Notepad").click();
  await where.selectOption("mac");
  await startWith(page).getByRole("button", { name: "Start" }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ app: "notepad", group: GATHERER, folder: "~/demo", machine: "mac" });
  // an app with an agent of its own: the instance picked in its "…", then its box -- the app there, its agent here
  await openAppsMenu(page);
  const scribe = sideMenu(page).getByRole("group", { name: "Scribe…", exact: true });
  await moreOf(page, "Scribe…").click();
  await scribe.getByRole("combobox", { name: "Runs on", exact: true }).selectOption("mac");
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
// box offers none of this one's folders -- no suggestions, no Browse… -- and starts from ~ there, as the agent box does.
test("an app with an agent of its own started on another Lighthouse: its box starts from ~ there, none of this one's folders offered", async ({
  page,
}) => {
  const asked: Record<string, unknown>[] = [];
  await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], (home) => {
      home.start_group = GATHERER;
      home.launch_instances = [{ id: "peer", name: "Remote client", machine: "vm", up: true }];
    }),
    answers: {
      "apps.start": (a) => {
        asked.push(a);
        return { instance: { id: "app-2" }, session: { session_id: CLAUDE_CHANNEL, gatherer: GATHERER } };
      },
    },
  });
  await openSidebar(page);
  await openAppsMenu(page);
  const scribe = sideMenu(page).getByRole("group", { name: "Scribe…", exact: true });
  await moreOf(page, "Scribe…").click();
  await scribe.getByRole("combobox", { name: "Runs on", exact: true }).selectOption("galaxia:peer");
  await scribe.getByRole("menuitem").click();
  const box = sideBox(page);
  await expect(box.getByRole("textbox", { name: "Folder" })).toHaveValue("~");
  await expect(box.getByRole("combobox")).toHaveCount(0);
  await expect(box.getByRole("button", { name: "Browse…" })).toHaveCount(0);
  await expect(box.locator(".folders")).toHaveCount(0);
  await box.locator("button.go").first().click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "scribe", group: GATHERER, cwd: "~", harness: "claude", machine: "galaxia:peer" });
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
  const line = sideMenu(page).getByRole("group", { name: "Notepad", exact: true });
  const where = line.getByRole("combobox", { name: "Runs on", exact: true });
  await moreOf(page, "Notepad").click();
  await expect(where.locator("option")).toHaveText(["This Lighthouse", "mac · a full client"]); // as a group's "+" has it
  await where.selectOption("mac");
  await line.getByRole("menuitem").click();
  // on its own, on mac: (32.4c) the folder an agent there would work in
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "notepad", group: GATHERER, folder: "~/demo", machine: "mac", alone: true });
  await plus.click();
  const scribe = sideMenu(page).getByRole("group", { name: "Scribe…", exact: true });
  await moreOf(page, "Scribe…").click();
  await scribe.getByRole("combobox", { name: "Runs on", exact: true }).selectOption("mac");
  await scribe.getByRole("menuitem").click();
  const box = sideBox(page);
  await expect(box.locator(".head")).toHaveText("New Scribe on its own · on mac");
  await box.locator("button.go").first().click();
  await expect
    .poll(() => asked.at(-1))
    .toEqual({ app: "scribe", group: GATHERER, cwd: "/work/demo", harness: "claude", machine: "mac", alone: true });
});
