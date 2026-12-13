// Links to things in apps (DESIGN.md, "Apps: the platform"): an agent's `[words](ag://<app>/<path>)`, drawn as Chat draws
// a message (@galaxia/ui's md.ts) with its app's mark, and opened by a click in the app's panel above the actor (features/layout/panes.js's
// openAppLink), which is handed the link (its galaxia.links.onOpen). The test app is Notepad (tests/apps/notepad/),
// whose [[links]] take `note/<n>`. Its instance is left open, as apps.spec.ts leaves it; its panel closed. And a
// message's picture of a file and a path in its code, drawn from the agent's machine (@galaxia/ui's file-refs.ts), and
// a file's path opened on the machine the agent's executor is on.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Page } from "@playwright/test";
import { appFrame, chat, closePanel, expect, galaxiaAs, homeAs, openApp, PASS, test } from "./test";
import { CLAUDE, CODEX, GATHERER, openActor } from "./home";
import { appPane, appPanel, project } from "./app-home";
import { pointerOffList, side } from "./sidebar";
import { groupFolder, newFolder } from "./folder-tree";
import { launcher } from "./launcher";
import { treeCall } from "../../../galaxia/testing/e2e/tree";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";
const beside = process.platform === "darwin" ? "Meta" : "Control";
const notepad = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");
const notepadFrame = (page: Page) => appFrame(page, "notepad")!;

/** A message's words in the actor's pane, drawn as Chat draws them (@galaxia/ui's md.ts, in Chat's panel: its frame):
 * its link. */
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

test("a link to something in an app opens its panel above the agent, handed the link", async ({ page }) => {
  await openActor(page, CLAUDE);
  const link = await says(page, "said-1", "Kept as [note 3](ag://notepad/note/3#line%202).");
  await expect(link).toHaveClass(/ag-link/);
  await expect(link).toHaveAttribute("data-app", "notepad");
  expect(await link.evaluate((a) => getComputedStyle(a, "::before").backgroundImage)).toContain(
    "/apps/mark/notepad.svg",
  );
  await link.click();
  await expect(notepad(page)).toHaveCount(1);
  const panel = notepad(page).frameLocator("iframe");
  await expect(panel.locator("#intent")).toHaveText('link note/<n> {"n":"3"} line 2');
  await expect(panel.locator("#agents")).toHaveText("none"); // a click attaches no agent
  await expect(page.locator("#pane-here")).toBeVisible(); // the actor still below it
  // another app's link, opened by the panel (galaxia.ui.link), as a click on it would: here, its own
  await notepadFrame(page).evaluate(() =>
    (window as unknown as { notes: { ui: { link: (h: string) => Promise<unknown> } } }).notes.ui.link(
      "ag://notepad/note/7",
    ),
  );
  await expect(panel.locator("#intent")).toHaveText('link note/<n> {"n":"7"}');
  await closePanel(page, notepad(page));
  await expect(notepad(page)).toHaveCount(0);
});

test("a link to an app is never the browser's to open, whatever key is held", async ({ page }) => {
  await openActor(page, CLAUDE);
  const link = await says(page, "said-2", "See [note 4](ag://notepad/note/4).");
  const pages = page.context().pages().length;
  await link.click({ modifiers: [beside] });
  await expect(notepad(page).frameLocator("iframe").locator("#intent")).toHaveText('link note/<n> {"n":"4"}');
  expect(page.context().pages().length).toBe(pages);
  await closePanel(page, notepad(page));
});

test("a panel's link to Google's OAuth consent (galaxia.ui.link) opens in no app: the panel's own to open (29.6)", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  await (await says(page, "said-g", "[note 5](ag://notepad/note/5)")).click(); // (Notepad's panel shown)
  await expect(notepad(page).frameLocator("iframe").locator("#intent")).toHaveText('link note/<n> {"n":"5"}');
  const pages = page.context().pages().length;
  const said = await notepadFrame(page).evaluate(
    (h) =>
      (window as unknown as { notes: { ui: { link: (h: string) => Promise<unknown> } } }).notes.ui.link(h).then(
        () => "opened",
        (e: Error) => `refused: ${e.message}`,
      ),
    "https://accounts.google.com/o/oauth2/auth?client_id=x&redirect_uri=http%3A%2F%2F127.0.0.1%3A1%2F",
  );
  expect(said).toMatch(/^refused/); // (Mail then opens it itself: window.open, the desktop app's hand-off -- out)
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(1); // Notepad's alone: nothing opened for it
  expect(page.context().pages().length).toBe(pages);
  await closePanel(page, notepad(page));
});

test("a link to no place an app lists, or to no app, opens nothing and says why", async ({ page }) => {
  await openActor(page, CLAUDE);
  await (await says(page, "said-3", "[x](ag://notepad/nothing/3)")).click();
  await expect(page.locator(".pane-note")).toHaveText("Notepad: no such place to open (nothing/3)");
  await (await says(page, "said-4", "[y](ag://nowhere/a)")).click();
  await expect(page.locator(".pane-note").last()).toHaveText("No app called nowhere here, to open ag://nowhere/a");
  await expect(notepad(page)).toHaveCount(0);
  expect(page.url()).not.toContain("ag:");
});

test("a link to a file in an app of the agent's task opens it in the agent's own, at its line", async ({ page }) => {
  const { repo } = project();
  const other = path.join(repo, "notes.txt");
  fs.writeFileSync(other, "one\ntwo\nthree\n");
  // a Scribe of the actor's, on the project: an app its task alone uses, whose [[links]] take file/<path...>
  const opened = await openApp(page, {
    data: { app: "scribe", gatherer: GATHERER, folder: repo, channel: CLAUDE_CHANNEL },
  });
  const mine = ((await opened.json()) as { id: string }).id;
  await openActor(page, CLAUDE);
  await (await says(page, "said-5", `See [line 2](ag://scribe/file${other}#L2).`)).click();
  const shown = appPane(page, "scribe").filter({ visible: true });
  await expect(shown).toHaveCount(1);
  await expect(appPane(page, "scribe")).toHaveCount(1); // and no other, out of sight
  expect(new URL((await shown.locator("iframe").getAttribute("src")) || "").searchParams.get("instance")).toBe(mine);
  await expect(appPanel(page, "scribe").locator("#opened")).toHaveText(
    `link file/<path...> ${JSON.stringify({ path: other.slice(1) })} L2`,
  );
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: mine } });
});

/** The gatherer's open instances of `app`, as the server has them. */
async function instances(page: Page, app: string): Promise<string[]> {
  const got = await page.request.get(`/api/apps?gatherer=${GATHERER}`);
  return ((await got.json()) as { instances: { id: string; app: string }[] }).instances
    .filter((i) => i.app === app)
    .map((i) => i.id);
}

test("bare app links reuse an instance and a fresh link hands its web address to a different instance", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const link = await says(page, "bare-app", "Open ag://scribe.");
  await expect(link).toHaveAttribute("href", "ag://scribe");
  await link.click();
  await expect(appPane(page, "scribe")).toHaveCount(1);
  const [original] = await instances(page, "scribe");
  expect(original).toBeTruthy();
  await closePanel(page, appPane(page, "scribe"));
  await link.click();
  await expect(appPane(page, "scribe")).toHaveCount(1);
  expect(await instances(page, "scribe")).toEqual([original]);
  await closePanel(page, appPane(page, "scribe"));

  const url = "https://example.org/docs?a=one&b=two#section";
  const start = await says(page, "fresh-app", `[Open a new Scribe](ag://scribe?new=1&url=${encodeURIComponent(url)})`);
  await start.click();
  await expect(appPanel(page, "scribe").locator("#opened")).toHaveText(`open-url ${url}`);
  const opened = await instances(page, "scribe");
  expect(opened).toHaveLength(2);
  const fresh = opened.find((id) => id !== original);
  await expect(appPane(page, "scribe").locator("iframe")).toHaveAttribute("src", new RegExp(`instance=${fresh}`));
  await closePanel(page, appPane(page, "scribe"));

  const exact = await says(page, "exact-app", `[Original Scribe](ag://scribe?instance=${original})`);
  await exact.click();
  await expect(appPane(page, "scribe").locator("iframe")).toHaveAttribute("src", new RegExp(`instance=${original}`));
  await expect(appPanel(page, "scribe").locator("#opened")).toHaveText("");
  for (const id of opened) await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });
});

test("an agent launch link opens the Launcher with its prompt still a draft", async ({ page }) => {
  await openActor(page, CLAUDE);
  const prompt = "Compare A & B.\nInclude the tradeoffs.";
  const link = await says(page, "draft-agent", `[New agent](ag://actors/new?prompt=${encodeURIComponent(prompt)})`);
  await link.click();
  await expect(launcher(page).getByRole("textbox", { name: "Message a new agent" })).toHaveValue(prompt);
  await expect(page.locator(".lay-tabs .lay-tab")).toHaveCount(2);
});

test("a file's path an agent writes opens in the app open in the group that takes paths, at its line", async ({
  page,
}) => {
  const { repo } = project();
  const file = path.join(repo, "paths.txt");
  fs.writeFileSync(file, "one\ntwo\nthree\n");
  // a Shelf, as one opened from the menu is (the group's: in no task), whose file form says `paths`; and a Scribe of
  // the actor's, which a plain path does not go to
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  const shelf = ((await opened.json()) as { id: string }).id;
  const scribe = await openApp(page, {
    data: { app: "scribe", gatherer: GATHERER, folder: repo, channel: CLAUDE_CHANNEL },
  });
  const theirs = ((await scribe.json()) as { id: string }).id;
  await openActor(page, CLAUDE);
  const link = await says(page, "said-6", `In [paths.txt](${file}#L2).`);
  await expect(link).toHaveAttribute("data-path", "");
  await expect(link).not.toHaveAttribute("target", /./); // not the browser's: no tab of this platform's address
  const pages = page.context().pages().length;
  await link.click();
  const shown = appPane(page, "shelf").filter({ visible: true });
  await expect(shown).toHaveCount(1);
  expect(new URL((await shown.locator("iframe").getAttribute("src")) || "").searchParams.get("instance")).toBe(shelf);
  const handed = appPanel(page, "shelf").locator("#opened");
  await expect(handed).toHaveText(`link file/<path...> ${JSON.stringify({ path: file.slice(1) })} L2`);
  expect(page.context().pages().length).toBe(pages);
  // file:// and a line after a colon, as a terminal's link has it: the same one
  await (await says(page, "said-7", `[it](file://${file}:3)`)).click();
  await expect(handed).toHaveText(`link file/<path...> ${JSON.stringify({ path: file.slice(1) })} L3`);
  expect(await instances(page, "shelf")).toEqual([shelf]);
  await expect(appPanel(page, "scribe").locator("#opened")).toHaveText(""); // its Scribe: handed nothing
  await expect(page.locator("#pane-here")).toBeVisible(); // the actor still below it
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: shelf } });
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: theirs } });
});

test("a link to a folder, or a path to one, opens it in the app that takes folders, no other made", async ({
  page,
}) => {
  const { repo } = project();
  const notes = path.join(repo, "docs", "notes"),
    lib = path.join(repo, "lib"),
    keep = path.join(repo, "keep.txt");
  for (const dir of [notes, lib]) fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(notes, "a.md"), "a\n");
  fs.writeFileSync(path.join(lib, "b.py"), "b = 1\n");
  fs.writeFileSync(keep, "keep\n");
  const outside = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "ag-folder-link-")));
  fs.mkdirSync(path.join(outside, "inner"));
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  const shelf = ((await opened.json()) as { id: string }).id;
  await openActor(page, CLAUDE);
  const handed = appPanel(page, "shelf").locator("#opened");
  await (await says(page, "said-f1", `[keep.txt](${keep})`)).click();
  await expect(handed).toHaveText(`link file/<path...> ${JSON.stringify({ path: keep.slice(1) })}`);
  // the folder form
  await (await says(page, "said-f2", `[notes](ag://shelf/folder${notes})`)).click();
  await expect(handed).toHaveText(`link folder/<path...> ${JSON.stringify({ path: notes.slice(1) })}`);
  // a path an agent wrote, to a folder: handed as a path (the app sees what is there), not opened as anything else
  await (await says(page, "said-f3", `In [lib/](${lib}/).`)).click();
  await expect(handed).toHaveText(`link file/<path...> ${JSON.stringify({ path: lib.slice(1) })}`);
  // a folder outside the one it shows: the same
  await (await says(page, "said-f4", `[inner](ag://shelf/folder${path.join(outside, "inner")})`)).click();
  await expect(handed).toHaveText(
    `link folder/<path...> ${JSON.stringify({ path: path.join(outside, "inner").slice(1) })}`,
  );
  expect(await instances(page, "shelf")).toEqual([shelf]); // no other made
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: shelf } });
});

/** A picture of 2 x 1 pixels: a PNG's bytes. */
const PNG = Buffer.from(
  "89504e470d0a1a0a0000000d4948445200000002000000010806000000f4227f8a0000000e49444154789c63305e55fe1f840112c304a7b66602c10000000049454e44ae426082",
  "hex",
);

test("a picture of a file and a path in code an agent writes: drawn from its machine, each opened as its file", async ({
  page,
}) => {
  const { repo } = project();
  const shot = path.join(repo, "shot.png"),
    file = path.join(repo, "seen.txt");
  fs.writeFileSync(shot, PNG);
  fs.writeFileSync(file, "one\ntwo\n");
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  const shelf = ((await opened.json()) as { id: string }).id;
  await openActor(page, CLAUDE);
  await says(
    page,
    "said-p1",
    `![the shot](${shot})\n\nSee \`${file}:2\`, the route \`/no/such/route\` and \`ls ${repo}\`.`,
  );
  const box = chat(page).locator("#said-p1");
  // the picture: its bytes read on the agent's machine (here: this one), never asked of Chat's own origin
  const img = box.locator("a.md-picture > img");
  await expect(img).toHaveAttribute("src", /^blob:/);
  await expect.poll(() => img.evaluate((i: HTMLImageElement) => [i.naturalWidth, i.naturalHeight])).toEqual([2, 1]);
  // the path that is there: a link; the one that isn't, and a command, as written
  const paths = box.locator("a.md-path");
  await expect(paths).toHaveCount(1);
  await expect(paths).toHaveText(`${file}:2`);
  await expect(box.locator("code", { hasText: "/no/such/route" })).toBeVisible();
  // the pointer off the actor clicked: its hover card, come as the pointer rested there, not over the path
  await pointerOffList(page);
  await paths.click();
  const handed = appPanel(page, "shelf").locator("#opened");
  await expect(handed).toHaveText(`link file/<path...> ${JSON.stringify({ path: file.slice(1) })} L2`);
  await box.locator("a.md-picture").click();
  await expect(handed).toHaveText(`link file/<path...> ${JSON.stringify({ path: shot.slice(1) })}`);
  expect(await instances(page, "shelf")).toEqual([shelf]);
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: shelf } });
});

test("a file's path from an agent whose executor is on another machine opens in an app on that machine", async ({
  page,
}) => {
  const { repo } = project();
  // a Shelf open in the group, on this machine: not the one the agent's file is in
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  const here = ((await opened.json()) as { id: string }).id;
  // the agent's own executor, on machine vm1 at a folder from its user's home there
  await homeAs(page, (home) => ({
    ...home,
    machines: [...((home.machines as unknown[]) || []), { name: "offline", client: true, state: "unreachable" }],
    instances: {
      ...((home.instances as Record<string, unknown>) || {}),
      "ex-vm1": {
        id: "ex-vm1",
        app: "executor",
        gatherer: GATHERER,
        folder: "~/proj",
        machine: "vm1",
        agent: CLAUDE_CHANNEL,
        title: "proj",
        name: "",
        data: {},
      },
    },
  }));
  const asked = await galaxiaAs(page, {
    // what vm1 makes of the executor's folder and the path (its `~`, a relative path from that folder)
    "agents.paths": (args) => ({
      machine: "vm1",
      paths: (args.paths as string[]).map((p) =>
        p === "."
          ? { path: "/home/me/proj", type: "folder" }
          : { path: p.startsWith("/") ? p : path.posix.resolve("/home/me/proj", p), type: null },
      ),
    }),
    "apps.open": (args) => {
      if (args.machine) throw Object.assign(new Error(`Shelf: not placed on ${args.machine}`), { kind: "refused" });
      return PASS;
    },
  });
  await openActor(page, CLAUDE);
  await (await says(page, "said-m1", "[a](src/a.py#L3)")).click();
  await expect(page.locator(".pane-note")).toHaveText(/Shelf: not placed on vm1/);
  expect(asked.made("agents.paths")).toEqual([
    expect.objectContaining({ channel: CLAUDE_CHANNEL, paths: [".", "src/a.py"] }),
  ]);
  // opened there, at the folder made whole there -- never a `~` the app there would take literally
  expect(asked.made("apps.open").filter((a) => a.app === "shelf")).toEqual([
    expect.objectContaining({ app: "shelf", folder: "/home/me/proj", machine: "vm1" }),
  ]);
  await (await says(page, "said-m2", "[relative](ag://shelf/file/./src/a.py#L3)")).click();
  const shelfOpens = () => asked.made("apps.open").filter((args) => args.app === "shelf");
  await expect.poll(() => shelfOpens().length).toBe(2);
  expect(shelfOpens()[1]).toMatchObject({ machine: "vm1", folder: "/home/me/proj" });
  await (await says(page, "said-m3", "[pinned](ag://shelf/file/srv/other/a.py?machine=vm2#L3)")).click();
  await expect(page.locator(".pane-note").filter({ hasText: "Shelf: not placed on vm2" })).toBeVisible();
  expect(shelfOpens()[2]).toMatchObject({ machine: "vm2", folder: "/srv/other" });
  await (
    await says(page, "said-m4", `[wrong instance](ag://shelf/file/srv/other/a.py?machine=vm2&instance=${here})`)
  ).click();
  await expect(
    page.locator(".pane-note").filter({ hasText: "instance is on a different machine than vm2" }),
  ).toBeVisible();
  await (await says(page, "said-m5", "[offline](ag://shelf/file/srv/other/a.py?machine=offline)")).click();
  await expect(page.locator(".pane-note").filter({ hasText: "Shelf: offline is unreachable" })).toBeVisible();
  expect(shelfOpens()).toHaveLength(3);
  await expect(appPane(page, "shelf").filter({ visible: true })).toHaveCount(0); // neither opens the local instance
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: here } });
});

test("a relative path from an agent with no folder opens nothing and says why", async ({ page }) => {
  await openActor(page, CLAUDE);
  await (await says(page, "said-8", "[a](src/a.py#L3)")).click();
  await expect(page.locator(".pane-note")).toHaveText("src/a.py: from which folder isn't known");
  await expect(appPane(page, "shelf")).toHaveCount(0);
  expect(page.url()).not.toContain("src/a.py");
});

test("a link to an app another task holds shows that task, as the app's row would", async ({ page }) => {
  const opened = await openApp(page, {
    data: { app: "notepad", gatherer: GATHERER, folder: "/w/codex", channel: CODEX_CHANNEL },
  });
  const pad = ((await opened.json()) as { id: string }).id;
  await openActor(page, CLAUDE);
  await expect(notepad(page)).toHaveCount(0); // Codex's, not Claude's
  await (await says(page, "said-9", "In [note 2](ag://notepad/note/2).")).click();
  await expect(
    side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])", { hasText: CODEX }),
  ).toHaveCount(1);
  await expect(
    side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])", { hasText: CLAUDE }),
  ).toHaveCount(0);
  const panel = notepad(page).filter({ visible: true });
  await expect(panel).toHaveCount(1);
  expect(new URL((await panel.locator("iframe").getAttribute("src")) || "").searchParams.get("instance")).toBe(pad);
  await expect(panel.frameLocator("iframe").locator("#intent")).toHaveText('link note/<n> {"n":"2"}');
  await expect(panel.frameLocator("iframe").locator("#agents")).toContainText(CODEX_CHANNEL); // Claude not attached
  expect(await instances(page, "notepad")).toEqual([pad]);
});

// LINKS TO ACTORS (`ag://actors/<id>`, @galaxia/protocol's links.ts; and an actor's id a message names bare: @galaxia/ui's
// actor-links.ts): drawn with the actor's avatar, its name for words that are only its id, and its name on hover; and
// shown by a click as a click on its row in the list shows it (features/layout/pane-links.ts's openActorLink),
// whichever pane or panel it is in.
const current = (page: Page, text: string) =>
  side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])", { hasText: text });

test("a link to an agent, or its id named bare, shows it as a click on its row does", async ({ page }) => {
  await openActor(page, CLAUDE);
  const link = await says(page, "said-a1", `Ask [the other one](ag://actors/${CODEX_CHANNEL.slice(0, 8)}).`);
  await expect(link).toHaveClass(/ag-actor/);
  await expect(link).toHaveText("the other one"); // its words, as written
  await expect(link).toHaveAttribute("title", new RegExp(`^${CODEX}.* · in ${GATHERER}`));
  expect(await link.evaluate((a) => getComputedStyle(a, "::before").backgroundImage)).toContain("/avatars/");
  const pages = page.context().pages().length;
  await link.click();
  await expect(current(page, CODEX)).toHaveCount(1);
  await expect(current(page, CLAUDE)).toHaveCount(0);
  expect(page.context().pages().length).toBe(pages);
  expect(page.url()).not.toContain("ag:");
  // the Claude actor's id, named bare in the Codex actor's pane: a link to it, showing its name (its id on hover)
  const bare = await says(page, "said-a2", `Done by ${CLAUDE_CHANNEL}, not by 2b8bba82.`);
  await expect(bare).toHaveCount(1);
  await expect(bare).toHaveText("Parser fixes");
  await expect(bare).toHaveAttribute("title", new RegExp(`^Parser fixes · ${CLAUDE_CHANNEL.slice(0, 8)}`));
  await bare.click();
  await expect(current(page, CLAUDE)).toHaveCount(1);
  // a link whose words are only the id: the actor's name
  await expect(
    await says(page, "said-a3", `[${CLAUDE_CHANNEL.slice(0, 8)}](ag://actors/${CLAUDE_CHANNEL})`),
  ).toHaveText("Parser fixes");
  // a link as agents write it now, ag://agents/<id>: the same as one written before the rename, ag://actors/<id>
  const now = await says(page, "said-a6", `Ask [the other one](ag://agents/${CODEX_CHANNEL.slice(0, 8)}).`);
  await expect(now).toHaveClass(/ag-actor/);
  await expect(now).toHaveAttribute("title", new RegExp(`^${CODEX}.* · in ${GATHERER}`));
  await now.click();
  await expect(current(page, CODEX)).toHaveCount(1);
});

test("a link to no agent here opens nothing and says so; a panel's link to an agent shows it", async ({ page }) => {
  await openActor(page, CLAUDE);
  const none = await says(page, "said-a4", "Ask [someone](ag://actors/deadbeef00).");
  await expect(none).toHaveClass(/ag-unknown/);
  await none.click();
  await expect(page.locator(".pane-note")).toHaveText("No agent deadbeef00 here");
  await expect(current(page, CLAUDE)).toHaveCount(1);
  // from a panel (galaxia.ui.link), as a click on it in a message
  await (await says(page, "said-a5", "[note 1](ag://notepad/note/1)")).click();
  await expect(notepad(page).frameLocator("iframe").locator("#intent")).toHaveText('link note/<n> {"n":"1"}');
  await notepadFrame(page).evaluate(
    (c) =>
      (window as unknown as { notes: { ui: { link: (h: string) => Promise<unknown> } } }).notes.ui.link(
        `ag://actors/${c}`,
      ),
    CODEX_CHANNEL,
  );
  await expect(current(page, CODEX)).toHaveCount(1);
  await openActor(page, CLAUDE);
  if (await notepad(page).count()) await closePanel(page, notepad(page));
});

// LINKS TO A FOLDER OF THE LIST (`ag://platform/folder/<path>`, @galaxia/protocol's links.ts): drawn with a folder (md.ts's
// FOLDER_MARK), and shown by a click as a click on the folder shows it -- opened, with the folders it is in, brought into
// view and marked a moment (pane-links.ts's openFolderLink -> layout.watch's open_folders -> the Sidebar's openFollowed).
test("a link to a folder of the list opens it and the folders it is in, brought into view; one not there says so", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const own = await groupFolder(page);
  const outer = await newFolder(page, "Link outer");
  const inner = await newFolder(page, "Plots and maps", outer);
  const line = (id: number) => side(page).locator(`#agents .folder-line[data-key="folder:${id}"]`);
  try {
    await expect(line(outer)).toHaveCount(1);
    await expect(line(outer).locator(".fbtn")).toHaveAttribute("aria-expanded", "false");
    const link = await says(
      page,
      "said-f1",
      "Filed in [Plots and maps](ag://platform/folder/Link%20outer/Plots%20and%20maps).",
    );
    await expect(link).toHaveClass(/ag-folder/);
    await expect(link).toHaveText("Plots and maps");
    expect(await link.evaluate((a) => getComputedStyle(a, "::before").backgroundImage)).toContain("data:image/svg+xml");
    const pages = page.context().pages().length;
    await link.click();
    await expect(line(inner)).toHaveAttribute("data-revealed", ""); // (marked a moment: looked for first)
    await expect(line(outer).locator(".fbtn")).toHaveAttribute("aria-expanded", "true");
    await expect(line(inner)).toBeInViewport();
    expect(page.context().pages().length).toBe(pages);
    expect(page.url()).not.toContain("ag:");
    await (await says(page, "said-f2", "[gone](ag://platform/folder/Link%20outer/Nowhere)")).click();
    await expect(page.locator(".pane-note")).toHaveText("No folder Link outer/Nowhere in the list");
    expect(own).toBeGreaterThan(0);
  } finally {
    await treeCall(page, "tree.remove", { node: `folder:${inner}` }).catch(() => {});
    await treeCall(page, "tree.remove", { node: `folder:${outer}` }).catch(() => {});
  }
});
