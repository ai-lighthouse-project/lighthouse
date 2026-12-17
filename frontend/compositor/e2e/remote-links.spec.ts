import { appPanel, says } from "./app-home";
import { CLAUDE, GATHERER, openActor } from "./home";
import {
  appsListedAs,
  expect,
  fakePanelSocket,
  lighthouseAs,
  homeRouted,
  homeStill,
  openApp,
  PASS,
  test,
} from "./test";
import type { Page } from "@playwright/test";

const PEER = "test-peer";
const READER = "test-reader"; // the reader's Lighthouse, by its name
const FOLDER = "/vm/work/agent";
const URL = "https://example.com/docs";
const LOCAL = "0123456789abcdef";
const REMOTE = "fedcba9876543210";

async function remoteAgent(page: Page, up = true) {
  await homeRouted(page, (home) => {
    const actor = home.gatherers
      .find((g: { name: string }) => g.name === GATHERER)
      .agents.find((a: { harness: string }) => a.harness === "claude");
    actor.cwd = FOLDER;
    actor.instance = { name: PEER, home: "/vm", up };
    home.launch_instances = [{ id: PEER, name: PEER, machine: "vm", up }];
    home.this_instance = { id: "reader", name: READER, machine: "laptop" };
    home.machines = [...(home.machines ?? []), { name: "vm", state: "reachable" }];
    return home;
  });
  await homeStill(page);
}

const instance = (app: string, id: string) => ({
  id,
  app,
  gatherer: GATHERER,
  folder: null,
  title: app,
  name: "",
  data: {},
});

test("a remote agent's web link opens a fresh local Browser without its folder", async ({ page }) => {
  await remoteAgent(page);
  await appsListedAs(page, (got, group) => {
    got.apps.find((app: { name: string }) => app.name === "scribe").remote_links = "local-new";
    if (group) got.instances.push(instance("scribe", REMOTE));
    return got;
  });
  const asked = await lighthouseAs(page, {
    "apps.open": (args) => {
      if (args.app !== "scribe") return PASS;
      if (args.folder) throw Object.assign(new Error(`no directory ${args.folder}`), { kind: "invalid" });
      return instance("scribe", LOCAL);
    },
  });
  await fakePanelSocket(page, LOCAL);
  await page.route("**/api/open?**", (route) => route.fulfill({ json: { done: URL } }));
  await openActor(page, CLAUDE);
  await (await says(page, "remote-web", `[Docs](${URL})`)).click();
  await expect(appPanel(page, "scribe").locator("#opened")).toContainText(URL);
  expect(asked.made("apps.open").filter((a) => a.app === "scribe")).toEqual([{ app: "scribe", group: GATHERER }]);
});

test("a remote agent's link naming an instance opens it, whatever the app's remote_links says", async ({ page }) => {
  await remoteAgent(page);
  await appsListedAs(page, (got, group) => {
    got.apps.find((app: { name: string }) => app.name === "scribe").remote_links = "local-new";
    if (group) got.instances.push({ ...instance("scribe", REMOTE), elsewhere: { name: PEER, up: true } });
    return got;
  });
  const asked = await lighthouseAs(page, {
    "apps.open": (args) => (args.app === "scribe" ? instance("scribe", LOCAL) : PASS),
  });
  await fakePanelSocket(page, REMOTE);
  await page.route("**/api/open?**", (route) => route.fulfill({ json: { done: URL } }));
  await openActor(page, CLAUDE);
  const href = `ag://scribe/?instance=${REMOTE}&url=${encodeURIComponent(URL)}`;
  await (await says(page, "remote-browser-named", `[Docs](${href})`)).click();
  await expect(page.locator(`.app-pane[data-app=scribe] iframe[src*="instance=${REMOTE}"]`)).toBeVisible();
  await expect(appPanel(page, "scribe").locator("#opened")).toContainText(URL);
  expect(asked.made("apps.open").filter((a) => a.app === "scribe")).toEqual([]);
});

test("a remote agent's link naming no instance opens nothing: not one on its Lighthouse, not one here", async ({
  page,
}) => {
  await remoteAgent(page);
  await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: "/" } });
  const asked = await lighthouseAs(page, {});
  await openActor(page, CLAUDE);
  await (await says(page, "remote-app", "[Note](ag://notepad/note/12)")).click();
  await expect(page.locator(".pane-note")).toHaveText(
    "Notepad: the link names no instance (?instance=<id>) and asks for no new one (?new=1&machine=<machine>)",
  );
  await expect(page.locator(".app-pane[data-app=notepad]")).toHaveCount(0);
  expect(asked.made("apps.open").filter((a) => a.app === "notepad")).toEqual([]);
});

for (const phase of ["launch", "offline", "disconnect"] as const) {
  test(`a remote agent's link to a new one on \`local\` opens it on the agent's Lighthouse (${phase})`, async ({
    page,
  }) => {
    const up = phase !== "offline";
    await remoteAgent(page, up);
    const there = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: FOLDER } });
    const remote = ((await there.json()) as { id: string }).id;
    await appsListedAs(page, (got, group) => {
      if (group) got.instances = got.instances.filter((i: { id: string }) => i.id !== remote); // (not listed yet)
      return got;
    });
    const asked = await lighthouseAs(page, {
      "apps.open": (args) => {
        if (args.machine !== `lighthouse:${PEER}`) return PASS;
        if (phase === "disconnect") throw Object.assign(new Error("The peer disconnected"), { kind: "unavailable" });
        return { ...instance("notepad", remote), folder: FOLDER };
      },
    });
    await openActor(page, CLAUDE);
    await (await says(page, "remote-new", "[Note](ag://notepad/note/12?new=1&machine=local)")).click();
    const opens = () => asked.made("apps.open").filter((a) => a.app === "notepad");
    if (phase === "launch") {
      await expect(page.locator(`.app-pane[data-app=notepad] iframe[src*="instance=${remote}"]`)).toBeVisible();
      await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"12"}');
      expect(opens()).toEqual([{ app: "notepad", group: GATHERER, folder: FOLDER, machine: `lighthouse:${PEER}` }]);
      return;
    }
    await expect(page.locator(".pane-note")).toContainText(
      phase === "offline" ? `Notepad: ${PEER} is not running` : "The peer disconnected",
    );
    await expect(page.locator(".app-pane[data-app=notepad]")).toHaveCount(0); // nothing else opened instead
    expect(opens()).toHaveLength(phase === "offline" ? 0 : 1);
  });
}

test("a remote agent's link to a new one on the reader's Lighthouse opens it here, at the home", async ({ page }) => {
  await remoteAgent(page);
  const asked = await lighthouseAs(page, {});
  await openActor(page, CLAUDE);
  await (await says(page, "reader-new", `[Note](ag://notepad/note/3?new=1&machine=${READER})`)).click();
  await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"3"}');
  expect(asked.made("apps.open").filter((a) => a.app === "notepad")).toEqual([
    { app: "notepad", group: GATHERER, folder: "~" },
  ]);
});

for (const phase of ["reachable", "closed", "offline"] as const) {
  test(`a remote agent's named app link preserves its target (${phase})`, async ({ page }) => {
    const up = phase !== "offline";
    await remoteAgent(page, up);
    const here = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: "/" } });
    const local = ((await here.json()) as { id: string }).id;
    const there = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: FOLDER } });
    const remote = ((await there.json()) as { id: string }).id;
    await appsListedAs(page, (got, group) => {
      if (group) {
        got.instances = got.instances
          .filter((i: { id: string }) => phase !== "closed" || i.id !== remote)
          .map((i: { id: string }) => (i.id === remote ? { ...i, elsewhere: { name: PEER, up } } : i));
      }
      return got;
    });
    const asked = await lighthouseAs(page, {});
    await openActor(page, CLAUDE);
    const panel = (id: string) => page.frameLocator(`.app-pane[data-app=notepad] iframe[src*="instance=${id}"]`);
    if (phase !== "reachable") {
      await (await says(page, "local-note", `[Local note](ag://notepad/note/4?instance=${local})`)).click();
      await expect(panel(local).locator("#intent")).toHaveText('link note/<n> {"n":"4"}');
    }
    const target = phase === "reachable" ? local : remote;
    await (await says(page, "named-note", `[Named note](ag://notepad/note/12?instance=${target})`)).click();
    if (phase === "reachable") {
      await expect(panel(local).locator("#intent")).toHaveText('link note/<n> {"n":"12"}');
    } else {
      const error =
        phase === "closed"
          ? `Notepad: that one (${remote}) is closed`
          : `Notepad: instance ${remote} is on ${PEER}, which is not reachable`;
      await expect(page.locator(".pane-note")).toHaveText(error);
      await expect(panel(local).locator("#intent")).toHaveText('link note/<n> {"n":"4"}');
    }
    await expect(page.locator(".app-pane[data-app=notepad]")).toHaveCount(1);
    expect(asked.made("apps.open").filter((a) => a.app === "notepad")).toEqual([]);
  });
}

test("a local Files pane is rooted at the linked file's parent on the file machine", async ({ page }) => {
  await remoteAgent(page);
  await appsListedAs(page, (got) => {
    got.apps.find((app: { name: string }) => app.name === "shelf").remote_links = "local-new";
    return got;
  });
  const asked = await lighthouseAs(page, {
    "agents.paths": () => ({
      machine: "vm",
      paths: [
        { path: FOLDER, type: "folder" },
        { path: `${FOLDER}/src/probe.py`, type: "file" },
      ],
    }),
    "apps.open": (args) => (args.app === "shelf" ? { ...instance("shelf", LOCAL), folder: args.folder } : PASS),
  });
  await fakePanelSocket(page, LOCAL);
  await openActor(page, CLAUDE);
  await (await says(page, "remote-file", "[Probe](src/probe.py#L3)")).click();
  await expect(appPanel(page, "shelf").locator("#opened")).toContainText(`${FOLDER.slice(1)}/src/probe.py`);
  expect(asked.made("apps.open").filter((a) => a.app === "shelf")).toEqual([
    { app: "shelf", group: GATHERER, folder: `${FOLDER}/src`, machine: "vm" },
  ]);
});
