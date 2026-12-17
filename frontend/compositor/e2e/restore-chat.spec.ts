import { CODEX, GATHERER, openActor } from "./home";
import { chat, chatAs, expect, lighthouseHeld, homeAs, test } from "./test";

for (const [harness, actor] of [
  ["Claude", "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60"],
  ["Codex", "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b"],
]) {
  test(`opens recorded ${harness} Chat content while workspace and agent metadata are held`, async ({ page }) => {
    let release!: () => void;
    const blocked = new Promise<void>((ok) => (release = ok));
    await lighthouseHeld(page, (op, args) =>
      (op === "agents.view" && args.actor === true) || op === "home.watch" || op === "home.read" ? blocked : false,
    );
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

test("a saved Chat reloads while workspace and agent metadata are held", async ({ page }) => {
  const reply = chat(page).locator("#fl-turn-8");
  let release!: () => void;
  const blocked = new Promise<void>((done) => (release = done));
  let reloading = false;
  await lighthouseHeld(page, (op, args) =>
    reloading && ((op === "agents.view" && args.actor === true) || op === "home.watch" || op === "home.read")
      ? blocked
      : false,
  );
  try {
    await openActor(page, CODEX);
    await expect(reply).toContainText("Spawn one subagent");
    await expect(page.locator(".lay-tab[aria-selected=true]")).toContainText(CODEX);
    reloading = true;
    const at = performance.now();
    await page.reload();
    await expect(reply).toContainText("Spawn one subagent", { timeout: 6000 });
    console.log("Saved Codex tab reload to visible content ms", Math.round(performance.now() - at));
  } finally {
    release();
  }
});

test("late Chat app discovery leaves an explicitly opened blank tab selected", async ({ page }) => {
  let releaseHome!: () => void, releaseApps!: () => void;
  const home = new Promise<void>((done) => (releaseHome = done));
  const apps = new Promise<void>((done) => (releaseApps = done));
  const held = await lighthouseHeld(page, (call, args) => {
    if (call === "apps.list" && !args.group) return apps;
    return call === "home.watch" || call === "home.read" ? home : false;
  });
  const id = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
  try {
    const spec = { kind: "item", group: "demo", item: id, task: "demo" + String.fromCharCode(0) + id };
    await page.goto("/?" + new URLSearchParams({ window: JSON.stringify(spec) }));
    await expect.poll(() => held.made("apps.list").length).toBeGreaterThan(0);
    await page.getByRole("button", { name: "New tab", exact: true }).click();
    releaseApps();
    await expect(page.locator(".work > .lay-empty.slotted iframe")).toBeVisible();
    await expect(page.locator("#pane-here")).toBeHidden();
    releaseHome();
    await expect(page.locator("#main.stale")).toHaveCount(0);
    await expect(page.locator(".work > .lay-empty.slotted iframe")).toBeVisible();
    expect(held.made("agents.view").some((args) => args.channel === id)).toBe(false);
  } finally {
    releaseApps();
    releaseHome();
  }
});

const recordedCodex = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";

for (const [name, group, actor, move] of [
  ["missing agent", GATHERER, "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", false],
  ["nonexistent group", "obsolete-chat-group", recordedCodex, false],
  ["agent moved out of its saved group", GATHERER, recordedCodex, true],
] as const) {
  test(`saved Chat refuses a stale selection: ${name}`, async ({ page }) => {
    let release!: () => void;
    const home = new Promise<void>((ok) => (release = ok));
    let restoring = false;
    let moved = false;
    const held = await lighthouseHeld(page, (call) =>
      restoring && (call === "home.read" || call === "home.watch") ? home : false,
    );
    const frames: unknown[] = [];
    await chatAs(page, (view, args) => {
      if (restoring && args.group === group && args.channel === actor) frames.push(view);
      return view;
    });
    if (move) {
      await homeAs(page, (home) => {
        const groups = home.gatherers as { name: string; agents: { channel: string }[] }[];
        moved = groups.some((g) => g.name === `self:${actor}` && g.agents.some((a) => a.channel === actor));
        return home;
      });
      await openActor(page, CODEX);
      await expect(chat(page).locator("#fl-turn-8")).toContainText("Spawn one subagent");
      await chat(page).locator("#controls .details-btn").last().click();
      const row = chat(page).locator(".drawer .agent-own .own-row.group");
      await row.getByRole("button", { name: "Change…" }).click();
      const dialog = chat(page).locator(".group-box");
      await dialog.getByRole("button", { name: /On its own/ }).click();
      await dialog.getByRole("button", { name: "Put it on its own" }).click();
      await expect.poll(() => moved).toBe(true);
    }
    try {
      const before = held.made("agents.view").length;
      restoring = true;
      const spec = { kind: "item", group, item: actor, task: group + String.fromCharCode(0) + actor };
      await page.goto("/?" + new URLSearchParams({ window: JSON.stringify(spec) }));
      await expect
        .poll(() => held.made("agents.view").slice(before))
        .toContainEqual(expect.objectContaining({ group, channel: actor }));
      await expect(page.locator("#main.stale")).toHaveCount(1);
      await expect.poll(() => frames).toContainEqual({ error: true });
      await expect(chat(page).locator(".fl-turn")).toHaveCount(0);
      release();
      await expect(page.locator("#main.stale")).toHaveCount(0);
      await expect(page.locator(".lay-tab[aria-selected=true]")).toBeVisible();
      await expect
        .poll(
          () =>
            held
              .made("agents.view")
              .slice(before)
              .filter((args) => args.channel !== actor || args.group !== group).length,
        )
        .toBeGreaterThan(0);
      expect(frames.flatMap((frame) => (frame as { turns?: unknown[] }).turns ?? [])).toEqual([]);
    } finally {
      release();
      restoring = false;
      if (moved) {
        await openActor(page, CODEX);
        await expect(chat(page).locator("#fl-turn-8")).toContainText("Spawn one subagent");
        await chat(page).locator("#controls .details-btn").last().click();
        const row = chat(page).locator(".drawer .agent-own .own-row.group");
        await row.getByRole("button", { name: "Change…" }).click();
        const dialog = chat(page).locator(".group-box");
        await dialog.locator('button[data-to="demo"]').click();
        await dialog.getByRole("button", { name: "Put it in demo" }).click();
        await expect.poll(() => moved).toBe(false);
      }
    }
  });
}
