// The list of actors (page.html: "the agent list", "the list folded, or over the whole page") -- every actor full screen
// the Monitor's now (apps/monitor: the overlay slot's frame), opened from the top bar.
import type { Locator, Page } from "@playwright/test";
import { expect, homeRouted, homeStill, oneProcess, test } from "./test";
import { CLAUDE, CODEX, GATHERER, NOW, masks, open, streamHome } from "./home";
import { listCalls, Refused } from "./list-calls";
import { panelRouted } from "./panel-as";
import { groupFolder } from "./folder-tree";
import { folderLine, popupPage, SIDE, side } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

test("lists the test group's agents in its folder, each by its name alone: hovered, a card says who it is", async ({
  page,
}) => {
  await open(page);
  // the list the Sidebar's, in the list's column (the side slot's app); no row in it for the apps of the screen's own
  // places (the Launcher, Notifications, the Monitor, Groups: there always)
  await expect(page.locator("#slot-side > .app-pane")).toHaveAttribute("data-app", "sidebar");
  await expect(side(page).locator("#agents .app-row")).toHaveCount(0);
  const rows = side(page).locator("#agents .agent:not([data-of-app])");
  await expect(rows).toHaveCount(2);
  // the folder the test group's box became (step 35): its actors in it, no word of their group
  await expect(side(page).locator("#agents .folder-line .fname")).toHaveText([GATHERER]);
  await expect(folderLine(page, GATHERER).locator("+ .f-kids .agent")).toHaveCount(2);
  await expect(rows.locator(".row-group")).toHaveCount(0);
  const claude = rows.filter({ hasText: "Parser fixes" });
  await expect(claude).not.toContainText("/probe-greet Bob");
  await expect(claude).not.toContainText("Fixed the CSV parser's quoting");
  await expect(claude.locator(".a-main")).not.toHaveAttribute("title"); // the card, not the browser's own tooltip
  await expect(rows.filter({ hasText: "Spawn one subagent" })).toHaveCount(1); // no name: its last request in its place
  await expect(page.locator(".side")).toHaveScreenshot("list.png", { mask: masks(page) });
  await claude.hover();
  const card = popupPage(page).locator("#actor-card");
  await expect(card).toBeVisible();
  await expect(card).toContainText("Parser fixes");
  await expect(card).toContainText("/probe-greet Bob");
  await expect(card).toContainText("Fixed the CSV parser's quoting");
  const [box, list] = [await card.boundingBox(), await side(page).locator("#agents").boundingBox()];
  expect(box!.x).toBeGreaterThanOrEqual(list!.x + list!.width); // beside the list, not over it
  await claude.locator(".save-btn").hover(); // over its own buttons: none, their titles say what they do
  await expect(card).toBeHidden();
});

test("folds to a rail of avatars, and opens again", async ({ page }) => {
  await open(page);
  await side(page).locator("#agents .lb-fold").click();
  await expect(side(page).locator("#rail")).toBeVisible();
  await expect(side(page).locator("#agents")).toBeHidden();
  await expect(page).toHaveScreenshot("list-folded.png", { mask: masks(page) });
  await side(page).locator("#list-btns .lb-fold").click();
  await expect(side(page).locator("#agents")).toBeVisible();
});

// The fold and hide controls stay adjacent in both sidebar widths.
test("the head's buttons sit together: the column's hide right after the Sidebar's fold, in the list and over the rail, narrow or wide", async ({
  page,
}) => {
  const column = page.locator(".layout > .side");
  const edges = async (l: Locator) => {
    const b = (await l.boundingBox())!;
    return { left: Math.round(b.x), right: Math.round(b.x + b.width), top: Math.round(b.y), w: Math.round(b.width) };
  };
  // each button's width, the gaps between them, how far the hide's top is from the fold's, and how far they are from
  // the column's left and right (inside its rule)
  const head = async () => {
    const c = await edges(column);
    const inner = c.left + (await column.evaluate((el) => el.clientWidth));
    const hide = await edges(page.locator(".lb-hide:visible"));
    const fold = await edges(side(page).locator(".lb-fold:visible"));
    return {
      widths: [fold.w, hide.w],
      gap: hide.left - fold.right,
      tops: hide.top - fold.top,
      ends: [fold.left - c.left, inner - hide.right],
    };
  };
  // the list's width and the rail's, kept in this browser as their edges dragged keep them (null: as at first)
  const widths = async (listW: number | null, railW: number | null) => {
    await page.evaluate(
      ([l, r]) => {
        for (const [k, v] of [
          ["ag-platform-side-width", l],
          ["ag-platform-rail-width", r],
        ] as const)
          if (v) localStorage.setItem(k, String(v));
          else localStorage.removeItem(k);
      },
      [listW, railW],
    );
    await page.reload();
    await expect(side(page).locator(":is(#agents .agent, #rail .r-actor):visible").first()).toBeVisible();
  };
  await open(page);
  for (const w of [null, 200, 5000]) {
    // the list: 320px, its narrowest, its widest (the page's width less 260px)
    if (w) await widths(w, null);
    await expect
      .poll(
        async () => {
          const h = await head();
          return { ...h, ends: h.ends[1] };
        },
        { message: `the list at ${w ?? 320}px` },
      )
      .toEqual({ widths: [28, 28], gap: 2, tops: 0, ends: 16 });
  }
  await widths(null, null);
  await side(page).locator("#agents .lb-fold").click();
  await expect(page.locator("html.list-folded")).toHaveCount(1);
  for (const w of [null, 360]) {
    // the rail: 76px, its widest -- the two in its middle, as far from its left as from its right
    if (w) await widths(null, w);
    await expect
      .poll(
        async () => {
          const h = await head();
          return { ...h, ends: Math.abs(h.ends[0] - h.ends[1]) <= 1 };
        },
        { message: `the rail at ${w ?? 76}px` },
      )
      .toEqual({ widths: [28, 28], gap: 0, tops: 0, ends: true });
  }
});

test("the rail shows the list's tree, names each agent, says who it is hovered, and shows one clicked", async ({
  page,
}) => {
  await open(page);
  await side(page).locator("#agents .lb-fold").click();
  const rail = side(page).locator("#rail");
  // the list's top, one box, no group's name: the test group's folder in it, open (its actors not closed), its actors
  await expect(rail.locator(".r-top")).toHaveCount(1);
  const folder = rail.locator(".r-top > .r-fopen > .r-fhead");
  await expect(folder.locator(".nm")).toHaveText(GATHERER);
  const actors = rail.locator(".r-actor");
  await expect(actors).toHaveCount(2); // idle ones too: every actor the list shows
  const claude = actors.filter({ hasText: "Parser fixes" });
  await expect(actors.filter({ hasText: "Spawn one subagent" })).toHaveCount(1);
  await claude.hover();
  const card = popupPage(page).locator("#actor-card");
  await expect(card).toBeVisible();
  await expect(card).toContainText("Parser fixes");
  await expect(card).toContainText(`${GATHERER} · Claude Code`);
  await expect(card).toContainText("/probe-greet Bob");
  await expect(card).toContainText("Fixed the CSV parser's quoting");
  await expect(page).toHaveScreenshot("rail-card.png", { mask: masks(page) });
  await page.mouse.move(700, 450);
  await expect(card).toBeHidden();
  await claude.click();
  await expect(claude.locator(".r-main")).toHaveAttribute("aria-current", "true");
  // its folder folded from the rail as in the list: its actors go, and come back
  await folder.click();
  await expect(rail.locator(".r-top > .r-ffold > .r-fname .nm")).toHaveText(GATHERER);
  await expect(rail.locator(".r-actor")).toHaveCount(1); // the one shown stays in view
  await rail.locator(".r-top > .r-ffold > .r-fname").click();
  await expect(actors).toHaveCount(2);
});

test("the rail's avatars have the list's bookmark and ×, over their corners: pressed, they save or close, not show", async ({
  page,
}) => {
  // the home as the server has it, but the Claude Code actor's process run by the platform, so it can be closed (its
  // stream held back, so the server's own home does not replace it)
  await homeRouted(page, (home) => {
    const claude = home.gatherers
      .find((x: { name: string }) => x.name === GATHERER)
      .agents.find((a: { harness?: string }) => a.harness === "claude");
    claude.session = { session_id: "s-claude", pid: 4242, status: "idle", cwd: "/work/demo" };
    claude.chattable = true;
    return home;
  });
  await homeStill(page);
  const asked = await listCalls(
    page,
    // as the server answers: every actor saved
    (c) =>
      c.call === "agents.save"
        ? c.saved
          ? { [String(c.group)]: { [String(c.channel)]: "2026-10-01T00:00:00Z" } }
          : {}
        : null,
    /^agents\.(save|close)$/,
  );
  const saved = () => asked.filter((c) => c.call === "agents.save"),
    stopped = () => asked.filter((c) => c.call === "agents.close");
  await open(page);
  await side(page).locator("#agents .lb-fold").click();
  const rail = side(page).locator("#rail");
  const claude = rail.locator(".r-actor", { hasText: CLAUDE });
  const codex = rail.locator(".r-actor", { hasText: CODEX });
  await expect(claude.locator(".close-btn")).toHaveCount(1);
  await expect(codex.locator(".close-btn")).toHaveCount(0); // no process of it the platform runs: none to close
  // one under the other at the tile's left, beside the avatar -- the bookmark on top: no taller for them, and shown
  // only while hovered
  const [tile, pic, bookmark, x] = await Promise.all(
    [claude, claude.locator(".r-pic"), claude.locator(".save-btn"), claude.locator(".close-btn")].map((n) =>
      n.boundingBox(),
    ),
  );
  for (const b of [bookmark!, x!]) {
    expect(b.x + b.width).toBeLessThanOrEqual(pic!.x);
    expect(b.x).toBeGreaterThanOrEqual(tile!.x - 0.5);
    expect(b.y).toBeGreaterThanOrEqual(tile!.y);
    expect(b.y + b.height).toBeLessThanOrEqual(pic!.y + pic!.height);
  }
  expect(bookmark!.y + bookmark!.height).toBeLessThanOrEqual(x!.y);
  await expect(claude.locator(".close-btn")).toHaveCSS("opacity", "0");
  await claude.hover();
  await expect(claude.locator(".close-btn")).toHaveCSS("opacity", "1");
  await claude.locator(".save-btn").click();
  await expect.poll(() => saved().length).toBe(1);
  expect(saved()[0]).toMatchObject({ group: GATHERER, saved: true });
  await expect(claude.locator(".save-btn.on")).toHaveCount(1); // filled -- and, the pointer away, hidden as any's
  await page.mouse.move(700, 450);
  await expect(claude.locator(".save-btn.on")).toHaveCSS("opacity", "0");
  await claude.hover(); // its card says it is saved
  await expect(popupPage(page).locator("#actor-card .c-saved")).toHaveText("Saved");
  await page.mouse.move(700, 450);
  await expect(claude.locator(".r-main")).toHaveAttribute("aria-current", "false"); // pressing it did not show the actor
  await claude.hover();
  await claude.locator(".close-btn").click();
  await expect.poll(() => stopped().length).toBe(1);
  expect(stopped()[0]).toEqual({ call: "agents.close", channel: "s-claude" });
  await expect(claude.locator(".r-main")).toHaveAttribute("aria-current", "false");
});

test("a row keeps the keyboard's focus as time passes: the list is not drawn again for its clocks", async ({
  page,
}) => {
  const homed = streamHome(page);
  await page.clock.install({ time: new Date(NOW * 1000) }); // a clock that runs (open() fixes it)
  await page.goto("/");
  await expect(side(page).locator("#agents")).toContainText(GATHERER);
  await homed; // the stream's first home come before the clock moves on, not to a list already 95 s on
  await page.clock.fastForward(15_000); // the list as it settles after loading, drawn again once
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: "Parser fixes" });
  await claude.locator(".a-main").focus();
  await expect(claude.locator(".a-main")).toBeFocused();
  await page.clock.fastForward(95_000); // the page's 30 s redraws, three of them
  await expect(claude.locator(".a-main")).toBeFocused();
});

test("a bookmark the server refused is taken back, with no home coming to say so", async ({ page }) => {
  await homeStill(page); // no home after the first: the page's own copy shown
  await listCalls(
    page,
    () => {
      throw new Refused("refused", "disk full");
    },
    /^agents\.save$/,
  );
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: "Parser fixes" });
  await claude.hover();
  await claude.locator(".save-btn").click();
  await expect(page.locator(".pane-note")).toContainText("Not saved"); // (the Sidebar's word: notify.say)
  await expect(claude.locator(".save-btn.on")).toHaveCount(0);
});

test("a rail bookmark under a resting pointer stays shown, every frame, while the rail scrolled is drawn again", async ({
  page,
}) => {
  // the home the list follows (the Sidebar's) passed through, its latest home kept, to be sent again with an actor
  // moved on, as a running one's is
  const moved = { by: 0 };
  const routed = await panelRouted(page, "sidebar");
  routed.change.push((home) => {
    const a = (home as { gatherers: { agents: { last?: number }[] }[] }).gatherers[0].agents[0];
    a.last = (a.last || 0) + moved.by;
    return home;
  });
  await page.setViewportSize({ width: 1300, height: 260 }); // short, so the rail scrolls
  await open(page);
  await expect.poll(() => routed.homes.length).toBeGreaterThan(0); // the rail drawn from the stream's home before it's scrolled
  await side(page).locator("#agents .lb-fold").click();
  const list = side(page).locator("#rail .r-actors");
  await list.evaluate((n) => (n.scrollTop = 60));
  await expect.poll(() => list.evaluate((n) => n.scrollTop)).toBeGreaterThan(0);
  const tile = side(page).locator('#rail .r-actor:has(> .r-main[aria-current="false"])').first(); // the one shown has its buttons anyway
  const card = await tile.getAttribute("data-card");
  await tile.locator(".save-btn").hover();
  await expect(tile.locator(".save-btn")).toHaveCSS("opacity", "1");
  // its bookmark's opacity each frame for a while, the home sent again twice meanwhile
  const frame = (await (await page.locator(SIDE).elementHandle())!.contentFrame())!;
  const frames = frame.evaluate(
    (card) =>
      new Promise<{ opacities: string[]; replaced: boolean }>((done) => {
        const mark = () =>
          [...document.querySelectorAll<HTMLElement>("#rail .r-actor")]
            .find((t) => t.dataset.card === card)!
            .querySelector(".save-btn")!;
        const first = mark(),
          opacities: string[] = [],
          t0 = performance.now();
        let replaced = false;
        const tick = () => {
          const b = mark();
          replaced ||= b !== first;
          opacities.push(getComputedStyle(b).opacity);
          if (performance.now() - t0 < 900) requestAnimationFrame(tick);
          else done({ opacities, replaced });
        };
        requestAnimationFrame(tick);
      }),
    card,
  );
  for (const k of [1, 2]) {
    await page.waitForTimeout(250);
    moved.by = k;
    routed.again();
  }
  const { opacities, replaced } = await frames;
  expect(replaced).toBe(false); // the rail drawn again keeps the bookmark under the pointer, so none fades in...
  expect(opacities.filter((o) => o !== "1")).toEqual([]); // ...and it never faded out
});

/** The Monitor: its pane in the overlay slot, and its own page in that pane's frame. */
const monitorPane = (page: Page) => page.locator("#slot-overlay .app-pane[data-app=monitor]");
const monitorPage = (page: Page) => monitorPane(page).frameLocator("iframe").locator("#monitor");

test("shows every agent over the whole page", async ({ page }) => {
  await open(page);
  await expect(page.locator(".side .lb-full")).toHaveCount(0); // not the list's: the top bar's, by the logo
  const full = page.locator("#top-full .lb-full");
  await full.click();
  const monitor = monitorPage(page);
  await expect(monitorPane(page)).toBeVisible();
  await expect(monitor).toContainText("Parser fixes");
  await expect(monitor).toContainText("Spawn one subagent");
  await expect(monitor.locator(".m-card .c-now.said").first()).toBeVisible(); // (each card's turn read)
  await expect(full).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveScreenshot("list-over-page.png", { mask: masks(page) });
  await full.click(); // pressed again: the list as it was
  await expect(monitorPane(page)).toBeHidden();
  await expect(side(page).locator("#agents")).toBeVisible();
  await expect(full).toHaveAttribute("aria-pressed", "false");
  await full.click(); // and Esc, from its frame: gone again
  await expect(monitor).toContainText("Parser fixes");
  await monitor.locator(".m-head").first().focus();
  await page.keyboard.press("Escape");
  await expect(monitorPane(page)).toBeHidden();
  await expect(full).toHaveAttribute("aria-pressed", "false");
});

test("shows a card's agent once picked in the Monitor, the Monitor gone", async ({ page }) => {
  await open(page);
  await expect(side(page).locator('#agents .agent[data-current="true"]')).toContainText("Spawn one subagent");
  await page.locator("#top-full .lb-full").click();
  await monitorPage(page).locator(".m-card", { hasText: "Parser fixes" }).click();
  await expect(monitorPane(page)).toBeHidden();
  await expect(page.locator("#top-full .lb-full")).toHaveAttribute("aria-pressed", "false");
  await expect(side(page).locator('#agents .agent[data-current="true"]')).toContainText("Parser fixes");
  // and the actor shown marked as such the next time
  await page.locator("#top-full .lb-full").click();
  await expect(monitorPage(page).locator('.m-card[aria-current="true"]')).toContainText("Parser fixes");
});

test("lists a saved agent with the open ones while open, and in its saved line once closed", async ({ page }) => {
  // the home as the server has it, but both actors saved for later and the Codex one closed (its stream held back, so
  // the server's own home, with neither, does not replace it)
  let codexChannel = "";
  await homeRouted(page, (home) => {
    const g = home.gatherers.find((x: { name: string }) => x.name === GATHERER);
    const codex = g.agents.find((a: { harness?: string }) => a.harness === "codex");
    codex.status = "closed";
    codexChannel = codex.channel;
    home.saved = {
      [GATHERER]: Object.fromEntries(g.agents.map((a: { channel: string }) => [a.channel, "2026-10-01T00:00:00Z"])),
    };
    return home;
  });
  await homeStill(page);
  await open(page);
  const claude = side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE });
  await expect(claude).toBeVisible();
  await expect(claude.locator(".save-btn.on")).toHaveCount(1); // still saved: its bookmark filled
  // the open one listed with the open ones; the closed one in the saved line, under them, apart from the closed
  const saved = side(page).locator("#agents .fold-line", { hasText: "saved" });
  await expect(saved).toHaveText("▸ 1 saved");
  await expect(side(page).locator("#agents .fold-line", { hasText: "closed" })).toHaveCount(0);
  // (in the test group's folder, where they are filed)
  const order = await side(page)
    .locator(`#agents .folder-line[data-key="folder:${await groupFolder(page)}"] + .f-kids`)
    .evaluate((box) =>
      [...box.querySelectorAll(".agent, .fold-line")].map((n) =>
        n.matches(".fold-line") ? `[${n.textContent}]` : n.getAttribute("data-key") || "",
      ),
    );
  const claudeKey = await claude.getAttribute("data-key");
  expect(order.indexOf(claudeKey || "?"), order.join(" | ")).toBeLessThan(order.indexOf("[▸ 1 saved]"));
  expect(codexChannel).not.toBe("");
  await saved.click();
  await expect(saved).toHaveText("▾ 1 saved");
  await expect(side(page).locator(`#agents .agent[data-key="${GATHERER}/${codexChannel}"]`)).toBeVisible();
});

test("keeps each agent in its place whatever its status: the newest first, under no heading", async ({ page }) => {
  // the home as the server has it, but its older actor at work (its stream held back, so the server's own home does
  // not replace it): it stays under the newer one, as it would at rest
  let order: string[] = [];
  await homeRouted(page, (home) => {
    const g = home.gatherers.find((x: { name: string }) => x.name === GATHERER);
    const agents = [...g.agents].sort(
      (x: { created?: number }, y: { created?: number }) => (y.created || 0) - (x.created || 0),
    );
    agents[agents.length - 1].status = "running";
    order = agents.map((a: { channel: string }) => `${GATHERER}/${a.channel}`);
    return home;
  });
  await homeStill(page);
  await open(page);
  await expect(side(page).locator("#agents .agent .dot.running")).toHaveCount(1);
  const shown = await side(page)
    .locator("#agents .agent:not([data-of-app])")
    .evaluateAll((ns) => ns.map((n) => n.getAttribute("data-key")));
  expect(shown).toEqual(order);
  await expect(side(page).locator("#agents .agent-group")).toHaveCount(0); // no "Running", no "Idle"
});
