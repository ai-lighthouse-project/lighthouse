// Which instance a link an agent wrote opens (DESIGN.md, "Which instance a link an agent wrote opens";
// features/layout/link-destination.ts's writtenLinkInstance): only the one it names (`?instance=<id>`), or a new one on
// the machine it names (`?new=1&machine=<name>`) -- for an app of one per folder (Notepad), the one open for that
// folder on that machine, as its policy says, never one on another machine. Anything else opens nothing, saying why.
import type { Page } from "@playwright/test";
import { closePanel, expect, lighthouseAs, homeAs, openApp, PASS, test } from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { appPane, appPanel, project, says } from "./app-home";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const notepad = (page: Page) => page.locator("#top-row > .app-pane[data-app=notepad]");

/** The gatherer's open instances of `app`, as the server has them. */
async function instances(page: Page, app: string): Promise<string[]> {
  const got = await page.request.get(`/api/apps?gatherer=${GATHERER}`);
  return ((await got.json()) as { instances: { id: string; app: string }[] }).instances
    .filter((i) => i.app === app)
    .map((i) => i.id);
}
/** The group's Notepad (in no task, no agent attached): the one open, else one opened -- its id, for a link to name. */
async function padOf(page: Page): Promise<string> {
  const [open] = await instances(page, "notepad");
  if (open) return open;
  const opened = await page.request.post("/api/apps/open", { data: { app: "notepad", gatherer: GATHERER } });
  return ((await opened.json()) as { id: string }).id;
}

test("an agent's link opens only where it says: its instance, or a new one on its machine -- else nothing", async ({
  page,
}) => {
  const pad = await padOf(page);
  const had = await instances(page, "scribe");
  await openActor(page, CLAUDE);
  const note = page.locator(".pane-note").last();
  // naming no instance, and asking for no new one: nothing guessed -- not the group's Notepad, not one opened for it
  await (await says(page, "bare-note", "[note 6](ag://notepad/note/6)")).click();
  await expect(note).toHaveText(
    "Notepad: the link names no instance (?instance=<id>) and asks for no new one (?new=1&machine=<machine>)",
  );
  const bare = await says(page, "bare-app", "Open ag://scribe.");
  await expect(bare).toHaveAttribute("href", "ag://scribe");
  await bare.click();
  await expect(note).toHaveText(
    "Scribe: the link names no instance (?instance=<id>) and asks for no new one (?new=1&machine=<machine>)",
  );
  await (await says(page, "no-machine", "[a new Scribe](ag://scribe?new=1)")).click();
  await expect(note).toHaveText("Scribe: a new one needs its machine (?new=1&machine=<machine>)");
  await (await says(page, "no-such-machine", "[a new Scribe](ag://scribe?new=1&machine=nowhere)")).click();
  await expect(note).toHaveText("Scribe: no Lighthouse or machine called nowhere here");
  await (await says(page, "closed-one", "[that Scribe](ag://scribe?instance=0123456789abcdef)")).click();
  await expect(note).toHaveText("Scribe: that one (0123456789abcdef) is closed");
  await (await says(page, "both", `[note 6](ag://notepad/note/6?instance=${pad}&machine=local)`)).click();
  await expect(note).toHaveText("Notepad: a link names its instance, or a new one's machine -- not both");
  await expect(page.locator("#top-row > .app-pane")).toHaveCount(0);
  expect(await instances(page, "scribe")).toEqual(had);

  // a new one, on the machine the agent runs on (`local`), handed the web address; asked again, another new one
  const url = "https://example.org/docs?a=one&b=two#section";
  const fresh = await says(
    page,
    "fresh-app",
    `[Open a new Scribe](ag://scribe?new=1&machine=local&url=${encodeURIComponent(url)})`,
  );
  await fresh.click();
  await expect(appPanel(page, "scribe").locator("#opened")).toHaveText(`open-url ${url}`);
  const [first] = (await instances(page, "scribe")).filter((id) => !had.includes(id));
  expect(first).toBeTruthy();
  await expect(appPane(page, "scribe").locator("iframe")).toHaveAttribute("src", new RegExp(`instance=${first}`));
  await closePanel(page, appPane(page, "scribe"));
  await fresh.click();
  await expect.poll(() => instances(page, "scribe")).toHaveLength(had.length + 2);
  const opened = (await instances(page, "scribe")).filter((id) => !had.includes(id));
  const second = opened.find((id) => id !== first);
  await expect(appPane(page, "scribe").locator("iframe")).toHaveAttribute("src", new RegExp(`instance=${second}`));
  await closePanel(page, appPane(page, "scribe"));

  // the one it names, exactly: shown as it is, handed nothing
  const exact = await says(page, "exact-app", `[Original Scribe](ag://scribe?instance=${first})`);
  await exact.click();
  await expect(appPane(page, "scribe").locator("iframe")).toHaveAttribute("src", new RegExp(`instance=${first}`));
  await expect(appPanel(page, "scribe").locator("#opened")).toHaveText("");
  for (const id of opened) await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });
});

test("a new one of an app of one per folder is the one open for that folder on that machine, never another's", async ({
  page,
}) => {
  // the agent's folder, and the group's Notepad there on this machine (Notepad keeps one per folder)
  const cwd = project().repo;
  const here = await openApp(page, { data: { app: "notepad", gatherer: GATHERER, folder: cwd } });
  const pad = ((await here.json()) as { id: string }).id;
  const had = await instances(page, "notepad");
  await homeAs(page, (home) => {
    const groups = home.gatherers as { name: string; agents: { channel: string; cwd?: string }[] }[];
    const claude = groups.find((g) => g.name === GATHERER)!.agents.find((a) => a.channel === CLAUDE_CHANNEL)!;
    claude.cwd = cwd;
    return { ...home, machines: [...((home.machines as unknown[]) || []), { name: "vm2", state: "reachable" }] };
  });
  const asked = await lighthouseAs(page, {
    "apps.open": (args) => {
      if (args.machine === "vm2") throw Object.assign(new Error("Notepad: not placed on vm2"), { kind: "refused" });
      return PASS;
    },
  });
  await openActor(page, CLAUDE);
  const opens = () => asked.made("apps.open").filter((a) => a.app === "notepad");
  // `local`, where the agent runs: the one open for its folder here -- its policy's, no other made
  await (await says(page, "new-here", "[note 8](ag://notepad/note/8?new=1&machine=local)")).click();
  await expect(notepad(page).locator("iframe")).toHaveAttribute("src", new RegExp(`instance=${pad}`));
  await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"8"}');
  expect(opens()).toEqual([{ app: "notepad", group: GATHERER, folder: cwd }]);
  expect(await instances(page, "notepad")).toEqual(had);
  await closePanel(page, notepad(page));
  // another machine: asked of that machine (which, here, refuses) -- never the one open for that folder here instead
  await (await says(page, "new-there", "[note 9](ag://notepad/note/9?new=1&machine=vm2)")).click();
  await expect(page.locator(".pane-note").filter({ hasText: "Notepad: not placed on vm2" })).toBeVisible();
  expect(opens()).toHaveLength(2);
  expect(opens()[1]).toMatchObject({ app: "notepad", machine: "vm2" });
  await expect(notepad(page)).toHaveCount(0);
  expect(await instances(page, "notepad")).toEqual(had);
});
