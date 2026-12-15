import { appPanel, says } from "./app-home";
import { CLAUDE, GATHERER, openActor } from "./home";
import { appsListedAs, expect, fakePanelSocket, galaxiaAs, homeRouted, homeStill, openApp, PASS, test } from "./test";
import type { Page } from "@playwright/test";

const PEER = "test-peer";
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
  const asked = await galaxiaAs(page, {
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

test("the Browser's local-new policy overrides a named instance in a remote link", async ({ page }) => {
  await remoteAgent(page);
  await appsListedAs(page, (got, group) => {
    got.apps.find((app: { name: string }) => app.name === "scribe").remote_links = "local-new";
    if (group) got.instances.push({ ...instance("scribe", REMOTE), elsewhere: { name: PEER, up: true } });
    return got;
  });
  const asked = await galaxiaAs(page, {
    "apps.open": (args) => (args.app === "scribe" ? instance("scribe", LOCAL) : PASS),
  });
  await fakePanelSocket(page, LOCAL);
  await page.route("**/api/open?**", (route) => route.fulfill({ json: { done: URL } }));
  await openActor(page, CLAUDE);
  const href = `ag://scribe/?instance=${REMOTE}&url=${encodeURIComponent(URL)}`;
  await (await says(page, "remote-browser-named", `[Docs](${href})`)).click();
  await expect(appPanel(page, "scribe").locator("#opened")).toContainText(URL);
  expect(asked.made("apps.open").filter((a) => a.app === "scribe")).toEqual([{ app: "scribe", group: GATHERER }]);
});

for (const phase of ["open", "launch", "offline", "disconnect"] as const) {
  test(`a remote agent's app link selects the correct instance (${phase})`, async ({ page }) => {
    const up = phase !== "offline";
    const launch = phase === "launch" || phase === "disconnect";
    await remoteAgent(page, up);
    const here = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: "/" } });
    const local = ((await here.json()) as { id: string }).id;
    const there = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: FOLDER } });
    const remote = ((await there.json()) as { id: string }).id;
    await appsListedAs(page, (got, group) => {
      if (group) {
        got.instances = got.instances
          .filter((i: { id: string }) => !launch || i.id !== remote)
          .map((i: { id: string }) => (i.id === remote ? { ...i, elsewhere: { name: PEER, up } } : i));
      }
      return got;
    });
    const asked = await galaxiaAs(page, {
      "apps.open": (args) => {
        if (args.machine !== `galaxia:${PEER}`) return PASS;
        if (phase === "disconnect") throw Object.assign(new Error("The peer disconnected"), { kind: "unavailable" });
        return { ...instance("notepad", remote), folder: FOLDER };
      },
    });
    const target = phase === "open" || phase === "launch" ? remote : local;
    await openActor(page, CLAUDE);
    await (await says(page, "remote-app", "[Note](ag://notepad/note/12)")).click();
    const panel = page.locator(`.app-pane[data-app=notepad] iframe[src*="instance=${target}"]`);
    await expect(panel).toBeVisible();
    await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"12"}');
    expect(asked.made("apps.open").filter((a) => a.app === "notepad")).toEqual(
      launch ? [{ app: "notepad", group: GATHERER, folder: FOLDER, machine: `galaxia:${PEER}` }] : [],
    );
  });
}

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
    const asked = await galaxiaAs(page, {});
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
  const asked = await galaxiaAs(page, {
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
