// Notepad's own browser tests: its panel, on its own origin, talking to Lighthouse over the panel kit -- a note the user adds
// stored and shown, one an agent's tool adds told to the panel, a file its backend writes served by the platform, the
// keyboard asked for. Lighthouse's helpers (./lighthouse: test with its checks, the test home and its actors) are linked in by
// playwright.config.ts.
import type { FrameLocator, Locator, Page } from "@playwright/test";
import {
  appFrame,
  appOrigin,
  expect,
  holdCalls,
  Refusal,
  test,
} from "./lighthouse/test";
import { CLAUDE, GATHERER, openActor } from "./lighthouse/home";
import {
  openAppsMenu,
  sidebar,
  sidebarHomeAs,
  sidebarPopupPage,
} from "./lighthouse/sidebar";

async function openNotepadActor(page: Page): Promise<void> {
  await sidebarHomeAs(page, (home) => ({ ...home, start_group: GATHERER }));
  await openActor(page, CLAUDE);
}

async function openNotepad(
  page: Page,
): Promise<{ pane: Locator; panel: FrameLocator; instance: string }> {
  await openAppsMenu(page);
  await sidebarPopupPage(page)
    .locator(".row-menu[role=menu]")
    .getByText("Notepad", { exact: true })
    .click();
  const pane = page.locator("#top-row > .app-pane[data-app=notepad]");
  await expect(pane).toHaveCount(1);
  const panel = pane.frameLocator("iframe");
  await expect(panel.locator("body[data-ready='1']")).toHaveCount(1);
  const src = (await pane.locator("iframe").getAttribute("src")) || "";
  return {
    pane,
    panel,
    instance: new URL(src).searchParams.get("instance") || "",
  };
}

test("its panel opens on its own origin, and a note added there is kept and shown", async ({
  page,
  request,
}) => {
  await openNotepadActor(page);
  const { pane, panel, instance } = await openNotepad(page);
  expect(await pane.locator("iframe").getAttribute("src")).toMatch(
    new RegExp(`^${appOrigin("notepad")}/\\?`),
  );
  await panel.locator("#text").fill("buy milk");
  await panel.locator("#add button").click();
  await expect(panel.locator("#notes li", { hasText: "buy milk" })).toHaveCount(
    1,
  );
  const q = `app=notepad&gatherer=${GATHERER}&instance=${instance}&types=notepad.added`;
  type Events = { events: { payload: { text: string } }[] };
  const kept = async () =>
    ((await (await request.get(`/api/apps/events?${q}`)).json()) as Events)
      .events;
  await expect
    .poll(async () => (await kept()).map((e) => e.payload.text))
    .toContain("buy milk");
});

test("a note an agent's tool adds reaches the panel, and its backend's word", async ({
  page,
  request,
}) => {
  await openNotepadActor(page);
  const { panel, instance } = await openNotepad(page);
  const r = await request.post("/api/apps/call", {
    data: {
      app: "notepad",
      gatherer: GATHERER,
      instance,
      tool: "add",
      args: { text: "from a tool" },
    },
  });
  expect(r.ok()).toBe(true);
  await expect(panel.locator("#said")).toHaveText("kept: from a tool");
  await expect(
    panel.locator("#notes li", { hasText: "from a tool" }),
  ).toHaveCount(1);
});

test("its notes exported: a file its backend writes, served by the platform in ranges", async ({
  page,
}) => {
  await openNotepadActor(page);
  const { panel } = await openNotepad(page);
  await panel.locator("#text").fill("call Maya");
  await panel.locator("#add button").click();
  await expect(
    panel.locator("#notes li", { hasText: "call Maya" }),
  ).toHaveCount(1);
  const got = await appFrame(page, "notepad")!.evaluate(async () => {
    const href = (
      document.getElementById("export") as HTMLAnchorElement
    ).href.replace("dl=1", "dl=");
    const whole = await fetch(href);
    const part = await fetch(href, { headers: { Range: "bytes=0-1" } });
    return {
      status: whole.status,
      text: await whole.text(),
      type: whole.headers.get("content-type"),
      partial: part.status,
      start: await part.text(),
    };
  });
  expect(got.status).toBe(200);
  expect(got.text).toContain("- call Maya\n");
  expect(got.type).toMatch(/^text\/markdown/);
  expect([got.partial, got.start]).toEqual([206, "- "]);
});

test("the keyboard asked for by its script: the page gives the panel's frame the keys", async ({
  page,
}) => {
  await openNotepadActor(page);
  const { pane, panel } = await openNotepad(page);
  await sidebar(page)
    .locator("#agents")
    .click({ position: { x: 5, y: 5 } }); // the keys the page's, not the panel's
  expect(
    await pane.locator("iframe").evaluate((f) => document.activeElement === f),
  ).toBe(false);
  // asked by its own code, with no click of the user's in it (a panel made anew putting its cursor back): Firefox
  // keeps a frame's script from taking the keys from the page, so the panel asks the page (ui.request_focus)
  await appFrame(page, "notepad")!.evaluate(async () => {
    await (
      window as unknown as {
        notes: { ui: { requestFocus: () => Promise<void> } };
      }
    ).notes.ui.requestFocus();
    document.getElementById("text")!.focus();
  });
  await expect(panel.locator("#text")).toBeFocused();
  expect(
    await pane.locator("iframe").evaluate((f) => document.activeElement === f),
  ).toBe(true);
  await page.keyboard.type("typed");
  await expect(panel.locator("#text")).toHaveValue("typed");
});

type Panel = {
  request: (p: string, b?: unknown, o?: object) => Promise<unknown>;
  stream: (
    p: string,
    q?: object,
  ) => AsyncIterable<{
    head: Record<string, unknown>;
    data: Uint8Array | null;
  }>;
  has: (n: string) => boolean;
  settings: { get: () => Promise<Record<string, unknown>> };
  agents: { send: (c: string, t: string) => Promise<unknown> };
};

test("its backend asked by lighthouse.request and lighthouse.stream, its refusals by kind, what it serves by has", async ({
  page,
}) => {
  await openNotepadActor(page);
  await openNotepad(page);
  const got = await appFrame(page, "notepad")!.evaluate(async () => {
    const g = (window as unknown as { notes: Panel }).notes;
    const count = await g.request("count");
    const refused = await g
      .request("remind", { after: "soon" })
      .catch((e: { kind: string; status: number }) => [e.kind, e.status]);
    const frames: [unknown, number[] | null][] = [];
    for await (const f of g.stream("frames", { n: 2 }))
      frames.push([f.head, f.data ? [...f.data] : null]);
    return {
      count,
      refused,
      frames,
      has: [
        g.has("agents.send"),
        g.has("ui.request_focus"),
        g.has("ui.native_place"),
        g.has("nothing.such"),
      ],
    };
  });
  expect(got.count).toEqual({ notes: expect.any(Number), panels: 1 }); // its own panel, open (panels.on_open)
  expect(got.refused).toEqual(["invalid", 400]);
  expect(got.frames).toEqual([
    [{ n: 0 }, [0]],
    [{ n: 1 }, [0, 1]],
    [{ done: true }, null],
  ]);
  expect(got.has).toEqual([true, true, false, false]); // no native page outside the desktop app
});

test("its settings, set on the Apps page, reach its open panel", async ({
  page,
  request,
}) => {
  await openNotepadActor(page);
  const { panel } = await openNotepad(page);
  await expect(panel.locator("#remind")).toHaveText("Remind me in 5 s");
  const set = await request.post("/api/apps/settings", {
    data: { app: "notepad", settings: { remind_after: "30" } },
  });
  expect(set.ok()).toBe(true);
  await expect(panel.locator("#remind")).toHaveText("Remind me in 30 s"); // lighthouse.settings.onChange
  const back = await request.post("/api/apps/settings", {
    data: { app: "notepad", settings: { remind_after: "5" } },
  });
  expect(back.ok()).toBe(true);
  await expect(panel.locator("#remind")).toHaveText("Remind me in 5 s");
});

test("a call its panel makes held by the test: answered, or refused as busy", async ({
  page,
}) => {
  const held = await holdCalls(page, {
    "agents.send": (args) => {
      if (args.text === "later")
        throw new Refusal("busy", "its terminal is busy");
      return { channel: args.channel };
    },
  });
  await openNotepadActor(page);
  await openNotepad(page);
  const got = await appFrame(page, "notepad")!.evaluate(async () => {
    const g = (window as unknown as { notes: Panel }).notes;
    const one = await g.agents.send("c1", "hello");
    const two = await g.agents
      .send("c1", "later")
      .catch((e: { kind: string; message: string }) => [e.kind, e.message]);
    return { one, two };
  });
  expect(got).toEqual({
    one: { channel: "c1" },
    two: ["busy", "its terminal is busy"],
  });
  expect(held.map((c) => c.args.text)).toEqual(["hello", "later"]);
});
