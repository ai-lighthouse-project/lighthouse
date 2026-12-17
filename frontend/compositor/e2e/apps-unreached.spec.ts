// THE APPS OUT OF THIS BROWSER'S REACH (github issue 1): Lighthouse on another machine, only its page's port forwarded
// here -- every app's own origin (http://127.0.0.1:<its port>) refused, as the browser meets it there, or answered by
// another program that has that port here. The page says so over itself, with the relay's commands for this very page
// (features/apps/reach.tsx), instead of blank panes and nothing said -- an app's origin taken for this Lighthouse's
// only where it says this Lighthouse's word (the platform's WHOSE); the relay itself is served on the page's port, for a
// machine with no Lighthouse; and once the apps answer as this Lighthouse's (the relay started there), the page loads
// again by itself, the notice gone. Some apps out of reach, the rest not: said of those alone, the page not loaded
// again and again meanwhile.
import type { Page, Route } from "@playwright/test";
import { expect, test } from "./test";

/** Every origin of this machine's but the page's own answered by `answer` while `out()` says so (else as it is). */
async function outOfReach(
  page: Page,
  baseURL: string,
  out: () => boolean,
  answer: (route: Route, port: string) => unknown,
) {
  const own = new URL(baseURL).port;
  await page.route(
    (url) => url.hostname === "127.0.0.1" && url.port !== own,
    (route) => (out() ? answer(route, new URL(route.request().url()).port) : route.fallback()),
  );
}

/** The apps' ports, as the relay reads them. */
async function appPorts(page: Page): Promise<string[]> {
  const got = (await (await page.request.get("/_lighthouse/relay/ports")).json()) as { apps: { port: number }[] };
  return got.apps.map((a) => String(a.port));
}

/** The page loaded again by itself once `answer` is called, the notice gone, its panes there. */
async function loadsAgain(page: Page, answer: () => void) {
  const reloaded = page.waitForEvent("framenavigated", (f) => f === page.mainFrame());
  answer();
  await reloaded;
  await expect(page.locator("#pane-here iframe.app-frame")).toHaveCount(1);
  await expect(page.locator(".apps-unreached")).toHaveCount(0);
}

test("the apps out of reach: said with the relay's commands, the relay served, the page loaded again once they answer", async ({
  page,
  baseURL,
}) => {
  let refused = true;
  await outOfReach(
    page,
    baseURL as string,
    () => refused,
    (route) => route.abort("connectionrefused"),
  );
  await page.goto("/");
  const notice = page.locator(".apps-unreached");
  await expect(notice).toBeVisible();
  const origin = await page.evaluate(() => location.origin);
  await expect(notice.locator("strong")).toHaveText("This browser can't reach the apps' panels.");
  await expect(notice.locator("code")).toHaveText([
    `lighthouse relay ${origin}`,
    `curl -s ${origin}/relay.py | python3 - ${origin}`,
  ]);

  const relay = await page.request.get("/relay.py");
  expect(relay.status()).toBe(200);
  expect(relay.headers()["content-type"]).toBe("text/x-python; charset=utf-8");
  expect(await relay.text()).toContain("def main(argv");

  await loadsAgain(page, () => (refused = false));
});

test("an app's port answered here by another program: not taken for this Lighthouse's, said, then loaded once it answers", async ({
  page,
  baseURL,
}) => {
  const [taken] = await appPorts(page);
  const asked: string[] = [];
  let out = true;
  await outOfReach(
    page,
    baseURL as string,
    () => out,
    (route, port) => {
      if (port !== taken) return route.abort("connectionrefused");
      asked.push(new URL(route.request().url()).pathname);
      return route.fulfill({ status: 200, contentType: "text/html", body: "<!doctype html><p>another program</p>" });
    },
  );
  await page.goto("/");
  const notice = page.locator(".apps-unreached");
  await expect(notice).toBeVisible();
  await expect(notice.locator("strong")).toHaveText("This browser can't reach the apps' panels."); // (none counted)
  expect(asked).toContain("/_lighthouse/whose"); // (asked, and its answer not this Lighthouse's)
  await loadsAgain(page, () => (out = false));
});

test("some apps out of reach, the rest not: said of those alone, the page not loaded again till more answer", async ({
  page,
  baseURL,
}) => {
  const ports = await appPorts(page);
  const [gone] = ports;
  let out = true;
  await outOfReach(
    page,
    baseURL as string,
    () => out,
    (route, port) => (port === gone ? route.abort("connectionrefused") : route.fallback()),
  );
  let loads = 0;
  page.on("framenavigated", (f) => void (f === page.mainFrame() && loads++));
  await page.goto("/");
  const notice = page.locator(".apps-unreached");
  await expect(notice.locator("strong")).toHaveText(`This browser can't reach 1 of the ${ports.length} apps' panels.`);
  await expect(notice).toContainText(`(${gone})`);
  await page.waitForTimeout(12_000); // (four asks: none answering more than at first, so no load again)
  expect(loads).toBe(1);
  await loadsAgain(page, () => (out = false));
});
