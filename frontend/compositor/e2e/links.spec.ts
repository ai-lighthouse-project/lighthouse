// Links clicked in an actor's pane (features/layout/pane-links.ts, openLink): opened in the app that takes the open-url
// intent, in the actor's task -- a new one put in the task of an actor that has none, else told the one it has -- a key
// held too (29.6). A page an app's panel asks for (the same intent), a coordinator agent's link (29.6): in one of no
// task, beside it. (29.6) A page the desktop app is asked to open away from the page: as a click on it in the pane its
// frame is in, else in one of no agent's. (29.6) Google's OAuth consent: never an app's. The app is Scribe, a test app
// (tests/apps/scribe/), whose panel says what it is handed and asks its backend to open it; the host's answers and its
// backend's are the routes here, and the page's calls of the host on its own connection (apps.open, apps.list).
import type { Page } from "@playwright/test";
import {
  appOrigin,
  appsListedAs,
  chat,
  closePanel,
  expect,
  fakePanelSocket,
  homeRouted,
  homeStill,
  opensAs,
  test,
} from "./test";
import { CLAUDE, GATHERER, openActor } from "./home";
import { desktopWindows } from "./desktop-windows";
import { raise, useAppStartGroup } from "./app-home";
import { listAppsAs } from "./list-calls";
import { withViews } from "./list-tree";
import { panelRouted } from "./panel-as";

const KEY = "0123456789abcdef";
const LINK = "https://example.com/docs";
const beside = process.platform === "darwin" ? "Meta" : "Control";
const appPane = (page: Page) => page.locator("#top-row > .app-pane[data-app=scribe]");
/** Whether `url` is Scribe KEY's panel asking its backend (lighthouse.request: /api/<what>, the instance in its query) for
 * `what` -- "": for anything. */
const scribeAsked = (url: URL, what: string) =>
  url.origin === appOrigin("scribe") &&
  (what ? url.pathname === `/api/${what}` : url.pathname.startsWith("/api/")) &&
  url.searchParams.get("instance") === KEY;

/** Scribe KEY, as the platform lists it. */
const SCRIBE = { id: KEY, app: "scribe", gatherer: GATHERER, folder: "/work", title: "work", data: {} };
/** The host as the test sets it: the Claude Code actor attached to Scribe KEY (the two one task) once `attached`
 * says so; the page's opens of an app (apps.open, on its own connection) of a group each recorded and answered with
 * what `open` makes of it (that Scribe, by default; null: passed on); its backend answering {}, the links it is asked
 * to open recorded. */
async function host(
  page: Page,
  attached: () => boolean,
  open: (args: Record<string, unknown>) => unknown = () => SCRIBE,
  coordinator = false, // (29.6) the Claude Code actor its group's coordinator agent
) {
  const seen = { channel: "", opened: [] as Record<string, unknown>[], links: [] as string[] };
  const task = () => ({ tasks: [{ id: 99, name: "" }], tasked: { [seen.channel]: 99, [`app:${KEY}`]: 99 } });
  await homeRouted(page, (home) => {
    const claude = home.gatherers
      .find((g: { name: string }) => g.name === GATHERER)
      .agents.find((a: { harness: string }) => a.harness === "claude");
    seen.channel = claude.channel;
    if (coordinator) claude.role = "coordinator";
    if (attached()) withViews(home, (had) => ({ tasks: { ...had.tasks, [GATHERER]: task() } }));
    return home;
  });
  await appsListedAs(page, (got, group) => {
    if (group !== undefined && attached()) {
      got.instances.push(SCRIBE);
      got.attached[KEY] = [seen.channel];
      withViews(got, (had) => ({ tasks: { ...had.tasks, [GATHERER]: task() } })); // (and in the list's tree it carries)
    }
    return got;
  });
  await opensAs(page, (args, go) => {
    if (args.group === "") return false; // (the home's own: the slots')
    const made = open(args);
    if (made === null) return false;
    seen.opened.push(args);
    go.answer(made);
    return true;
  });
  await homeStill(page);
  await page.route(
    (url) => scribeAsked(url, ""),
    (route) => route.fulfill({ json: {} }),
  );
  await fakePanelSocket(page, KEY);
  await page.route(
    (url) => scribeAsked(url, "open"),
    (route) => {
      seen.links.push(route.request().postDataJSON().url);
      return route.fulfill({ json: { done: LINK } });
    },
  );
  await page
    .context()
    .route("https://example.com/**", (route) => route.fulfill({ contentType: "text/html", body: "" }));
  return seen;
}

/** A link in the actor's pane, where a message's is -- as messages draw them (@lighthouse/ui's md.ts): a tab of its own. */
async function addLink(page: Page) {
  await chat(page) // (Chat's panel: its frame, which hands its links to the page)
    .locator("#pane-here")
    .evaluate((pane, href) => {
      const a = Object.assign(document.createElement("a"), {
        id: "a-link",
        href,
        target: "_blank",
        rel: "noopener noreferrer",
      });
      a.textContent = "the docs";
      Object.assign(a.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
      pane.append(a);
    }, LINK);
  return chat(page).locator("#a-link");
}

test.beforeEach(async ({ page }) => {
  await useAppStartGroup(page);
});

test("a link of an agent with no app for it opens a new one in its task, at the link", async ({ page }) => {
  let opened = false;
  const seen = await host(
    page,
    () => opened,
    () => {
      opened = true; // the server puts the two in one task, the actor attached
      return SCRIBE;
    },
  );
  await openActor(page, CLAUDE);
  await (await addLink(page)).click();
  await expect(appPane(page)).toHaveCount(1);
  await expect.poll(() => seen.links).toEqual([LINK]); // told its panel, which asked its backend to open it
  expect(seen.opened).toEqual([expect.objectContaining({ app: "scribe", group: GATHERER, channel: seen.channel })]);
  await expect(page).toHaveURL(/127\.0\.0\.1/); // still the platform, no tab of its own
});

test("a link of an agent with one opens in it, no other made", async ({ page }) => {
  const seen = await host(page, () => true);
  await openActor(page, CLAUDE);
  await page.mouse.move(0, 0);
  const link = await addLink(page);
  await link.click();
  await expect(appPane(page)).toHaveCount(1);
  await expect.poll(() => seen.links).toEqual([LINK]);
  await link.click(); // again: told the same one
  await expect.poll(() => seen.links).toEqual([LINK, LINK]);
  expect(seen.opened).toEqual([]);
  await expect(appPane(page)).toHaveCount(1);
});

test("a link clicked with a key held opens as a plain click does, never the browser's (29.6)", async ({ page }) => {
  let opened = false;
  const seen = await host(
    page,
    () => opened,
    () => {
      opened = true;
      return SCRIBE;
    },
  );
  await openActor(page, CLAUDE);
  const link = await addLink(page);
  // the click as it would reach the link, were it the browser's: never, the page taking it first (no tab of its own)
  await link.evaluate((a) => a.addEventListener("click", () => (a.dataset.reached = "true")));
  for (const [i, key] of ([beside, "Shift", "Alt"] as const).entries()) {
    await link.click({ modifiers: [key] });
    await expect.poll(() => seen.links).toHaveLength(i + 1);
  }
  await expect(link).not.toHaveAttribute("data-reached");
  expect(seen.links).toEqual([LINK, LINK, LINK]);
  expect(seen.opened).toEqual([expect.objectContaining({ app: "scribe", group: GATHERER, channel: seen.channel })]);
  await expect(appPane(page)).toHaveCount(1);
  expect(page.context().pages()).toHaveLength(1);
});

test("a coordinator agent's link opens in one of no agent's, shown again and told after (29.6)", async ({ page }) => {
  let made = false; // the one the first link opened: in no task, no agent attached
  const scribe = { id: KEY, app: "scribe", gatherer: GATHERER, folder: null, title: "Scribe", data: {} };
  const seen = await host(
    page,
    () => false,
    (args) => {
      if (args.app !== "scribe") return null;
      made = true;
      return scribe;
    },
    true,
  );
  await listAppsAs(page, (got) => {
    if (made) (got.instances as unknown[]).push(scribe);
    return got;
  });
  await openActor(page, CLAUDE);
  const link = await addLink(page);
  await link.click();
  await expect(appPane(page)).toHaveCount(1);
  await expect.poll(() => seen.links).toEqual([LINK]);
  expect(seen.opened).toEqual([{ app: "scribe", group: GATHERER }]); // (no folder, no agent: one of no task)
  await link.click({ modifiers: [beside] }); // shown: told it, no other made
  await expect.poll(() => seen.links).toEqual([LINK, LINK]);
  expect(seen.opened).toHaveLength(1);
  await expect(page).toHaveURL(/127\.0\.0\.1/);
  expect(page.context().pages()).toHaveLength(1);
});

test("a page the desktop app is asked to open away from the page: as a click in the pane it came from (29.6)", async ({
  page,
}) => {
  const app = await desktopWindows(page);
  let opened = false;
  const seen = await host(
    page,
    () => opened,
    () => {
      opened = true;
      return SCRIBE;
    },
  );
  await openActor(page, CLAUDE);
  await chat(page)
    .locator("#pane-here")
    .click({ position: { x: 5, y: 5 } }); // (its frame in focus: the one it came from)
  expect(await app.openUrl(LINK)).toBe(true);
  await expect(appPane(page)).toHaveCount(1);
  await expect.poll(() => seen.links).toEqual([LINK]);
  expect(seen.opened).toEqual([expect.objectContaining({ app: "scribe", group: GATHERER, channel: seen.channel })]);
  // from no pane's frame: the one shown told it, none other made
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  expect(await app.openUrl(LINK)).toBe(true);
  await expect.poll(() => seen.links).toEqual([LINK, LINK]);
  expect(seen.opened).toHaveLength(1);
  // the platform's own page, or no web page: not taken (the desktop app's own to do with)
  expect(await app.openUrl(new URL("/x", page.url()).href)).toBe(false);
  expect(await app.openUrl("mailto:a@b.c")).toBe(false);
});

test("Google's OAuth consent is the system's browser's, never an app's: a click, the desktop's hand-off (29.6)", async ({
  page,
}) => {
  const SIGN_IN = "https://accounts.google.com/o/oauth2/v2/auth?client_id=x&redirect_uri=http%3A%2F%2F127.0.0.1%3A1%2F";
  const app = await desktopWindows(page);
  const seen = await host(page, () => false);
  await page
    .context()
    .route("https://accounts.google.com/**", (route) => route.fulfill({ contentType: "text/html", body: "" }));
  await openActor(page, CLAUDE);
  await chat(page)
    .locator("#pane-here")
    .evaluate((pane, href) => {
      const a = Object.assign(document.createElement("a"), { id: "a-signin", href, target: "_blank" });
      a.textContent = "sign in";
      Object.assign(a.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
      pane.append(a);
    }, SIGN_IN);
  const opened = page.context().waitForEvent("page");
  await chat(page).locator("#a-signin").click();
  expect((await opened).url()).toContain("accounts.google.com"); // a tab of its own (the desktop app's: out)
  expect(await app.openUrl(SIGN_IN)).toBe(false);
  expect(await app.openUrl("https://accounts.google.com/signin/oauth/consent?authuser=0&part=x")).toBe(false);
  expect(seen.links).toEqual([]);
  expect(seen.opened).toEqual([]);
  await expect(appPane(page)).toHaveCount(0);
});

test("a page a panel asks for opens in an app beside it; its panel closed, that one is shown again", async ({
  page,
}) => {
  let made = false; // the one the first page opened: in no task, no agent attached, the server's from then on
  const scribe = { id: KEY, app: "scribe", gatherer: GATHERER, folder: null, title: "Scribe", data: {} };
  const seen = await host(
    page,
    () => false,
    (args) => {
      if (args.app !== "scribe") return null; // the asking panel's own app
      made = true;
      setTimeout(() => list.again()); // (once the page has it)
      return scribe;
    },
  );
  await listAppsAs(page, (got) => {
    if (made) (got.instances as unknown[]).push(scribe);
    return got;
  });
  // (and in the home the list follows, once made, as the server lists an instance -- read after it opened, as the
  // server's next home is: the list takes a group's apps from the home read last, listAppsAs's open instances in it)
  const list = await panelRouted(page, "sidebar");
  list.change.push((home) =>
    made
      ? {
          ...home,
          now: Number(home.now || 0) + 1,
          app_groups: { ...(home.app_groups as Record<string, string>), [KEY]: GATHERER },
        }
      : home,
  );
  await openActor(page, CLAUDE);
  await raise(page, "open-url", { url: LINK });
  await expect(appPane(page)).toHaveCount(1);
  await expect.poll(() => seen.links).toEqual([LINK]); // told its panel, which asked its backend to open it
  expect(seen.opened).toEqual([{ app: "scribe", group: GATHERER }]); // (no folder: one of no task)
  await raise(page, "open-url", { url: LINK }); // shown: told it
  await expect.poll(() => seen.links).toEqual([LINK, LINK]);
  await closePanel(page, appPane(page)); // the panel closed, the app still open
  await expect(appPane(page)).toHaveCount(0);
  await raise(page, "open-url", { url: LINK });
  await expect(appPane(page)).toHaveCount(1); // the same one shown again, no other made
  await expect.poll(() => seen.links).toEqual([LINK, LINK, LINK]);
  expect(seen.opened).toHaveLength(1);
  await expect(page).toHaveURL(/127\.0\.0\.1/);
});
