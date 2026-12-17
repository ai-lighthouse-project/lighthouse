// The Terminal view over its panel's connection (Chat's panel's `lighthouse`: apps/chat's terminal/term.ts): an actor whose terminal
// the platform runs, its view listening through agents.terminal -- what it printed drawn -- and each key typed in it
// going out as agents.type, its bytes after it, as typed. Those two calls are played by the test (no terminal runs on
// the test home): the stream's item with its bytes, each call recorded.
import type { Page } from "@playwright/test";
import { chat, expect, lighthouseRouted, homeAs, test } from "./test";
import { CLAUDE, openActor } from "./home";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** Chat's connection, its Terminal's calls played: each call recorded ({call, args}, bytes as their text),
 * agents.terminal answered with `printed`, agents.type with null; the others passed on. */
async function playLighthouse(page: Page, printed: string) {
  const calls: { call: string; args: Record<string, unknown> }[] = [];
  const r = await lighthouseRouted(page);
  r.calls.push((call, args, go) => {
    if (call !== "agents.terminal" && call !== "agents.type") return false;
    calls.push({ call, args });
    if (call === "agents.type") go.answer(null);
    else {
      const data = Buffer.from(printed);
      go.stream({ data: { $bytes: [0, data.length] }, at: data.length, reset: true }, data);
    }
    return true;
  });
  return calls;
}

test("the Terminal view listens through agents.terminal and types through agents.type", async ({ page }) => {
  const homes = await homeAs(page, (home) => {
    for (const g of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const a of g.agents)
        if (a.channel === CLAUDE_CHANNEL)
          Object.assign(a, {
            session: { ...((a.session as object) || {}), session_id: CLAUDE_CHANNEL, terminal: true, status: "idle" },
            running: true,
            chattable: true,
          });
    return home;
  });
  const calls = await playLighthouse(page, "hello from the terminal\r\n");
  await openActor(page, CLAUDE);
  await expect.poll(() => homes.sent()).toBe(true);
  homes.again();
  await chat(page).locator("#controls").getByRole("button", { name: "Terminal" }).click();
  await expect
    .poll(() => calls.find((c) => c.call === "agents.terminal")?.args)
    .toEqual({
      channel: CLAUDE_CHANNEL,
      cols: 0, // its xterm not drawn yet: its size left as it is, then resized once it is fitted
      rows: 0,
    });
  await expect(chat(page).locator("#main .xterm-cover")).toHaveCount(0); // it runs: nothing over it
  // its xterm opened in its box (a frame after the box is placed: term.ts's termPlaced) -- till then a click there
  // focuses nothing, and what is typed goes nowhere
  await expect(chat(page).locator("#main .xterm-host .xterm-helper-textarea")).toHaveCount(1);
  await chat(page).locator("#main .xterm-host").click();
  await page.keyboard.type("hi");
  await expect
    .poll(() =>
      calls
        .filter((c) => c.call === "agents.type")
        .map((c) => c.args.data)
        .join(""),
    )
    .toBe("hi");
  expect(calls.filter((c) => c.call === "agents.type").every((c) => c.args.channel === CLAUDE_CHANNEL)).toBe(true);
});
