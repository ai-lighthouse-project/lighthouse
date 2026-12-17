// What the browser tests share: Lighthouse's Playwright helpers, shipped with it for apps' tests too (lighthouse/testing/
// e2e/test.ts: `test` with its checks, the apps' origins, a panel's faked connection, an app's panel's menu, the engines'
// skips, one process for a file's frames...), and, the platform's own tests' alone, the page's home and its own
// connection changed on their way (chatAs, homeAs, homeStill, lighthouseAs, lighthouseHeld, lighthouseRouted).
import type { Frame, FrameLocator, Locator, Page } from "@playwright/test";
import {
  againItems,
  expect,
  pageHome,
  pageRouted,
  routeSocket,
  test as shipped,
  type Args,
  type CallGo,
  type Item,
  type PageHome,
  type Routed,
  type StreamAs,
} from "../../../lighthouse/testing/e2e/test";
import { applyHomePatch } from "@lighthouse/protocol";
import type { HomeChange } from "../src/core/model/types";

export * from "../../../lighthouse/testing/e2e/test";
import { panelRouted } from "./panel-as";
import { startPlatform, type HomeKind, type Platform } from "./platforms";
import { patched, type Patch } from "@lighthouse/turns/patch";

/** Lighthouse's shipped `test`, each worker on a platform of its own (platforms.ts): started as the worker starts, on a
 * fresh home of the project's kind (`homeKind`, playwright.config.ts), at ports of its own, and stopped with it --
 * every test's page and requests at its address (`baseURL`). */
export const test = shipped.extend<object, { homeKind: HomeKind; platform: Platform }>({
  homeKind: ["host", { scope: "worker", option: true }],
  platform: [
    async ({ homeKind }, use, worker) => {
      const log = `${worker.project.outputDir}/platform-w${worker.workerIndex}.log`;
      const platform = await startPlatform(homeKind, log);
      try {
        await use(platform);
      } finally {
        await platform.stop();
      }
    },
    { scope: "worker", timeout: 240_000 },
  ],
  baseURL: async ({ platform }, use) => use(platform.url),
  // The races a loaded machine brings, made to happen on every run: E2E_LATE=<call>[,<call>...] -- those calls of the
  // page's own connection answered E2E_LATE_MS late (default 1500), as a loaded machine answers them (home.watch: the
  // page's own home after the list's; agents.files: Chat's file reads; `apps.list@group`: a group's apps alone) --
  // and E2E_LATE_SIDE=<call>,... the Sidebar's (a row's click, layout.show). Unset, nothing is held. (2026-12-09: how
  // the load failures of layout-tabs-kept, windows-together and mini-history were found, and their fixes checked.)
  page: async ({ page }, use) => {
    const ms = Number(process.env.E2E_LATE_MS || 1500);
    const held = (names: string, call: string, args: Args) =>
      names
        .split(",")
        .some((n) => n === call || (n === `${call}@group` && typeof args.group === "string" && !!args.group));
    const own = process.env.E2E_LATE || "";
    if (own) await lighthouseHeld(page, (call, args) => held(own, call, args) && ms);
    const side = process.env.E2E_LATE_SIDE || "";
    if (side)
      (await panelRouted(page, "sidebar")).takers.push((call: string, args: Args, go: CallGo) => {
        if (!held(side, call, args)) return false;
        setTimeout(() => go.pass(), ms);
        return true;
      });
    await use(page);
  },
  // the browser's leave to notify, unasked, as Playwright's Chromium has it in every browser: "denied" (installed
  // Chrome's, PW_CHANNEL=chrome, is "default" -- the logo's menu drawing "Allow notifications…" for its "Blocked" line,
  // settings.spec's menu.png another); given, it stays given. Every page of the test's, and never a prompt.
  context: async ({ context }, use) => {
    await context.addInitScript(() => {
      if (!("Notification" in window)) return;
      const real = Object.getOwnPropertyDescriptor(Notification, "permission")?.get;
      if (!real) return;
      const leave = (): NotificationPermission => {
        const now = real.call(Notification) as NotificationPermission;
        return now === "default" ? "denied" : now;
      };
      Object.defineProperty(Notification, "permission", { configurable: true, get: leave });
      Notification.requestPermission = (async () => leave()) as typeof Notification.requestPermission;
    });
    await use(context);
  },
});

// What Chat follows of each actor comes on its panel's own connection -- every agent pane is Chat's panel (apps/chat), in
// a frame of its own, each with its connection (/_lighthouse/ws?gatherer=&instance=: an agent pane's, bound to no
// instance) -- the system tier's agents.view: its items {actor} (the actor as the home lists it), {harnesses},
// {detail} -- and Chat's backend's view of its conversation (`chat/<agent>/watch`: frames over the same connection,
// requests.stream), which the routes here name as agents.view's {chat} items (`{channel, group}` its args), as they
// were before Chat's backend made it; what it asks goes on it too (agents.send, ...), but a turn's files, which Chat's
// backend answers over HTTP (`chat/<agent>/files`: named here the call agents.files, {channel, group, turn?, cwd}),
// and the History view's outline, search, export and model runs, its backend's too (`history/outline`, `search`,
// `export`, `complete`: named here the calls history.outline ... history.complete, as they were before its backend made
// them -- their args the request's query, or its body);
// the page's own connection carries its home (home.watch: pageHomeRouted, homeAs). One route of those connections for a page (`lighthouseRouted`: each
// agent pane's, with the same takers as the page's own /_lighthouse/ws, which Lighthouse's shipped helpers route --
// lighthouse/testing/e2e/connection.ts's pageRouted, which fakePanelSocket adds to too), which each helper below
// adds to: calls taken here (answered, held, passed on later), items changed on their way (dropped, sent later),
// answers changed on their way back.
//
// And Chat's panel itself, where it draws: `chat(page)` the page's own pane's, `paneChat(pane)` any pane's.

/** The routed connections of a page (connection.ts's Routed): the page's own and each agent pane's, one set of takers,
 * changes and replies. */
export type LighthouseRouted = Routed;

/** What the routes take beside the page's own: each agent pane's connection (Chat's panel's: bound to no instance). */
const AGENT_PANES = /\/_lighthouse\/ws\?gatherer=&instance=$/;
/** Chat's backend's view of an agent, as its panel follows it: requests.stream's path. */
const CHAT_WATCH = /^chat\/([^/]+)\/watch$/;
/** Its backend's view, followed as agents.view's {chat} items: their channel and group; its frames as those items, and
 * back. */
const chatWatch = (call: string, args: Args): StreamAs | null => {
  const watch = call === "requests.stream" ? CHAT_WATCH.exec(String(args.path ?? "")) : null;
  if (!watch) return null;
  const group = String(((args.query as Args | undefined) || {}).group ?? "");
  // its frames a view whole, then patches on it (@lighthouse/turns' patch.ts, step 36's 3a): each made the view whole
  // here, so a test sees, and changes, whole views -- and its pane is sent them whole
  let last: Item | null = null;
  return {
    call: "agents.view",
    args: { channel: decodeURIComponent(watch[1]), group },
    item: (item) => {
      const head = item.head && typeof item.head === "object" ? (item.head as Item) : null;
      if (head && "view" in head) last = head.view as Item;
      else if (head && "patch" in head && last) last = patched(last, head.patch as Patch);
      else return null;
      return { chat: last };
    },
    wrap: (item) => ("chat" in item ? { head: { view: item.chat }, data: null } : item),
  };
};
const routes = new WeakMap<Page, Promise<LighthouseRouted>>();

/** The agent panes' connections and the page's own (Lighthouse's shipped pageRouted) routed through the test: once for the
 * page, each helper adding to it. */
export function lighthouseRouted(page: Page): Promise<LighthouseRouted> {
  const had = routes.get(page);
  if (had) return had;
  const made = (async () => {
    const r = await pageRouted(page);
    // a turn's files, Chat's backend's over HTTP (its panel's lighthouse.request): named here the call agents.files
    await page.route(/\/api\/chat\/[^/?]+\/files(?:\?|$)/, async (route) => {
      const u = new URL(route.request().url());
      const q = u.searchParams;
      const args: Args = {
        channel: decodeURIComponent(u.pathname.split("/").slice(-2)[0]),
        group: q.get("group") ?? "",
        ...(q.has("turn") ? { turn: Number(q.get("turn")) } : {}),
        cwd: q.get("cwd") ?? "",
      };
      (r.made["agents.files"] ||= []).push(args);
      const go: CallGo = {
        // passed on: the platform's answer changed on its way back, as a call's (`replies`)
        pass: () =>
          void (async () => {
            if (!r.replies.length) return route.continue();
            const res = await route.fetch();
            const value = r.replies.reduce(
              (v, change) => change("agents.files", args, v, u.href),
              (await res.json()) as unknown,
            );
            await route.fulfill({ response: res, json: value });
          })().catch(() => {}),
        answer: (value) => void route.fulfill({ json: value ?? null }).catch(() => {}),
        refuse: (kind, message) => void route.fulfill({ status: 409, json: { error: kind, message } }).catch(() => {}),
        stream: () => void route.abort().catch(() => {}),
      };
      if (!r.calls.some((take) => take("agents.files", args, go, u.href))) go.pass();
    });
    // the History view's layout, Chat's backend's over HTTP: named here the calls history.outline, search, export,
    // complete -- their args the request's query (numbers as numbers) or its JSON body
    await page.route(/\/api\/history\/(outline|search|export|complete)(?:\?|$)/, async (route) => {
      const u = new URL(route.request().url());
      const call = `history.${u.pathname.split("/").pop()}`;
      const body = route.request().postData();
      const args: Args = body
        ? (JSON.parse(body) as Args)
        : Object.fromEntries(
            [...u.searchParams].map(([k, v]) => [k, k !== "q" && /^-?\d+$/.test(v) ? Number(v) : v] as const),
          );
      (r.made[call] ||= []).push(args);
      const go: CallGo = {
        pass: () =>
          void (async () => {
            if (!r.replies.length) return route.continue();
            const res = await route.fetch();
            const value = r.replies.reduce((v, change) => change(call, args, v, u.href), (await res.json()) as unknown);
            await route.fulfill({ response: res, json: value });
          })().catch(() => {}),
        answer: (value) => void route.fulfill({ json: value ?? null }).catch(() => {}),
        refuse: (kind, message) =>
          void route
            .fulfill({ status: kind === "invalid" ? 400 : kind === "busy" ? 409 : 403, json: { error: kind, message } })
            .catch(() => {}),
        stream: () => void route.abort().catch(() => {}),
      };
      if (!r.calls.some((take) => take(call, args, go, u.href))) go.pass();
    });
    await page.routeWebSocket(AGENT_PANES, (ws) => routeSocket(r, ws, chatWatch));
    return r;
  })();
  routes.set(page, made);
  return made;
}

/** What Chat shows of each actor (agents.view's `chat`: Chat's backend's view) passed through `change` on its way --
 * with the stream's args, which say whose it is ({channel, group}); `again()` sends the latest again, changed as
 * `change` changes it now. */
export async function chatAs(
  page: Page,
  change: (view: Record<string, unknown>, args: Args) => Record<string, unknown>,
) {
  const r = await lighthouseRouted(page);
  r.changes.push((call, args, item) =>
    call === "agents.view" && item.chat && typeof item.chat === "object"
      ? { ...item, chat: change(item.chat as Record<string, unknown>, args) }
      : item,
  );
  return { again: () => againItems(r, "agents.view", "chat") };
}

/** What a function of lighthouseAs's answers returns to pass its call on to the platform after all. */
export const PASS = Symbol("passed on");

/** The page's own connection (/_lighthouse/ws: its `lighthouse`, core/lighthouse/lighthouse.ts) passed through to the server, but each
 * call `answers` names (as the definition does: "agents.interrupt") answered here -- fn(args) -> its value, or PASS:
 * passed on after all; thrown, refused (a Refusal: by its kind) -- and every call's args kept, in order (`made(call)`). */
export async function lighthouseAs(page: Page, answers: Record<string, (args: Args) => unknown>) {
  const r = await lighthouseRouted(page);
  r.calls.push((call, args, go) => {
    if (!(call in answers)) return false;
    let value: unknown;
    try {
      value = answers[call](args);
    } catch (e) {
      go.refuse((e as { kind?: string }).kind || "refused", String((e as Error).message || e));
      return true;
    }
    if (value === PASS) return false;
    go.answer(value);
    return true;
  });
  return { made: (call: string) => r.made[call] || [] };
}

/** Calls the page makes on its own connection (agents.files, ...) held while `held(call, args)` says so: never passed
 * on, never answered -- a load held up, as one whose answer never comes -- or, a number, passed on that many ms later;
 * a promise, once it settles. */
export async function lighthouseHeld(
  page: Page,
  held: (call: string, args: Args) => boolean | number | Promise<unknown>,
) {
  const r = await lighthouseRouted(page);
  r.calls.push((call, args, go) => {
    const hold = held(call, args);
    if (typeof hold === "number") setTimeout(() => go.pass(), hold);
    else if (hold instanceof Promise) void hold.finally(() => go.pass());
    return hold !== false;
  });
  return { made: (call: string) => r.made[call] || [] };
}

/** Each item of a stream of the page's own connection that `dropped(call, item)` says dropped on its way: never sent
 * to the page. */
export async function lighthouseDropped(page: Page, dropped: (call: string, item: Item) => boolean): Promise<void> {
  const r = await lighthouseRouted(page);
  r.changes.push((call, _args, item) => (dropped(call, item) ? null : item));
}

type ListedHome = { gatherers?: { name: string; agents: { channel: string }[] }[] };

/** The page's home as a test makes it (Lighthouse's shipped pageHome: home.watch and home.read on the page's own
 * connection), the platform's changes made into the home held by the page's own applyHomePatch. */
export const pageHomeRouted = (page: Page): Promise<PageHome> =>
  pageHome(page, { patch: (home, changes) => applyHomePatch(home, changes as HomeChange[]) });

/** The page's homes as the server sends them, each passed through `change` -- its changes made into the home, and the
 * home sent whole -- the list's (the Sidebar's) the same, and the actor as Chat's stream lists it (agents.view's
 * `actor`) as `change` makes it in that home; `again()` sends the latest again, changed as `change` changes it now --
 * once the page's follow has had one (`sent()`). */
export async function homeAs(page: Page, change: (home: Record<string, unknown>) => Record<string, unknown>) {
  const h = await pageHomeRouted(page);
  h.change.push(change);
  // the actor and the harnesses as `change` makes them in a home: the latest the platform sent, else one of their own
  const r = await listedAs(page, change, () => h.latest());
  // and the home the list follows (the Sidebar's own home.watch, on its connection: panel-as.ts)
  const side = await panelRouted(page, "sidebar");
  side.change.push(change);
  return {
    again: () => {
      h.again();
      againItems(r, "agents.view", "actor");
      againItems(r, "agents.view", "harnesses");
      side.again();
    },
    sent: () => h.latest() !== undefined,
  };
}

/** A home as a test changes it: JSON, read as it comes. */
type LooseHome = ReturnType<typeof JSON.parse>;
/** The home the page follows and reads (pageHomeRouted) and the list follows (the Sidebar's home.watch, on its own
 * connection: panel-as.ts) passed through `change` -- for a test that changes the home the page opens on. */
export async function homeRouted(page: Page, change: (home: LooseHome) => LooseHome) {
  (await pageHomeRouted(page)).change.push(change);
  (await panelRouted(page, "sidebar")).change.push(change);
}

/** The page's home held still from its first, as a load reads it (each watch's first home alone: a reload reads it
 * anew) -- for a test whose home is as it faked it, never changed by the platform's after. */
export async function homeStill(page: Page): Promise<void> {
  (await pageHomeRouted(page)).still = true;
}

/** What Chat's stream lists of an actor -- agents.view's `actor` (the actor as the home lists it) and `harnesses` (the
 * harnesses' facts, the home's) -- as `change` makes them in a home: `home()`'s (one the page has: the test's), else one
 * of the actor's group and the harnesses alone. For a test that changes the page's home (its /api/home, its stream's:
 * homeAs), so Chat lists the actor as the page does. A home `change` cannot change (it throws): as it came. */
export async function listedAs(
  page: Page,
  change: (home: Record<string, unknown>) => Record<string, unknown>,
  home: () => Record<string, unknown> | undefined = () => undefined,
): Promise<LighthouseRouted> {
  const r = await lighthouseRouted(page);
  let known: { info?: unknown; default?: unknown } = {}; // the harnesses' facts as the platform sent them last
  r.changes.push((call, args, item) => {
    if (call !== "agents.view" || !(item.actor || item.harnesses)) return item;
    const group = String(args.group ?? "");
    const had = home() as (ListedHome & Record<string, unknown>) | undefined;
    const made = structuredClone(had && had.gatherers ? had : { gatherers: [] }) as ListedHome &
      Record<string, unknown>;
    const facts = item.harnesses as { info?: unknown; default?: unknown } | undefined;
    if (facts) known = facts;
    // (a home's harnesses, for a change that reads them: the facts sent, those sent before, or the home's)
    if (facts || !made.harness_info)
      Object.assign(made, {
        harness_info: structuredClone(known.info ?? {}),
        harness_default: known.default ?? "",
      });
    const actor = item.actor as { channel: string } | undefined;
    let g = made.gatherers!.find((x) => x.name === group);
    if (!g) made.gatherers!.push((g = { name: group, agents: [] }));
    if (actor) g.agents = [...g.agents.filter((a) => a.channel !== actor.channel), structuredClone(actor)];
    let now: ListedHome & Record<string, unknown>;
    try {
      now = change(made) as ListedHome & Record<string, unknown>;
    } catch {
      return item; // (a change for another home's groups)
    }
    if (facts) return { ...item, harnesses: { info: now.harness_info, default: now.harness_default } };
    return {
      ...item,
      actor: now.gatherers?.find((x) => x.name === group)?.agents.find((a) => a.channel === actor!.channel) ?? null,
    };
  });
  return r;
}

/** Chat's panel in pane `pane` (a locator of a `.pane`): the frame its view is drawn in (apps/chat). */
export const paneChat = (pane: Locator): FrameLocator => pane.frameLocator("iframe.app-frame");
/** Chat's panel in the page's own pane (#pane-here). */
export const chat = (page: Page): FrameLocator => paneChat(page.locator("#pane-here"));
/** Scroll box `box` (a conversation: Chat's `.fl-talk`) holding still: what it holds, its height and its place the same
 * over two looks 150 ms apart -- its turns measured and laid out (react-virtuoso), what Chat keeps at its end grown in,
 * its box's size told (chat/follow.ts takes a reader's scroll only in a box laid out at the size it was last told). A
 * scroll made before is undone as it settles. */
export async function heldStill(box: Locator): Promise<void> {
  let was = "";
  await expect
    .poll(
      async () => {
        const now = JSON.stringify(await box.evaluate((n) => [n.scrollHeight, n.clientHeight, n.scrollTop]));
        const same = now === was;
        was = now;
        return same;
      },
      { intervals: [150] },
    )
    .toBe(true);
}
/** A minimized pane's card of its whole conversation: a popup of Chat's ("lines"), its own page in a frame over the
 * page (the popup open, not the frame kept ready). */
export const chatCard = (page: Page): Locator =>
  page.locator(".app-popup:not(.waiting)").frameLocator("iframe").locator(".mh-card");
/** The document of Chat's panel in the page's own pane -- its frame, aimed at each actor the page picks, not made anew
 * -- to run a script in. */
export async function chatDocument(page: Page): Promise<Frame> {
  const frame = await (await page.locator("#pane-here iframe.app-frame").elementHandle())?.contentFrame();
  if (!frame) throw new Error("no Chat in the page's own pane");
  return frame;
}
