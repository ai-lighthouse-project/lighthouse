import { useAppStartGroup } from "./app-home";
// Notifications (apps/notifications, a first party app in the screen's corner; the server's app_notices.py): an app's to
// the user -- a status of its own in the list (its row's dot, a task's, the counts), listed in its card, popped up in
// the screen's corner (Notifications' panel) -- seen once its panel is shown, dismissed from its card, cleared by the
// app; and an actor that comes to wait for the reader, or stops on an error, popped up the same way, unless it is in
// front of them or they turned actors' pop-ups off; and what apps offer on a notification (the point `notice`). The
// app is Notepad (tests/apps/notepad/, `notify`), sent its notifications through the route its panel's SDK calls.
import type { FrameLocator, Locator, Page, WebSocketRoute } from "@playwright/test";
import { applyHomePatch } from "@lighthouse/protocol";
import type { HomeChange } from "../src/core/model/types";
import { appOrigin, attachTo, closePanel, expect, lighthouseRouted, homeAs, oneProcess, test } from "./test";
import { CLAUDE, CODEX, GATHERER, openActor } from "./home";
import { popupPage, side, openAppsMenu } from "./sidebar";

oneProcess(); // (hovers, drags and pulls across frames: e2e/test.ts)

const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";
const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";

/** Notifications' panel, in the screen's corner: where its pop-ups are. */
const corner = (page: Page): FrameLocator => page.frameLocator("#slot-corner iframe");
const pops = (page: Page, cls = ""): Locator => corner(page).locator(`.pop${cls}`);
/** Whether a mark is drawn in the notification's colour (--notice), as the frame it is in has it -- not merely given its
 * class: the Sidebar's frame draws with its own sheets, not the page's. */
const inNoticeColour = (mark: Locator): Promise<boolean> =>
  mark.evaluate((el) => {
    const probe = document.createElement("i");
    probe.style.color = "var(--notice, transparent)";
    document.body.append(probe);
    const want = getComputedStyle(probe).color;
    probe.remove();
    return want !== "rgba(0, 0, 0, 0)" && getComputedStyle(el).backgroundColor === want;
  });

async function openNotepad(page: Page): Promise<{ pane: Locator; instance: string }> {
  await openAppsMenu(page);
  await popupPage(page).locator(".row-menu[role=menu]").getByText("Notepad", { exact: true }).click();
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane.frameLocator("iframe").locator("body[data-ready='1']")).toHaveCount(1);
  const src = (await pane.locator("iframe").getAttribute("src")) || "";
  await cornerReady(page);
  return { pane, instance: new URL(src).searchParams.get("instance") || "" };
}
/** Once Notifications has its first home: what comes after it, it says. */
const cornerReady = (page: Page) => expect(corner(page).locator("body[data-ready='1']")).toHaveCount(1);
/** A choice of the settings' "Notifications" pressed, and kept (Notifications' settings, told its panel): the page's
 * apps.choose answered (on its own connection, routed before the page opened: lighthouseRouted). */
async function heed(page: Page, pick: string) {
  const r = await lighthouseRouted(page);
  let answered = false;
  const kept = new Promise<unknown>((done) =>
    r.replies.push((call, _args, value) => {
      if (call === "apps.choose" && !answered) {
        answered = true;
        done(value);
      }
      return value;
    }),
  );
  await page.locator(`[data-heed="${pick}"]`).click();
  expect(await kept).toMatchObject({ settings: { actors: pick === "actors:on" } });
}

type Item = Record<string, unknown>;
/** The connection of Notifications' panel (its origin's /_lighthouse/ws), passed through the test: `each` given every
 * stream item the platform sends (its call, its id) -> the item to send on (null: none), and its socket; `take`, each
 * call the panel makes -> its answer here (undefined: passed on to the platform). */
async function cornerRouted(
  page: Page,
  each: (call: string, id: number, item: Item, ws: WebSocketRoute) => Item | null,
  take: (call: string, args: Item) => unknown = () => undefined,
) {
  const listed = (await (await page.request.get("/api/apps")).json()) as { apps: { slot?: string; origin: string }[] };
  const port = new URL(listed.apps.find((a) => a.slot === "corner")!.origin).port;
  await page.routeWebSocket(
    (url) => url.port === port && url.pathname === "/_lighthouse/ws",
    (ws) => {
      const server = ws.connectToServer();
      const calls = new Map<number, string>(); // its calls, by id
      const parsed = (m: string | Buffer) => {
        try {
          return typeof m === "string" ? (JSON.parse(m) as Item) : null;
        } catch {
          return null;
        }
      };
      ws.onMessage((m) => {
        const c = parsed(m);
        if (c && typeof c.id === "number" && typeof c.call === "string" && !c.bytes) {
          calls.set(c.id, c.call);
          const answer = take(c.call, (c.args || {}) as Item);
          if (answer !== undefined) return ws.send(JSON.stringify({ reply: c.id, value: answer }));
        }
        server.send(m);
      });
      server.onMessage((m) => {
        const got = parsed(m);
        const call = got && typeof got.stream === "number" ? calls.get(got.stream) : undefined;
        if (!got || !call || !got.item || typeof got.item !== "object" || got.bytes) return ws.send(m);
        const item = each(call, got.stream as number, got.item as Item, ws);
        if (item) ws.send(JSON.stringify({ ...got, item }));
      });
    },
  );
}

type Home = Record<string, unknown>;
/** The page's homes passed through `change` (homeAs), and the home Notifications follows itself (home.watch, on its
 * panel's own connection) too: each sent whole, as `change` makes the server's; `again()` sends both again. */
async function homesAs(page: Page, change: (home: Home) => Home) {
  const homes = await homeAs(page, change);
  // each home.watch's home as the server sent it, by its socket and stream
  const followed: { ws: WebSocketRoute; id: number; home: Home; v: unknown }[] = [];
  await cornerRouted(page, (call, id, item, ws) => {
    if (call !== "home.watch") return item;
    let had = followed.find((f) => f.ws === ws && f.id === id);
    if (item.home) {
      if (!had) followed.push((had = { ws, id, home: {}, v: null }));
      had.home = item.home as Home;
    } else if (had) had.home = applyHomePatch(had.home, item.changes as HomeChange[]);
    else return item;
    had.v = item.v;
    return { home: change(structuredClone(had.home)), v: item.v };
  });
  return {
    again: () => {
      homes.again();
      for (const f of followed)
        f.ws.send(JSON.stringify({ stream: f.id, item: { home: change(structuredClone(f.home)), v: f.v } }));
    },
  };
}

/** A notification of Notepad's instance, as its panel or its backend sends one. */
async function notify(page: Page, instance: string, n: Record<string, unknown>) {
  const r = await page.request.post("/api/apps/notify", {
    data: { app: "notepad", gatherer: GATHERER, instance, ...n },
  });
  expect(r.status()).toBe(200);
  return ((await r.json()) as { id: string }).id;
}

/** Its open notifications' titles, as the server's home has them. */
async function openOnServer(page: Page, instance: string): Promise<string[]> {
  type Home = { gatherers: { name: string; apps?: Record<string, { notices: { title: string }[] }> }[] };
  const home = (await (await page.request.get("/api/home")).json()) as Home;
  const g = home.gatherers.find((x) => x.name === GATHERER);
  return ((g && g.apps && g.apps[instance]) || { notices: [] }).notices.map((n) => n.title);
}

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("an app's notification: its row's status, counted, popped up, in its card; its panel shown, seen", async ({
  page,
}) => {
  await openActor(page, CLAUDE);
  const { pane, instance } = await openNotepad(page);
  await closePanel(page, pane); // its panel closed: the app still open, a row of its own
  const row = side(page).locator(`#agents .dock-entry[data-instance="${instance}"]`);
  await expect(row.locator(".dock-app[data-open]:not([data-status])")).toHaveCount(1);
  await notify(page, instance, { title: "Build failed", text: "3 tests failed", where: { run: 7 } });
  await expect(row.locator(".dock-status.notified")).toHaveCount(1);
  await expect(page.locator("#top-totals .count.notified")).toHaveText("1");
  expect(await inNoticeColour(row.locator(".dock-status.notified"))).toBe(true);
  expect(await inNoticeColour(page.locator("#top-totals .count.notified i"))).toBe(true);
  const pop = pops(page, ".notified");
  await expect(pop).toHaveCount(1);
  await expect(pop).toContainText("Build failed");
  await expect(pop).toContainText("3 tests failed");
  await expect(pop).toContainText("Notepad");
  await row.hover(); // its card: the notification, not yet seen
  await expect(popupPage(page).locator("#actor-card .c-notice.new")).toContainText("Build failed");
  await page.mouse.move(900, 600);
  // the pop-up clicked: the app's panel shown, handed where the notification said -- and so seen
  await pop.locator(".pop-open").click();
  await expect(pop).toHaveCount(0);
  const panel = page.locator("#top-row > .app-pane[data-app=notepad]").frameLocator("iframe");
  await expect(panel.locator("#intent")).toHaveText('notice {"run":7}');
  await expect(row.locator(".dock-status.notified")).toHaveCount(0);
  await expect(page.locator("#top-totals .count.notified")).toHaveCount(0);
  expect(await openOnServer(page, instance)).toEqual(["Build failed"]); // seen is the reader's: still open on the server
  // one sent while its panel is in front: seen at once, nothing popped up
  await notify(page, instance, { title: "While you look" });
  await expect.poll(() => openOnServer(page, instance)).toContain("While you look");
  await page.waitForTimeout(400);
  await expect(pops(page)).toHaveCount(0);
  await expect(row.locator(".dock-status.notified")).toHaveCount(0);
});

test("an app's quiet notification (show []): listed, counted and in its card, never popped up", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, instance } = await openNotepad(page);
  await closePanel(page, pane);
  const row = side(page).locator(`#agents .dock-entry[data-instance="${instance}"]`);
  await notify(page, instance, { title: "3 new messages in #design", text: "Leo: done", show: [] });
  await expect(row.locator(".dock-status.notified")).toHaveCount(1);
  await expect(page.locator("#top-totals .count.notified")).toHaveText("1");
  await page.waitForTimeout(400);
  await expect(pops(page)).toHaveCount(0);
  await row.hover();
  await expect(popupPage(page).locator("#actor-card .c-notice.new")).toContainText("3 new messages in #design");
  // one that asks for the pop-up, after it: popped up
  await page.mouse.move(900, 600);
  await notify(page, instance, { title: "Maya Chen, direct message", show: ["ag"] });
  await expect(pops(page, ".notified")).toContainText("Maya Chen, direct message");
});

test("an app's backend notifies while its panel is closed; clicked on, the panel is handed where", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, instance } = await openNotepad(page);
  await closePanel(page, pane);
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]")).toHaveCount(0);
  // a reminder asked of its backend through its route, as its panel asks one (from the app's origin), now that the
  // panel is closed: one that came while the panel was still in front of the reader would be seen at once, not popped
  // up -- as a reminder asked half a second ahead of the panel's close did, when the close took longer
  const origin = appOrigin("notepad");
  const asked = await page.request.post(
    `${origin}/api/w/${GATHERER}/${instance}/remind?after=0&text=water%20the%20plants`,
    { headers: { origin } },
  );
  expect(asked.ok()).toBe(true);
  const row = side(page).locator(`#agents .dock-entry[data-instance="${instance}"]`);
  await expect(row.locator(".dock-status.notified")).toHaveCount(1);
  const pop = pops(page, ".notified");
  await expect(pop).toContainText("A reminder from your notepad");
  await expect(pop).toContainText("water the plants");
  await pop.locator(".pop-open").click();
  const panel = page.locator("#top-row > .app-pane[data-app=notepad]").frameLocator("iframe");
  await expect(panel.locator("#intent")).toHaveText('notice {"note":"water the plants"}');
});

test("in the folded rail: its tile's corner; the top bar's totals", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, instance } = await openNotepad(page);
  await closePanel(page, pane);
  await notify(page, instance, { title: "Seen in the rail" });
  await expect(page.locator("#top-totals .count.notified")).toHaveText("1");
  await side(page).locator("#agents .lb-fold").click();
  const rail = side(page).locator("#rail");
  await expect(rail.locator(".dock-status.notified")).toHaveCount(1);
  expect(await inNoticeColour(rail.locator(".dock-status.notified"))).toBe(true);
  expect(await inNoticeColour(page.locator("#top-totals .count.notified i"))).toBe(true);
  await rail.locator(".dock-app").hover(); // its card, from the rail too
  await expect(popupPage(page).locator("#actor-card .c-notice")).toContainText("Seen in the rail");
});

test("dismissed from its card, cleared by its app, its key's newer one in its place", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { pane, instance } = await openNotepad(page);
  await closePanel(page, pane);
  const row = side(page).locator(`#agents .dock-entry[data-instance="${instance}"]`);
  await notify(page, instance, { title: "Old build", key: "build" });
  await notify(page, instance, { title: "New build", key: "build" }); // the same key: in the first one's place
  await notify(page, instance, { title: "Dismiss me" });
  await expect(row.locator(".dock-status.notified")).toHaveCount(1);
  await row.hover();
  const card = popupPage(page).locator("#actor-card");
  await expect(card.locator(".c-notice")).toHaveCount(2);
  await expect(card.locator(".c-notice").first()).toContainText("Dismiss me"); // the newest first
  await card.locator(".c-notice", { hasText: "Dismiss me" }).locator(".take-out").click();
  await expect(card.locator(".c-notice")).toHaveCount(1);
  await expect.poll(() => openOnServer(page, instance)).toEqual(["New build"]);
  // cleared by the app, by its key (its panel's ag.notices.clear, its backend's Host.clear_notice)
  const r = await page.request.post("/api/apps/notices/settle", {
    data: { app: "notepad", gatherer: GATHERER, instance, which: "build", by: "app" },
  });
  expect(r.status()).toBe(200);
  await expect.poll(() => openOnServer(page, instance)).toEqual([]);
  await expect(row.locator(".dock-status.notified")).toHaveCount(0);
  await expect(card.locator(".c-st")).toHaveText("No notifications");
});

test("an app-linked task leaves its app notification badge to the dock", async ({ page }) => {
  await openActor(page, CLAUDE);
  const { instance } = await openNotepad(page);
  await attachTo(page, GATHERER, instance, CLAUDE_CHANNEL); // the actor attached: the two one task
  const task = side(page).locator("#agents .agent.task");
  await expect(task).toHaveCount(1);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click(); // another task shown: its panel put away
  await expect(page.locator("#top-row > .app-pane[data-app=notepad]:not([hidden])")).toHaveCount(0); // (kept for its tab, out of sight)
  await expect(task.locator(":scope > .a-main > .dot.notified")).toHaveCount(0);
  await notify(page, instance, { title: "Your turn" });
  await expect(side(page).locator('#apps-part [data-dock-app="notepad"] .dock-status.notified')).toHaveCount(1);
  await expect(task.locator(":scope > .a-main > .dot.notified")).toHaveCount(0);
  await expect(pops(page, ".notified")).toContainText("Your turn");
});

test("the dock tracks work and unread notifications for an app's attached agent", async ({ page }) => {
  let running = true;
  const homes = await homesAs(page, (home) => {
    for (const group of home.gatherers as { agents: { channel: string; status?: string }[] }[])
      for (const actor of group.agents)
        if (actor.channel === CLAUDE_CHANNEL) actor.status = running ? "running" : "idle";
    return home;
  });
  await openActor(page, CLAUDE);
  const { instance } = await openNotepad(page);
  await attachTo(page, GATHERER, instance, CLAUDE_CHANNEL);
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CODEX }).click();
  const dock = side(page).getByRole("button", { name: "Open Notepad", exact: true });
  await expect(dock).toHaveAttribute("data-status", "running");
  await notify(page, instance, { title: "Work has an update" });
  await expect(dock.locator(".dock-status.notified")).toBeVisible();
  await expect(dock).toHaveAttribute("data-status", "running"); // the notice beside the work, not in its place
  await expect(dock.locator(".dock-status.running")).toBeVisible();
  running = false;
  homes.again();
  await expect(dock).toHaveAttribute("data-status", "notified");
});

test("an agent that comes to wait for you, or stops on an error, pops up -- unless in front of you, or turned off", async ({
  page,
}) => {
  let codex: Record<string, unknown> = {};
  const homes = await homesAs(page, (home) => {
    for (const g of home.gatherers as { agents: { channel: string }[] }[])
      for (const a of g.agents) if (a.channel === CODEX_CHANNEL) Object.assign(a, codex);
    return home;
  });
  await openActor(page, CLAUDE);
  await cornerReady(page);
  const ask = { kind: "question", call: "call-1", at: 1, questions: [{ question: "Which fruit do you prefer?" }] };
  codex = { status: "asking", asking: ask };
  homes.again();
  const pop = pops(page, ".asking");
  await expect(pop).toContainText(`Waiting for you: ${CODEX}`);
  await expect(pop).toContainText("Which fruit do you prefer?");
  homes.again(); // the same question again: not popped up again
  await page.waitForTimeout(300);
  await expect(pops(page)).toHaveCount(1);
  await pop.locator(".pop-open").click(); // shows the actor
  await expect(side(page).locator("#agents .agent:not([data-of-app]):has(> .a-main[aria-current=true])")).toContainText(
    CODEX,
  );
  // now in front of the reader: its error is not popped up
  codex = { status: "error", stopped: { kind: "error", at: 2, text: "Overloaded" } };
  homes.again();
  await page.waitForTimeout(400);
  await expect(pops(page, ".error")).toHaveCount(0);
  // another shown, and actors' pop-ups turned off: nothing more
  await side(page).locator("#agents .agent:not([data-of-app])", { hasText: CLAUDE }).click();
  await page.locator("#about-btn").click();
  await heed(page, "actors:off");
  await expect(page.locator('[data-heed="actors:off"]')).toHaveAttribute("aria-pressed", "true");
  await page.locator("#about-btn").click();
  codex = { status: "error", stopped: { kind: "error", at: 3, text: "Overloaded again" } };
  homes.again();
  await page.waitForTimeout(400);
  await expect(pops(page)).toHaveCount(0);
  // turned on again: the next one pops up
  await page.locator("#about-btn").click();
  await heed(page, "actors:on");
  await page.locator("#about-btn").click();
  codex = { status: "error", stopped: { kind: "error", at: 4, text: "Overloaded once more" } };
  homes.again();
  await expect(pops(page, ".error")).toContainText(`Stopped on an error: ${CODEX}`);
  await expect(pops(page, ".error")).toContainText("Overloaded once more");
});

test("an app's notification's actions: what apps offer on it (the point `notice`), run with it", async ({ page }) => {
  const ran: Item[] = [];
  await cornerRouted(
    page,
    (call, _id, item) =>
      call === "contributions.watch"
        ? {
            ...item,
            commands: [{ app: "notepad", label: "Notepad", name: "later", title: "Remind me later", icon: "" }],
            menus: [{ app: "notepad", command: "later", on: "notice", when: "own" }],
          }
        : item,
    (call, args) => (call === "commands.run" ? (ran.push(args), null) : undefined),
  );
  await openActor(page, CLAUDE);
  const { pane, instance } = await openNotepad(page);
  await closePanel(page, pane);
  const id = await notify(page, instance, { title: "Stand up", text: "in 5 minutes" });
  const pop = pops(page, ".notified");
  await expect(pop.locator(".pop-act")).toHaveText("Remind me later");
  await pop.locator(".pop-act").click();
  await expect(pop).toHaveCount(0);
  expect(ran).toEqual([
    { app: "notepad", command: "later", target: { point: "notice", app: "notepad", instance, notice: id } },
  ]);
});
