// What the tests share: the test home's actors (galaxia/testing/home.py, served by its serve.py; Galaxia's own
// tests' by tests/web_home.py) and the page opened on them at its fixed clock.
import { expect, type Locator, type Page } from "./pw";
import { sidebar } from "./sidebar";

/** When the test home's sessions were stored (home.py's AT), in seconds. */
export const AT = 1790874000;
/** When the tests run, as the page's clock and the served platform's say (home.py's NOW). */
export const NOW = AT + 3600;
export const GATHERER = "demo";
/** The actors' rows in the list, by what each shows: the Claude Code actor's name, the Codex actor's last request. */
export const CLAUDE = "Parser fixes";
export const CODEX = "Spawn one subagent";

/** The page at `url`, an hour after the sessions, the list loaded (the Sidebar's, in its frame: sidebar.ts). Each test
 * has a browser of its own, so nothing the page keeps in it (the panes, the list's mode, the theme) carries over from
 * another test. */
export async function open(page: Page, url = "/") {
  await page.clock.setFixedTime(new Date(NOW * 1000));
  await page.goto(url);
  // (a home whose side slot another first party app has -- a test app of it -- has no list there: that app instead)
  const app = page.locator("#slot-side > .app-pane");
  await expect(app).toHaveCount(1);
  if ((await app.getAttribute("data-app")) === "sidebar")
    await expect(sidebar(page).locator("#agents")).toContainText(GATHERER);
}

/** Once the page's first home has come (the home.watch it asks as its script starts, on its own connection): the page
 * settled on what the server says. A test that moves the clock on before then has that home come to a list already
 * moved on. Called before the page is opened. */
export function streamHome(page: Page): Promise<void> {
  return new Promise((done) =>
    page.on("websocket", (ws) => {
      const u = new URL(ws.url());
      if (u.pathname !== "/_galaxia/ws" || u.search) return;
      ws.on("framereceived", (f) => {
        if (typeof f.payload !== "string" || !f.payload.startsWith('{"stream"'))
          return;
        const m = JSON.parse(f.payload) as { item?: { home?: unknown } };
        if (m.item && m.item.home) done();
      });
    }),
  );
}

/** The page with the actor whose row shows `text` picked in the list: (DESIGN.md 44.8) its own row -- an app's own agent
 * has one under Agents beside its app's row, named so too -- else, a list from before, the row that shows it (its
 * task's). */
export async function openActor(page: Page, text: string) {
  await open(page);
  const any = sidebar(page).locator("#agents .agent", { hasText: text });
  await any.first().waitFor();
  const own = sidebar(page).locator("#agents .agent:not(.task):not(.app-row)", {
    hasText: text,
  });
  await ((await own.count()) ? own : any).click();
}

/** What a screenshot covers: the home's path (a temporary folder, other on each run). */
export const masks = (page: Page) => [
  page.locator("#home"),
  page.locator(".cfg-path"),
];

/** `l`'s box once it has one. A row of the list is drawn again as what is shown changes (tab numbers, the task shown),
 * and one measured just as it is replaced has no box: measured again, on the row drawn now. */
export async function settledBox(
  l: Locator,
): Promise<{ x: number; y: number; width: number; height: number }> {
  let b: Awaited<ReturnType<Locator["boundingBox"]>> = null;
  await expect
    .poll(async () => (b = await l.boundingBox()) !== null)
    .toBe(true);
  return b!;
}

/** The slots whose panels the page makes out of sight once it has started (features/layout/slots.ts's placeLater):
 * the overlay's (Manage groups, the Monitor), the corner's (Notifications) and a new tab's page (the Launcher). */
export const LATER_SLOTS = ["overlay", "corner", "new_tab"];

/** The panels the page makes out of sight once it has started loaded: each first party app's of LATER_SLOTS the
 * platform lists -- for a test that checks what holds once they have (focus-on-load.spec: the keyboard still where a
 * press put it as they loaded; the page starts their processes as it starts, so they take it from no frame:
 * features/layout/slots.ts, THE PROCESSES OF THE PLACES OUT OF SIGHT), or one that needs the page a moment past its
 * start (apps.spec's openNotepad: a row's hover card come). */
export async function settled(page: Page): Promise<void> {
  const listed = (await (await page.request.get("/api/apps")).json()) as {
    apps: {
      name: string;
      first_party: boolean;
      slot: string;
      panel: string | null;
    }[];
  };
  for (const app of listed.apps)
    if (app.first_party && app.panel && LATER_SLOTS.includes(app.slot))
      await expect(
        page
          .locator(`.app-pane[data-app=${app.name}] iframe`)
          .first()
          .contentFrame()
          .locator("body > *")
          .first(),
      ).toBeAttached();
}
