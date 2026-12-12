import { chat, expect, galaxiaHeld, test } from "./test";

for (const [harness, actor] of [
  ["Claude", "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60"],
  ["Codex", "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b"],
]) {
  test(`opens recorded ${harness} Chat content before the workspace arrives`, async ({ page }) => {
    let release!: () => void;
    const blocked = new Promise<void>((ok) => (release = ok));
    await galaxiaHeld(page, (op) => (op === "home.watch" || op === "home.read" ? blocked : false));
    const task = "demo" + String.fromCharCode(0) + actor;
    const spec = { kind: "item", group: "demo", item: actor, task };
    try {
      const at = performance.now();
      await page.goto("/?" + new URLSearchParams({ window: JSON.stringify(spec) }));
      const turn = chat(page).locator(".fl-turn").first();
      await expect(turn).toBeVisible({ timeout: 6000 });
      expect((await turn.innerText()).trim()).not.toBe("");
      console.log(harness, "navigation to visible first turn ms", Math.round(performance.now() - at));
      if (harness === "Claude") {
        const old = chat(page).locator(".fl-turn", {
          has: chat(page).locator(".fl-head", { hasText: "Reply with just: ok" }),
        });
        const start = performance.now();
        await old.locator(".fl-head").click();
        await expect(old.locator(".fl-reply .md p", { hasText: /^ok$/ }).first()).toBeVisible();
        console.log("Claude earlier turn click to visible answer ms", Math.round(performance.now() - start));
      }
    } finally {
      release();
    }
  });
}

test("a delayed saved Chat lookup leaves an explicitly opened blank tab selected", async ({ page }) => {
  let releaseHome!: () => void, releaseActor!: () => void;
  const home = new Promise<void>((done) => (releaseHome = done));
  const actor = new Promise<void>((done) => (releaseActor = done));
  const held = await galaxiaHeld(page, (call) =>
    call === "agents.view" ? actor : call === "home.watch" || call === "home.read" ? home : false,
  );
  const id = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
  try {
    const spec = { kind: "item", group: "demo", item: id, task: "demo" + String.fromCharCode(0) + id };
    await page.goto("/?" + new URLSearchParams({ window: JSON.stringify(spec) }));
    await expect.poll(() => held.made("agents.view").length).toBeGreaterThan(0);
    await page.getByRole("button", { name: "New tab", exact: true }).click();
    releaseActor();
    releaseHome();
    await expect(page.locator("#main.stale")).toHaveCount(0);
    await expect(page.locator(".work > .lay-empty.slotted iframe")).toBeVisible();
  } finally {
    releaseActor();
    releaseHome();
  }
});
