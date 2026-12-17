// AN APP'S PANEL SEEN ONCE IT IS DRAWN (DESIGN.md, step 29.5: features/apps/drawn.ts, host.ts; the panel kit's `_drawn`):
// its frame laid out but not seen till its panel says its page is drawn as the page's theme says -- two frames after it
// connected -- and then at once; one that never says so (its kit never loaded) seen anyway, 1.5 s on; Chat's frames as
// any, its message box laid out whole. A window of its own's page (the desktop app's agApp.windowDrawn, played:
// e2e/desktop-windows.ts) says it is drawn once, what it starts with laid out and its panels in sight drawn.
import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { chat, expect, homeAs, test } from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { appPane, appPanel, project } from "./app-home";
import { desktopWindows, windowPage } from "./desktop-windows";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** App `app`'s origin, as the platform lists it. */
async function originOf(page: Page, app: string): Promise<string> {
  const got = (await (await page.request.get("/api/apps")).json()) as { apps: { name: string; origin: string }[] };
  return got.apps.find((a) => a.name === app)!.origin;
}
/** Each `_drawn` a panel says, as the page hears it -- before the page's own listener: the origin it came from, and
 * whether that app's pane was still being drawn as it came, and just after. Before the page loads. */
async function drawnHeard(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __heard: { origin: string; before: boolean; after?: boolean }[] };
    w.__heard = [];
    window.addEventListener("message", (ev) => {
      if ((ev.data as { op?: string } | null)?.op !== "_drawn") return;
      const pane = [...document.querySelectorAll<HTMLElement>(".app-pane")].find(
        (p) => p.querySelector("iframe")?.contentWindow === ev.source,
      );
      const said = { origin: ev.origin, before: !!pane?.classList.contains("drawing") };
      w.__heard.push(said);
      setTimeout(() => ((said as { after?: boolean }).after = !!pane?.classList.contains("drawing")), 0);
    });
  });
  return (origin: string) =>
    page.evaluate(
      (o) =>
        (window as unknown as { __heard: { origin: string; before: boolean; after?: boolean }[] }).__heard.filter(
          (h) => h.origin === o,
        ),
      origin,
    );
}
/** A link in the actor's Chat, drawn as Chat draws one, clicked. */
async function linkClicked(page: Page, id: string, md: string) {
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
  await chat(page).locator(`#${id} a`).click();
}
const opacity = (page: Page, app: string) =>
  appPane(page, app)
    .locator("iframe")
    .evaluate((f) => getComputedStyle(f).opacity);

test("an app's panel is not seen till it says it is drawn, then at once", async ({ page }) => {
  const heard = await drawnHeard(page);
  const origin = await originOf(page, "notepad");
  let release = () => {};
  const held = new Promise<void>((r) => (release = r));
  await page.route(`${origin}/_lighthouse/lighthouse.js`, async (route) => {
    await held; // (its kit held back: the panel not connected, so not drawn)
    await route.continue();
  });
  await openActor(page, CLAUDE);
  await linkClicked(page, "said-d1", "[note 1](ag://notepad/note/1?new=1&machine=local)");
  const pane = appPane(page, "notepad");
  await expect(pane).toHaveCount(1);
  await expect(pane).toHaveClass(/\bdrawing\b/);
  expect(await opacity(page, "notepad")).toBe("0"); // laid out, not seen
  expect((await pane.locator("iframe").boundingBox())!.height).toBeGreaterThan(100);
  release();
  await expect(appPanel(page, "notepad").locator("#intent")).toHaveText('link note/<n> {"n":"1"}');
  await expect(pane).not.toHaveClass(/\bdrawing\b/);
  expect(await opacity(page, "notepad")).toBe("1");
  // its kit said so, once -- the pane still being drawn till then, and not just after
  await expect.poll(async () => (await heard(origin)).map((h) => [h.before, h.after])).toEqual([[true, false]]);
});

test("an app's panel that never says it is drawn is seen anyway, 1.5 s on", async ({ page }) => {
  const origin = await originOf(page, "notepad");
  await page.route(`${origin}/_lighthouse/lighthouse.js`, (route) =>
    // (a kit whose connect never answers: never connected, never drawn)
    route.fulfill({
      contentType: "text/javascript",
      body: "window.Lighthouse = { connect: () => new Promise(() => {}) };",
    }),
  );
  await openActor(page, CLAUDE);
  await linkClicked(page, "said-d2", "[note 2](ag://notepad/note/2?new=1&machine=local)");
  const pane = appPane(page, "notepad");
  await expect(pane).toHaveCount(1);
  const from = Date.now();
  await expect(pane).toHaveClass(/\bdrawing\b/);
  await expect(pane).not.toHaveClass(/\bdrawing\b/, { timeout: 4000 });
  const took = Date.now() - from;
  expect(took).toBeGreaterThan(1000); // (not before its while: 1.5 s from its frame made)
  expect(took).toBeLessThan(2500);
  expect(await opacity(page, "notepad")).toBe("1");
});

test("Chat's frame too: not seen till drawn, its message box laid out whole", async ({ page }) => {
  const heard = await drawnHeard(page);
  const homes = await homeAs(page, (home) => {
    for (const g of home.gatherers as { agents: Record<string, unknown>[] }[])
      for (const a of g.agents)
        if (a.channel === CLAUDE_CHANNEL)
          Object.assign(a, {
            session: { ...((a.session as object) || {}), session_id: CLAUDE_CHANNEL, status: "idle" },
            chattable: true,
          });
    return home;
  });
  await openActor(page, CLAUDE);
  await expect.poll(() => homes.sent()).toBe(true);
  homes.again();
  const frame = page.locator("#pane-here .app-pane");
  await expect(frame).not.toHaveClass(/\bdrawing\b/);
  const origin = new URL((await frame.locator("iframe").getAttribute("src"))!).origin;
  expect((await heard(origin)).map((h) => h.before)).toEqual([true]); // (said so, the frame not seen till then)
  const box = (await chat(page).locator("#composer-text").boundingBox())!;
  expect(box.height).toBeGreaterThan(10);
  expect(box.width).toBeGreaterThan(100);
});

test("a window of its own's page says it is drawn once: its item shown, its panel drawn", async ({ page }) => {
  const app = await desktopWindows(page);
  const { repo } = project();
  const file = path.join(repo, "a.txt");
  fs.writeFileSync(file, "a\n");
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  const id = ((await opened.json()) as { id: string }).id;
  try {
    await openActor(page, CLAUDE);
    await linkClicked(page, "said-d4", `In [a.txt](${file}#L1).`);
    await expect.poll(async () => (await app.asked()).length).toBe(1);
    const own = await windowPage(page, (await app.asked())[0].spec);
    await expect(appPanel(own.page, "shelf").locator("#opened")).toHaveText(/^link file/);
    await expect.poll(() => own.app.drawn()).toHaveLength(1);
    const [said] = await own.app.drawn();
    expect(said.split(" ")).toContain("shelf"); // (its panel drawn by then: not "shelf:drawing")
    await own.page.waitForTimeout(800);
    expect(await own.app.drawn()).toHaveLength(1); // (once)
    await own.page.close();
  } finally {
    await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });
  }
});
