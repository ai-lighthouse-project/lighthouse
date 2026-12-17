// What the page reads of the platform, and how: its home followed on its own connection (/_lighthouse/ws: home.watch, the
// one connection the page holds), the apps on it too (apps.list), no route of its own read for either (/api/home,
// /api/stream, /api/ws, /api/apps) -- so it holds none of the six connections a browser keeps open to the platform, and
// a second tab gets its requests answered.
import { expect, test } from "./test";
import { CLAUDE, openActor } from "./home";

/** Whether a request from the page is answered within `ms`, or held back in the browser. */
const answered = (ms: number) =>
  Promise.race([
    fetch("/api/home", { cache: "no-store" }).then((r) => (r.ok ? "answered" : `failed ${r.status}`)),
    new Promise((ok) => setTimeout(() => ok("held"), ms)),
  ]);

test("the page follows its home and lists the apps on its own connection, and reads no route of its own for them", async ({
  page,
  baseURL,
}) => {
  const routes: string[] = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.origin === new URL(baseURL!).origin && /^\/api\/(home|stream|ws|apps)$/.test(u.pathname))
      routes.push(u.pathname + u.search);
  });
  const sockets: string[] = [];
  const asked: string[] = [];
  page.on("websocket", (ws) => {
    const u = new URL(ws.url());
    sockets.push(u.pathname + u.search);
    if (u.pathname === "/_lighthouse/ws" && !u.search)
      ws.on("framesent", (f) => {
        const m = typeof f.payload === "string" ? (JSON.parse(f.payload) as { id?: number; call?: string }) : null;
        if (m?.call) asked.push(`${m.id} ${m.call}`);
      });
  });
  await openActor(page, CLAUDE);
  await expect(page.locator("#about-btn")).toHaveAttribute("title", /^Settings · Live/); // (its state, said on the logo)
  expect(asked.some((a) => a.endsWith(" home.watch"))).toBe(true);
  expect(asked.some((a) => a.endsWith(" apps.list"))).toBe(true); // (the apps found)
  expect(sockets.filter((s) => s === "/_lighthouse/ws")).toHaveLength(1); // one connection of its own
  expect(sockets).not.toContain("/api/ws");
  expect(routes).toEqual([]);
});

test("a second tab gets its requests answered while the first stays open", async ({ page, context }) => {
  await openActor(page, CLAUDE);
  const second = await context.newPage();
  await openActor(second, CLAUDE);
  await expect(second.locator("#about-btn")).toHaveAttribute("title", /^Settings · Live/);
  expect(
    await second.evaluate(
      (fn) => (new Function(`return (${fn})`)() as (ms: number) => Promise<string>)(5000),
      answered.toString(),
    ),
  ).toBe("answered");
  await second.close();
});
