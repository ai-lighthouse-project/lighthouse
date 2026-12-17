// What new-tab.spec.ts's tests share: the page on a Mac with a home of both harnesses and a folder in the test group's,
// the calls a start makes kept; and the New Tab's own parts -- its box, its chips, its menus' items.
import type { Page } from "@playwright/test";
import { expect, homeStill, pageHomeRouted } from "./test";
import { CLAUDE, GATHERER } from "./home";
import { launcher, launcherAs, newTabBox } from "./launcher";
import { withViews } from "./list-tree";
import { panelRouted } from "./panel-as";
import { side } from "./sidebar";

export type Agent = { channel: string; harness?: string; [k: string]: unknown };
export type Group = { name: string; agents: Agent[]; [k: string]: unknown };
export type Home = Record<string, unknown> & { gatherers: Group[] };
export const STARTED = "a1012e00-0000-4000-8000-0000000000e1";
/** A folder "fixes" in the test group's folder (what starts in it, the test group's): its parent set as the home has it. */
export const FOLDER = { id: 7, name: "fixes", closed: null };
export const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
export const page_ = newTabBox;
export const box = (page: Page) => launcher(page).getByRole("textbox", { name: "Message a new agent" });
export const chip = (page: Page, which: "in" | "group" | "where" | "on") =>
  launcher(page).locator(`.nt-chip[data-pop="nt:${which}"] .val`);
export const chipButton = (page: Page, which: "in" | "group" | "where" | "on") =>
  launcher(page).locator(`.nt-chip[data-pop="nt:${which}"]`);
/** Where's box opened (its chip), the machine `machine` picked in it (a Machine's value: "local", a commands machine's
 * name, another Lighthouse's `lighthouse:<id>`) and, with `dir`, that folder typed -- then Use. */
export async function pickWhere(page: Page, machine: string, dir?: string) {
  await chipButton(page, "where").click();
  const where = launcher(page).getByRole("dialog", { name: "Where it works" });
  await where.getByRole("combobox", { name: "Machine" }).selectOption(machine);
  if (dir !== undefined) await where.getByRole("textbox", { name: "Working directory" }).fill(dir);
  await where.getByRole("button", { name: "Use" }).click();
  await expect(where).toHaveCount(0);
}
export const row = (page: Page, text: string) =>
  side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
export const menuItem = (page: Page, text: string) =>
  launcher(page)
    .locator(".row-menu[role=menu] [role=menuitem]")
    .filter({ has: launcher(page).locator(".nm", { hasText: new RegExp(`^${text}$`) }) });

// The page on a Mac (where ⌃T and ⌃W are the page's); the server's home -- as the page reads it and as the Launcher and
// the list follow it -- with both harnesses running, every actor in /work/demo, a folder "fixes" in the test group's
// folder, on the home's one database (`merged`) or not. Once started, the new actor is listed: in demo (filed in fixes),
// or on its own (at the list's top). Each call a start makes, kept (`asked`), and the Launcher's connection as routed
// (`routed`).
export async function newTabHome(page: Page, merged = false) {
  await page.addInitScript(() => Object.defineProperty(Navigator.prototype, "platform", { get: () => "MacIntel" }));
  const state = { started: "", harness: "" };
  const asked: { path: string; body: Record<string, unknown> }[] = [];
  let tree = {}; // (the tree as the home was last made: what tree.move answers, the new actor filed in fixes)
  const fixes = (home: Home, filed: boolean) =>
    withViews(home, (had) => {
      const own = had.tree.folders.find((f) => f.name === GATHERER)?.id ?? null;
      return {
        tree: {
          folders: [...had.tree.folders.filter((f) => f.id !== FOLDER.id), { ...FOLDER, parent: own }],
          filed: filed ? { ...had.tree.filed, [STARTED]: FOLDER.id } : had.tree.filed,
        },
      };
    });
  const made = (home: Home): Home => {
    const demo = home.gatherers.find((x: Group) => x.name === GATHERER) as Group;
    for (const a of demo.agents) a.cwd = "/work/demo";
    home.harnesses = ["claude", "codex"];
    const info = home.harness_info as Record<string, Record<string, unknown>>;
    for (const h of home.harnesses as string[]) info[h] = { ...info[h], runs: true };
    fixes(home, state.started === "group");
    tree = { nodes: home.nodes, items: home.items };
    if (state.started) {
      const claude = demo.agents.find((a) => a.harness === "claude")!;
      const gname = state.started === "alone" ? `self:${STARTED}` : GATHERER;
      const fresh = {
        ...claude,
        channel: STARTED,
        harness: state.harness,
        status: "idle",
        last_user_message: null,
        name: null,
        last: null,
        chattable: true,
        session: {
          session_id: STARTED,
          gatherer: gname,
          harness: state.harness,
          status: "idle",
          terminal: false,
          cwd: "/work/demo",
          created_at: "2030-01-01T00:00:00Z",
        },
      };
      if (state.started === "alone")
        home.gatherers.push({
          ...demo,
          name: gname,
          alone: true,
          agents: [fresh],
          title: undefined,
          became: undefined,
        });
      else demo.agents.push(fresh);
    }
    home.merged = merged;
    return home;
  };
  (await pageHomeRouted(page)).change.push((h) => made(h as Home));
  await homeStill(page);
  const list = await panelRouted(page, "sidebar"); // (and as the list follows it: the Sidebar's)
  list.change.push((h) => made(h as Home));
  // (started, filed and its first message sent over the Launcher's own connection: agents.create, tree.move,
  // agents.send)
  const routed = await launcherAs(page, {
    home: (h) => {
      const home = h as Home;
      const demo = home.gatherers.find((g) => g.name === GATHERER);
      const recent = { channel: CLAUDE, cwd: "/work/demo", last: 1, harness: "claude" };
      if (!demo) home.gatherers.push({ name: GATHERER, agents: [recent] });
      else if (!demo.agents.length) demo.agents.push(recent);
      return made({ ...home, start_group: GATHERER });
    },
    answers: {
      "agents.create": (body) => {
        asked.push({ path: "sessions", body });
        state.started = body.alone ? "alone" : "group";
        state.harness = String(body.harness);
        const gatherer = body.alone ? `self:${STARTED}` : String(body.group);
        return { session_id: STARTED, gatherer, harness: body.harness, cwd: body.cwd };
      },
      "tree.move": (body) => {
        asked.push({ path: "folders", body });
        routed.again(); // (the home as it is now: the actor in its folder)
        list.again();
        return fixes({ ...tree } as Home, true); // (the tree after it)
      },
      "agents.send": (body) => {
        asked.push({ path: "send", body });
        routed.again();
        list.again();
        return { channel: body.channel, queued: false, terminal: false };
      },
    },
  });
  return { asked, routed };
}
