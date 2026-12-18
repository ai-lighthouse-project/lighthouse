import { chat, expect, lighthouseRouted, homeAs, test } from "./test";
import { CLAUDE, CODEX, openActor } from "./home";
import { side } from "./sidebar";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const MESSAGE = "Keep this visible while the conversation loads";

test("shows only this agent's pending send before its first Chat view and reconciles it when stored", async ({
  page,
}) => {
  const homes = await homeAs(page, (home) => {
    for (const group of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const actor of group.agents)
        if (actor.channel === CLAUDE_CHANNEL)
          Object.assign(actor, {
            session: { ...((actor.session as object) || {}), session_id: CLAUDE_CHANNEL, status: "idle" },
            chattable: true,
          });
    return home;
  });
  const routed = await lighthouseRouted(page);
  let showView: (() => void) | undefined;
  let cid: string | undefined;
  routed.calls.push((call, args, go) => {
    if (call === "agents.send" && args.channel === CLAUDE_CHANNEL) {
      cid = String(args.cid);
      return true; // Leave the send unanswered throughout.
    }
    if (call !== "requests.stream" || args.path !== `chat/${CLAUDE_CHANNEL}/watch`) return false;
    showView = () =>
      go.stream({
        head: {
          view: {
            turns: [{ n: 0, row_id: 1, text: MESSAGE, cid, replies: [] }],
            opening: null,
            current: { state: "done", turn: 0 },
            waiting: [],
          },
        },
      });
    return true;
  });

  await openActor(page, CLAUDE);
  await expect.poll(() => homes.sent()).toBe(true);
  homes.again();
  const pane = chat(page);
  const main = pane.locator("#main");
  const pending = main.locator(".fl-pending", { hasText: MESSAGE });
  await expect.poll(() => !!showView).toBe(true);
  await expect(main.getByText("Loading…", { exact: true })).toBeVisible();
  const box = pane.locator("#composer-text");
  await box.focus(); // (Firefox, driven, gives a frame's box no focus on a click, nor fill's: as chat-esc.spec.ts does)
  await page.keyboard.insertText(MESSAGE);
  await expect(box).toHaveValue(MESSAGE);
  await page.keyboard.press("Enter");
  await expect.poll(() => cid).toMatch(/^page:/);
  await expect(pending.getByText(MESSAGE, { exact: true })).toBeVisible();
  await expect(pending.getByText("Pending", { exact: true })).toBeVisible();
  await expect(main.getByText("Loading…", { exact: true })).toBeVisible();

  const row = (name: string) => side(page).locator("#agents .agent:not([data-of-app])", { hasText: name });
  await row(CODEX).click();
  await expect(main.locator(".fl-turn.on")).toBeVisible();
  await expect(main.getByText(MESSAGE, { exact: true })).toHaveCount(0);
  await row(CLAUDE).click();
  await expect(pending.getByText(MESSAGE, { exact: true })).toBeVisible();

  showView!();
  await expect(main.locator(".fl-head").getByText(MESSAGE, { exact: true })).toBeVisible();
  await expect(main.getByText(MESSAGE, { exact: true })).toHaveCount(1);
  await expect(pending).toHaveCount(0);
  await expect(main.getByText("Loading…", { exact: true })).toHaveCount(0);
});
