// WHERE A LINK OPENS (DESIGN.md, step 29.4: features/layout/pane-links.ts, windows.ts). A link clicked to something in
// an app opens its panel where the reader chose for that app (Settings' Apps page, the platform's app_settings.json:
// "links") -- unless chosen, in a new window for an app every agent of the group uses (Shelf here: no agent is ever
// attached to it), else here, above what is shown (Notepad). In the desktop app -- played here: e2e/desktop-windows.ts
// -- "window" asks for a window of its own showing the app's panel, its spec carrying the link, which that window's page
// hands the panel once it is made; a window already showing the app is brought in front, handed the link there. "tab"
// shows it as a click on its row does: a tab of its own. In a browser there are no windows: as before, here
// (app-links.spec.ts).
import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { appFrame, chat, closePanel, expect, openApp, test } from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { appPane, appPanel, project } from "./app-home";
import { desktopWindows, windowPage } from "./desktop-windows";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");

/** A message's words in the actor's pane, drawn as Chat draws them: its link. */
async function says(page: Page, id: string, md: string) {
  await chat(page)
    .locator("#pane-here")
    .evaluate(
      (here, [id, text]) => {
        const ag = (window as unknown as { agChat: { ui: { markdown: (t: string) => HTMLElement } } }).agChat;
        const box = ag.ui.markdown(text);
        box.id = id;
        Object.assign(box.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
        here.append(box);
      },
      [id, md],
    );
  return chat(page).locator(`#${id} a`);
}
/** App `app`'s choice of where its links open, kept by the platform (as Settings' Apps page keeps it). */
async function linksOpen(page: Page, app: string, links: string) {
  const r = await page.request.post("/api/apps/settings", { data: { app, links } });
  expect(r.ok()).toBe(true);
  expect(await r.json()).toEqual({ links });
}
/** A Shelf on a project of its own, as one opened from the menu is (the group's: in no task) -> its id, a file there. */
async function shelfOpen(page: Page): Promise<{ id: string; file: string }> {
  const { repo } = project();
  const file = path.join(repo, "paths.txt");
  fs.writeFileSync(file, "one\ntwo\nthree\n");
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  return { id: ((await opened.json()) as { id: string }).id, file };
}
const closeApp = (page: Page, id: string) =>
  page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });

test("the platform lists where each app's links open: a new window for the group's, here for a task's", async ({
  page,
}) => {
  const got = await page.request.get("/api/apps");
  const apps = ((await got.json()) as { apps: { name: string; links_open?: string }[] }).apps;
  const of = (n: string) => apps.find((a) => a.name === n)?.links_open;
  expect([of("shelf"), of("notepad"), of("scribe")]).toEqual(["window", "here", "here"]);
});

test("in the desktop app, a link to the group's app opens it in a window of its own, handed the link there", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  const { id, file } = await shelfOpen(page);
  try {
    await openActor(page, CLAUDE);
    await (await says(page, "said-w1", `In [paths.txt](${file}#L2).`)).click();
    await expect.poll(async () => (await app.asked()).length).toBe(1);
    const [{ spec, at }] = await app.asked();
    expect(spec).toMatchObject({ kind: "item", group: GATHERER, item: `app:${id}`, app: "shelf" });
    expect(JSON.parse(spec.hand)).toMatchObject({
      intent: "link",
      data: { form: "file/<path...>", values: { path: file.slice(1) }, part: "L2" },
    });
    // (29.7) nowhere said: the desktop app opens it as a browser's new window, as big as this one, down and right
    expect(at).toBeNull();
    await expect(appPane(page, "shelf").filter({ visible: true })).toHaveCount(0); // not here
    await expect(page.locator("#pane-here")).toBeVisible();
    // that window's page: the Shelf alone in its one tab, handed the link once its panel is made -- once
    const own = await windowPage(page, spec);
    await expect(appPanel(own.page, "shelf").locator("#opened")).toHaveText(
      `link file/<path...> ${JSON.stringify({ path: file.slice(1) })} L2`,
    );
    expect(await own.page.evaluate(() => sessionStorage.getItem("lighthouse.window.handed"))).toBe("1");
    // a link to it again, now that another window shows it: that window in front, handed the link -- no other window
    await app.elsewhere({ tasks: [`${GATHERER}\u0000app:${id}`], items: [`${GATHERER}\u0000app:${id}`] });
    await (await says(page, "said-w2", `[it](file://${file}:3)`)).click();
    await expect
      .poll(async () => (await app.said()).filter((s) => s.startsWith("go ")))
      .toEqual([expect.stringContaining(`${GATHERER} app:${id} {"intent":"link"`)]);
    expect(await app.asked()).toHaveLength(1);
    const said = (await app.said()).find((s) => s.startsWith("go "))!;
    const hand = said.slice(said.indexOf("{"));
    // ... and that window, told so, shows it and hands its panel the link
    await own.app.go(GATHERER, `app:${id}`, hand);
    await expect(appPanel(own.page, "shelf").locator("#opened")).toHaveText(
      `link file/<path...> ${JSON.stringify({ path: file.slice(1) })} L3`,
    );
    await own.page.close();
  } finally {
    await closeApp(page, id);
  }
});

test("a task's app's link opens here; chosen a new window, in one of its own; chosen a new tab, in a tab", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  const notepad = appPane(page, "notepad").filter({ visible: true });
  // the group's Notepad, which each link names (an agent's link opens only the instance it names)
  const got = await page.request.get(`/api/apps?gatherer=${GATHERER}`);
  const open = ((await got.json()) as { instances: { id: string; app: string }[] }).instances.find(
    (i) => i.app === "notepad",
  );
  const pad =
    open?.id ??
    (
      (await (await page.request.post("/api/apps/open", { data: { app: "notepad", gatherer: GATHERER } })).json()) as {
        id: string;
      }
    ).id;
  try {
    await openActor(page, CLAUDE);
    await (await says(page, "said-t1", `[note 3](ag://notepad/note/3?instance=${pad})`)).click();
    await expect(notepad).toHaveCount(1);
    await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"3"}');
    await expect(page.locator("#pane-here")).toBeVisible(); // above the actor, as before
    expect(await app.asked()).toHaveLength(0);
    await closePanel(page, appPane(page, "notepad"));
    await expect(notepad).toHaveCount(0);

    await linksOpen(page, "notepad", "window");
    // (the page loaded again by openActor's own goto: a reload just before it, its apps' whose asks still out, has
    // WebKit say each one cut short as refused -- "due to access control checks" -- an error of the page's)
    await openActor(page, CLAUDE);
    await (await says(page, "said-t2", `[note 4](ag://notepad/note/4?instance=${pad})`)).click();
    await expect.poll(async () => (await app.asked()).length).toBe(1);
    const [{ spec }] = await app.asked();
    expect(spec).toMatchObject({ kind: "item", app: "notepad" });
    expect(JSON.parse(spec.hand)).toMatchObject({ intent: "link", data: { path: "note/4", values: { n: "4" } } });
    await expect(notepad).toHaveCount(0);

    await linksOpen(page, "notepad", "tab");
    await openActor(page, CLAUDE); // (loaded again: as above)
    await expect(tabs(page)).toHaveCount(1);
    await (await says(page, "said-t3", `[note 5](ag://notepad/note/5?instance=${pad})`)).click();
    await expect(tabs(page)).toHaveCount(2); // a tab of its own, shown
    await expect(notepad).toHaveCount(1);
    await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"5"}');
    await expect(page.locator("#pane-here")).toBeHidden();
    expect(await app.asked()).toHaveLength(0); // (none since the page loaded again)
  } finally {
    await linksOpen(page, "notepad", "here");
  }
});

test("chosen a new window, the agent's own Scribe shown above it takes a link there; its panel closed, in a window", async ({
  page,
}) => {
  // an app the actor's task has, its panel shown here: here; closed, in a window of its own, the actor staying
  const app = await desktopWindows(page);
  const { repo } = project();
  const file = path.join(repo, "notes.txt");
  fs.writeFileSync(file, "one\ntwo\n");
  const opened = await openApp(page, {
    data: { app: "scribe", gatherer: GATHERER, folder: repo, channel: CLAUDE_CHANNEL },
  });
  const mine = ((await opened.json()) as { id: string }).id;
  await linksOpen(page, "scribe", "window");
  try {
    await openActor(page, CLAUDE);
    await (await says(page, "said-s1", `[line 2](ag://scribe/file${file}?instance=${mine}#L2)`)).click();
    await expect(appPane(page, "scribe").filter({ visible: true })).toHaveCount(1);
    await expect(appPanel(page, "scribe").locator("#opened")).toHaveText(
      `link file/<path...> ${JSON.stringify({ path: file.slice(1) })} L2`,
    );
    expect(await app.asked()).toHaveLength(0);
    // its panel closed, as it asks to be (lighthouse.ui.close: its × does the same)
    await appFrame(page, "scribe")!
      .evaluate(() => void (window as unknown as { scribe: { ui: { close: () => Promise<void> } } }).scribe.ui.close())
      .catch(() => {}); // (its frame gone as it closes)
    await expect(appPane(page, "scribe").filter({ visible: true })).toHaveCount(0);
    await (await says(page, "said-s2", `[line 1](ag://scribe/file${file}?instance=${mine}#L1)`)).click();
    await expect.poll(async () => (await app.asked()).length).toBe(1);
    const [{ spec }] = await app.asked();
    expect(spec).toMatchObject({ kind: "item", item: `app:${mine}`, app: "scribe", shut: CLAUDE_CHANNEL });
    expect(JSON.parse(spec.hand)).toMatchObject({ intent: "link", data: { part: "L1" } });
    await expect(page.locator("#pane-here")).toBeVisible(); // the actor here still
  } finally {
    await linksOpen(page, "scribe", "here");
    await closeApp(page, mine);
  }
});
