// The test home as the TASKS tests (tasks.spec.ts, task-close.spec.ts) use it: its actors made one task, or each a task
// of its own, and the ways those tests reach a task -- its row, its card. (DESIGN.md step 44) A task is an app with its
// own agents, which only the app makes; the page has no "+" to make one. A test makes one as the Python harness's
// in_task does: the platform's control route /_test/attach (on a test's platform alone: serve.py's
// LIGHTHOUSE_SERVE_TEST_CONTROL, set by platforms.ts) puts an agent with an app's instance as the app puts its own.
import type { Locator, Page } from "@playwright/test";
import { expect, homeStill, listedAs, pageHomeRouted } from "./test";
import { GATHERER } from "./home";
import { panelRouted } from "./panel-as";
import { popupPage, side } from "./sidebar";

export type Agent = {
  harness?: string;
  channel: string;
  cwd?: string;
  session?: Record<string, unknown>;
  chattable?: boolean;
};

// the home as the server has it -- its two actors made one task ("Parser work": a Pair -- tests/apps/pair, an app with no
// panel -- with both as its agents, withAgents) on the server first if `together` --
// with two harnesses a session can be started on here and its actors working in a directory (its stream held back, so the
// server's own home does not replace it)
export async function taskHome(page: Page, together: boolean, running = false) {
  if (together) {
    const home = await (await page.request.get("/api/home")).json();
    const agents: Agent[] = home.gatherers.find((x: { name: string }) => x.name === GATHERER)!.agents;
    const [a, b] = agents.filter((x) => x.harness === "claude" || x.harness === "codex").map((x) => x.channel);
    await withAgents(page, [a, b], "Parser work", "pair");
  }
  const changed = (got: Record<string, unknown>) => {
    const home = got as {
      gatherers: { name: string; agents: Agent[] }[];
      harnesses?: string[];
      harness_info: Record<string, object>;
    };
    const agents: Agent[] = home.gatherers.find((x: { name: string }) => x.name === GATHERER)!.agents;
    for (const a of agents) a.cwd = "/work/demo";
    if (running)
      for (const a of agents) {
        a.session = { ...(a.session || {}), session_id: a.channel, terminal: true }; // closable: the platform runs it
        a.chattable = true;
      }
    home.harnesses = ["claude", "codex"];
    for (const h of home.harnesses) home.harness_info[h] = { ...home.harness_info[h], runs: true };
    return got;
  };
  (await pageHomeRouted(page)).change.push(changed);
  await listedAs(page, changed); // and as Chat's own stream lists each actor
  (await panelRouted(page, "sidebar")).change.push(changed); // and as the list (the Sidebar) follows the home
  await homeStill(page);
}
type Listed = { gatherers: { name: string; agents: Agent[] }[]; items?: Record<string, string> };
const homeNow = async (page: Page): Promise<Listed> => (await page.request.get("/api/home")).json();
/** App `app` -- a Notepad (tests/apps/notepad), or a Pair (tests/apps/pair: no panel, the agents' task alone shown) --
 * opened at the first agent's folder and each of `channels` put with it, as an app puts its own agents (/_test/attach:
 * module doc) -- one task of them, named `name` if given -> its id. */
export async function withAgents(page: Page, channels: string[], name?: string, app = "notepad"): Promise<string> {
  const home = await homeNow(page);
  const a = home.gatherers.find((x) => x.name === GATHERER)!.agents.find((x) => x.channel === channels[0]);
  const folder = a?.cwd || (a?.session?.cwd as string | undefined) || null;
  const opened = await page.request.post("/api/apps/open", {
    data: { app, gatherer: GATHERER, ...(folder ? { folder } : {}) },
  });
  expect(opened.ok(), await opened.text()).toBe(true);
  const id = String((await opened.json()).id);
  for (const channel of channels) {
    const got = await page.request.post("/_test/attach", { data: { gatherer: GATHERER, instance: id, channel } });
    expect(got.ok(), await got.text()).toBe(true);
    expect((await got.json()).attached).toBe(true);
  }
  if (name) {
    const node = (await homeNow(page)).items?.[channels[0]] || "";
    const named = await page.request.post("/api/tasks", {
      data: { gatherer: GATHERER, do: "rename", id: Number(node.split(":")[1]), to: name },
    });
    expect(named.ok(), await named.text()).toBe(true);
  }
  return id;
}
/** Notepad put with the agent of `row` -- an actor's row; a task's, its first agent, the Notepad joining its task -- as
 * the list's "+" did before DESIGN.md step 44 (withAgents): its task shown, by a click on its row, the Notepad above. */
export async function addNotepad(page: Page, row: Locator) {
  const card = (await row.first().getAttribute("data-card")) || "";
  const k = card.split("\u0000")[1] || "";
  const task = /^task:(\d+)$/.exec(k); // (a task's row: RowViews.tsx's TaskRowView)
  let shown = row.first();
  if (task) {
    const items = (await homeNow(page)).items || {};
    const members = Object.keys(items).filter((x) => items[x] === `task:${task[1]}` && !x.startsWith("app:"));
    await withAgents(page, members.slice(0, 1));
  } else {
    const name = ((await row.first().locator(".name").first().textContent()) || "").trim();
    await withAgents(page, [k]);
    shown = side(page).locator("#agents .agent.task", { hasText: name }).first(); // (its task's row, in Apps)
    await expect(shown).toHaveCount(1);
  }
  await shown.click();
  // a task shown already, clicked again, is left as it is: its new Notepad shown from its card, as the "+" showed it
  const notes = page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])");
  const came = await notes
    .first()
    .waitFor({ timeout: 2500 })
    .then(() => true)
    .catch(() => false);
  if (!came) await (await cardOf(page, shown)).locator(".c-app-row", { hasText: "Notepad" }).locator(".c-row").click();
}
export const taskRow = (page: Page) => side(page).locator("#agents .agent.task");
// a task's card -- what is in it, listed (a group: not in the list) -- its row hovered, the pointer come from off the list
export async function cardOf(page: Page, row: ReturnType<Page["locator"]>) {
  await page.mouse.move(0, 0);
  await row.hover();
  const card = popupPage(page).locator("#actor-card.live");
  await expect(card).toBeVisible();
  return card;
}
