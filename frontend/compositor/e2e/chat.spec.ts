// The Chat view (page.html: "the Files view", "the chat"): turns, the latest whole and the earlier folded; in the pane's
// head, the switches of what each turn shows and "Collapse all" / "Expand all"; a turn's files under its message on a
// click -- in Chat's panel (apps/chat), the pane's frame.
import { chat, chatAs, expect, test } from "./test";
import { CLAUDE, CODEX, masks, openActor } from "./home";
import { pointerOffList, popupPage } from "./sidebar";

test("shows a Claude Code agent's latest turn whole and its earlier turns folded", async ({ page }) => {
  await openActor(page, CLAUDE);
  const main = chat(page).locator("#main");
  await expect(main).toContainText("Ahoy, Bob!");
  await expect(main).toContainText("earlier turns");
  // the pointer off the actor clicked: its hover card, come as the pointer rested there, not drawn over the turns
  await pointerOffList(page);
  await expect(popupPage(page).locator("#actor-card")).toBeHidden();
  await expect(main).toHaveScreenshot("chat-claude.png", { mask: masks(page) });
});

test("shows a `!` command as a bash bubble, its output under it", async ({ page }) => {
  await openActor(page, CLAUDE);
  const bang = chat(page).locator("#main").getByText("echo", { exact: true }).first();
  await expect(bang).toBeVisible();
  await expect(chat(page).locator("#main")).toContainText("bang");
});

test("opens a turn's files at the left by its files button, shown on hover, and closes them alone", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const main = chat(page).locator("#main");
  const head = main.locator(".fl-head", { hasText: "Reply with just: ok" });
  await expect(main.locator(".fl-side")).toHaveCount(0); // no panel, nor bar, until asked
  await head.hover();
  const button = head.locator(".fl-files-btn");
  await expect(button).toBeVisible();
  await button.click();
  await expect(main).toContainText("ok"); // the folded turn opened with them
  const side = main.locator(".fl-grid > .fl-side");
  await expect(side).toBeVisible();
  await expect(main).toHaveScreenshot("chat-turn-open.png", { mask: masks(page) });
  await head.hover();
  await button.click();
  await expect(side).toHaveCount(0);
  await expect(main).toContainText("ok"); // the turn still open
});

test("shows the agent's commands among its messages, and folds or shows every turn at once", async ({ page }) => {
  await page.setViewportSize({ width: 1700, height: 800 }); // (the head's switches on one line: room for them)
  await openActor(page, CLAUDE);
  const main = chat(page).locator("#main"),
    pane = chat(page).locator("#pane-here");
  // in the pane's head, left of the view's switch: none over the conversation
  const tools = chat(page).locator("#controls .fl-tools");
  await expect(tools).toBeVisible();
  await expect(main.locator(".fl-tools")).toHaveCount(0);
  await expect(tools.locator(".fl-show")).toHaveText(["Messages", "Thoughts", "Commands", "Other agents", "Notices"]);
  await expect(tools.locator(".fl-show input:checked")).toHaveCount(2); // Messages and Thoughts, at first
  const commands = tools.getByRole("checkbox", { name: "Commands" });
  await commands.check();
  await expect(commands).toBeChecked();
  await expect(main.locator(".fl-step").first()).toBeVisible();
  await expect(pane).toHaveScreenshot("chat-commands.png", { mask: masks(page) });
  // its kinds: Skills left out, the skills loaded gone
  await tools.getByRole("button", { name: "Which kinds of command" }).click();
  await expect(tools.locator(".fl-kinds-pop")).toBeVisible();
  await expect(pane).toHaveScreenshot("chat-command-kinds.png", { mask: masks(page) });
  await tools.getByRole("checkbox", { name: "Skills" }).uncheck();
  await expect(main.locator(".fl-step")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(tools.locator(".fl-kinds-pop")).toHaveCount(0);
  // the switches, and Collapse all and Expand all beside them: shown while the pointer is on the head
  await page.mouse.move(900, 600); // (on the conversation)
  await expect(tools.locator(".fl-shown-at")).toHaveCSS("opacity", "0");
  await chat(page).locator("#pane-here > .pane-top").hover();
  await expect(tools.locator(".fl-shown-at")).toHaveCSS("opacity", "1");
  await tools.getByRole("button", { name: "Expand all" }).click();
  await expect(main.locator(".fl-turn.folded")).toHaveCount(0);
  await tools.getByRole("button", { name: "Collapse all" }).click();
  await expect(main.locator(".fl-turn:not(.on):not(.folded)")).toHaveCount(0);
});

test("folds the switches into one button's list where they don't fit on one line", async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 800 });
  await openActor(page, CLAUDE);
  const main = chat(page).locator("#main");
  const tools = chat(page).locator("#controls .fl-tools");
  await expect(tools.locator(".fl-shown")).toBeHidden();
  await tools.getByRole("button", { name: "Show", exact: true }).click();
  const list = tools.locator(".fl-shown-pop");
  await expect(list.locator(".fl-show-item")).toHaveText([
    "Messages",
    "Thoughts",
    "Commands",
    "Other agents",
    "Notices",
  ]);
  await list.getByRole("checkbox", { name: "Commands", exact: true }).check();
  await expect(main.locator(".fl-step").first()).toBeVisible();
  await expect(tools.locator(".fl-shown-btn .m")).toHaveCount(3);
  await page.keyboard.press("Escape");
  await expect(list).toHaveCount(0);
});

test("renders Codex's proposed plan as a card in Chat", async ({ page }) => {
  await chatAs(page, (v) => {
    const turns = v.turns as Record<string, unknown>[];
    if (!turns.length) return v;
    return {
      ...v,
      turns: [
        ...turns.slice(0, -1),
        {
          ...turns.at(-1),
          replies: [
            { kind: "text", text: "<proposed_plan>\n## Update the README\n\n1. Fix the link.\n</proposed_plan>" },
          ],
        },
      ],
    };
  });
  await openActor(page, CODEX);
  const main = chat(page).locator("#main");
  const plan = main.locator(".proposed-plan");
  await expect(plan.locator(".pp-head")).toHaveText("Proposed plan");
  await expect(plan.getByRole("heading", { name: "Update the README" })).toBeVisible();
  await expect(plan.locator("li")).toHaveText("Fix the link.");
  await expect(main).not.toContainText("<proposed_plan>");
});

test("shows a Codex agent's chat", async ({ page }) => {
  await openActor(page, CODEX);
  await expect(chat(page).locator("#main")).toContainText("echo hi");
  // the pointer off the actor clicked, to empty space under the chat: its hover card not drawn over the turns
  await pointerOffList(page);
  await expect(popupPage(page).locator("#actor-card")).toBeHidden();
  await expect(chat(page).locator("#main")).toHaveScreenshot("chat-codex.png", { mask: masks(page) });
});
