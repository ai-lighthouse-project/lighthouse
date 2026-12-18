// THE MESSAGE BOX AS TALL AS WHAT IS TYPED IN IT, OUT OF SIGHT AND BACK (apps/chat's frame/box.ts, fitBox): a pane out of
// sight -- its screen tab left (held: display: none), or shown again but not yet placed -- is laid out at no size, and
// a box fitted then measured 0: made none high, it was shown squished, its padding and border alone, till something
// fitted it again. Whatever puts words in it then (a send refused and its words put back, the pane told its actor
// again): the box left as it is out of sight, and fitted once it is laid out again. And fitted again as its pane is made
// narrower or wider: what is typed wraps anew.
import type { Page } from "@playwright/test";
import { chat, expect, lighthouseRouted, homeAs, paneChat, test } from "./test";
import { CLAUDE, CODEX, openActor } from "./home";
import { side } from "./sidebar";

const BESIDE = process.platform === "darwin" ? "Meta" : "Control";
const tabs = (page: Page) => page.locator(".lay-tabs:visible .lay-tab");
const row = (page: Page, text: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: text });
const shownPanes = (page: Page) => page.locator("#panes > .pane:not(.lay-held)");
const box = (page: Page) => chat(page).locator("#composer-text");
/** The box of the pane beside the page's own (shown, or held while its tab is left). */
const besideBox = (page: Page, held = false) =>
  paneChat(page.locator(`#panes > .pane:not(#pane-here)${held ? ".lay-held" : ":not(.lay-held)"}`).first()).locator(
    "#composer-text",
  );
const high = (b: ReturnType<typeof box>) => b.evaluate((n) => Math.round(n.getBoundingClientRect().height));

/** Every actor's session one that can be messaged here (each pane with its message box), `actor` shown. */
async function shown(page: Page, actor: string) {
  const homes = await homeAs(page, (home) => {
    for (const g of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const a of g.agents)
        Object.assign(a, {
          session: { ...((a.session as object) || {}), session_id: a.channel, status: "idle" },
          chattable: true,
        });
    return home;
  });
  await page.setViewportSize({ width: 1500, height: 700 });
  await openActor(page, actor);
  await expect.poll(() => homes.sent()).toBe(true);
  homes.again();
  await expect(box(page)).toBeEnabled();
}
/** Two lines typed in box `b`: its height then. */
async function twoLines(page: Page, b: ReturnType<typeof box>): Promise<number> {
  await b.focus(); // (Firefox, driven, gives a frame's box no focus on a click: as chat-esc.spec.ts does)
  await page.keyboard.type("one");
  await page.keyboard.press("Shift+Enter");
  await page.keyboard.type("two");
  await expect(b).toHaveValue("one\ntwo");
  await expect.poll(() => high(b)).toBeGreaterThan(40);
  return high(b);
}

test("a send refused while its screen tab is left: its words back in the box, the box as tall as them", async ({
  page,
}) => {
  // the send held, refused once the tab is left
  let refuse = () => {};
  (await lighthouseRouted(page)).calls.push((call, _args, go) => {
    if (call !== "agents.send") return false;
    refuse = () => go.refuse("refused", "Not sent");
    return true;
  });
  await shown(page, CODEX);
  await row(page, CLAUDE).click({ modifiers: [BESIDE] }); // Claude beside Codex, in Codex's tab
  await expect(shownPanes(page)).toHaveCount(2);
  const b = besideBox(page);
  await expect(b).toBeEnabled();
  const was = await twoLines(page, b);
  await page.keyboard.press("Enter"); // sent: the box emptied
  await expect(b).toHaveValue("");
  await row(page, CODEX).click(); // Codex's pane in focus as the tab is left (chat-place.spec.ts)
  await page.locator(".lay-tab-add").click(); // a new tab: Claude's pane held out of sight
  await expect(tabs(page)).toHaveCount(2);
  await expect(shownPanes(page)).toHaveCount(1);
  refuse();
  await expect(besideBox(page, true)).toHaveValue("one\ntwo"); // put back, out of sight
  await tabs(page).nth(0).click();
  await expect(shownPanes(page)).toHaveCount(2);
  await expect.poll(() => high(b)).toBe(was);
  await page.waitForTimeout(300);
  expect(await high(b)).toBe(was);
});

test("its screen tab left and shown again: the box as tall as its draft", async ({ page }) => {
  await shown(page, CLAUDE);
  const was = await twoLines(page, box(page));
  for (let i = 0; i < 2; i++) {
    await row(page, CODEX).click(); // Codex in a tab of its own: the page's own pane shows it, its own (empty) draft
    await expect(tabs(page)).toHaveCount(2);
    await expect(chat(page).locator("#main #fl-turn-8")).toContainText("Spawn one subagent");
    await expect(box(page)).toHaveValue("");
    await tabs(page).nth(0).click(); // Claude's tab again: its draft back in the box
    await expect(chat(page).locator("#main #fl-turn-15")).toContainText("probe-greet");
    await expect(box(page)).toHaveValue("one\ntwo");
    await expect.poll(() => high(box(page))).toBe(was);
  }
});

test("its pane made narrower, then wider: the box fitted to what is typed as it wraps anew", async ({ page }) => {
  await shown(page, CLAUDE);
  const words = "word ".repeat(24).trim(); // one line at this width
  await box(page).focus(); // (Firefox, driven, gives a frame's box no focus on a click, nor fill's: as twoLines does)
  await page.keyboard.insertText(words);
  await expect(box(page)).toHaveValue(words);
  const one = await high(box(page));
  await page.setViewportSize({ width: 760, height: 700 });
  await expect.poll(() => high(box(page))).toBeGreaterThan(one); // wrapped: two lines or more
  await page.setViewportSize({ width: 1500, height: 700 });
  await expect.poll(() => high(box(page))).toBe(one);
});
