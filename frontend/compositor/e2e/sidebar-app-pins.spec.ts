import { appPane } from "./app-home";
import { GATHERER, open } from "./home";
import { menuItem, startable } from "./sidebar-starts-kit";
import { panelRouted } from "./panel-as";
import { side, sidebarAs, sideBox } from "./sidebar";
import { expect, galaxiaRouted, homeStill, oneProcess, PASS, test } from "./test";

oneProcess();

test("the expanded dock centers larger apps and wraps its add button", async ({ page, request }) => {
  for (const app of ["notepad", "scribe", "shelf"]) {
    const opened = await request.post("/api/apps/open", { data: { app, gatherer: GATHERER } });
    expect(opened.ok()).toBe(true);
  }
  await open(page);

  const sidebar = side(page);
  const apps = sidebar.getByRole("group", { name: "Apps", exact: true });
  const heading = apps.getByRole("heading", { name: "Apps", exact: true });
  const fold = apps.getByRole("button", { name: "Fold the list" });
  const hide = page.getByRole("button", { name: "Hide the list", exact: true });
  for (const control of [fold, hide]) {
    const label = (await heading.boundingBox())!;
    const button = (await control.boundingBox())!;
    expect(Math.abs(label.y + label.height / 2 - (button.y + button.height / 2))).toBeLessThan(1);
    expect(button.x).toBeGreaterThan(label.x);
  }

  await expect(apps.getByRole("button", { name: "Pin apps", exact: true })).toHaveCount(0);
  const dock = apps.getByRole("group", { name: "App Dock", exact: true });
  const marks = dock.locator(".dock-app");
  const add = dock.getByRole("button", { name: "New app" });
  await expect(marks).toHaveCount(3);
  await expect(marks.first().locator("img, svg").first()).toHaveCSS("width", /^(24|30)px$/);
  await expect(marks.first()).toHaveCSS("width", "44px");

  const first = (await marks.first().boundingBox())!;
  const last = (await marks.last().boundingBox())!;
  const plus = (await add.boundingBox())!;
  const strip = (await dock.boundingBox())!;
  expect(plus.y).toBe(last.y);
  expect(plus.x).toBeGreaterThan(last.x);
  expect(Math.abs(first.x - strip.x - (strip.x + strip.width - (plus.x + plus.width)))).toBeLessThan(1);

  await page.evaluate(() => document.documentElement.style.setProperty("--side-w", "200px"));
  await expect
    .poll(async () => {
      const last = (await marks.last().boundingBox())!;
      const plus = (await add.boundingBox())!;
      return plus.y - last.y;
    })
    .toBeGreaterThan(0);
  const wrapped = (await add.boundingBox())!;
  const narrow = (await dock.boundingBox())!;
  expect(Math.abs(wrapped.x + wrapped.width / 2 - (narrow.x + narrow.width / 2))).toBeLessThan(1);
  await add.click();
  await expect(menuItem(page, "Notepad")).toBeVisible();
});

test("an open app joins the dock, stays after closing and reload, and launches from the folded rail", async ({
  page,
  request,
}) => {
  const current = await request.post("/api/apps/open", {
    data: { app: "notepad", gatherer: GATHERER, folder: "/w/pinned-notepad" },
  });
  expect(current.ok()).toBe(true);
  const { id } = (await current.json()) as { id: string };
  const routed = await sidebarAs(page, { answers: { "apps.open": () => PASS } });
  const opens = () => routed.calls.filter((call) => call.call === "apps.open");
  await open(page);

  const sidebar = side(page);
  const pin = sidebar.getByRole("group", { name: "App Dock", exact: true }).getByRole("button", {
    name: "Open Notepad",
    exact: true,
  });
  const pane = appPane(page, "notepad");
  const shownInstance = async () => new URL((await pane.locator("iframe").getAttribute("src"))!).searchParams;
  await expect(pin).toHaveAttribute("data-open", "true");

  await pin.click();
  await expect(pane).toBeVisible();
  expect((await shownInstance()).get("instance")).toBe(id);
  expect(opens()).toHaveLength(0);

  await pane.locator(".app-x").click();
  await expect(pane).toHaveCount(0);
  await expect(pin).toBeVisible();
  await expect(pin).not.toHaveAttribute("data-open", "true");
  await page.reload();
  await expect(pin).toBeVisible();

  await sidebar.locator("#agents .lb-fold").click();
  await expect(sidebar.locator("#rail .dock-app")).toBeVisible();
  await homeStill(page); // The compositor must show the new instance before its home watcher hears about the group.
  await pin.click();
  await expect(pane).toBeVisible();
  const created = await shownInstance();
  expect(created.get("instance")).toBeTruthy();
  expect(created.get("instance")).not.toBe(id);
  expect(opens()).toHaveLength(1);
  await expect(pin).toHaveAttribute("data-open", "true");

  await sidebar.locator("#list-btns .lb-fold").click();
  await pin.click({ button: "right" });
  await menuItem(page, "Remove from Dock").click();
  await expect(pin).toBeVisible();
  await expect(pane).toBeVisible();
  await pane.locator(".app-x").click();
  await expect(pane).toHaveCount(0);
  await expect(pin).toHaveCount(0);
});

test("one dock icon lists and opens either app instance", async ({ page, request }) => {
  const opened = await Promise.all(
    ["first", "second"].map(async (name) => {
      const response = await request.post("/api/apps/open", {
        data: { app: "notepad", gatherer: GATHERER, folder: "/w/" + name },
      });
      expect(response.ok()).toBe(true);
      const { id } = (await response.json()) as { id: string };
      const renamed = await request.post("/api/apps/rename", { data: { gatherer: GATHERER, instance: id, name } });
      expect(renamed.ok()).toBe(true);
      return id;
    }),
  );
  await open(page);
  const notepad = side(page).getByRole("button", { name: "Open Notepad", exact: true });
  await expect(notepad).toHaveCount(1);
  const pane = appPane(page, "notepad");
  await notepad.click({ button: "right" });
  await expect(menuItem(page, "first")).toBeVisible();
  await menuItem(page, "second").click();
  await expect(pane.locator("iframe")).toHaveAttribute("src", new RegExp("instance=" + opened[1]));
  await notepad.click({ button: "right" });
  await menuItem(page, "first").click();
  await expect(pane.filter({ visible: true }).locator("iframe")).toHaveAttribute(
    "src",
    new RegExp("instance=" + opened[0]),
  );
});

test("an app pinned from its Dock menu stays after close and reopens its usual setup", async ({ page, request }) => {
  const opened = await request.post("/api/apps/open", {
    data: { app: "scribe", gatherer: GATHERER, folder: "/w/pinned-scribe" },
  });
  expect(opened.ok()).toBe(true);
  const { id } = (await opened.json()) as { id: string };
  const routed = await sidebarAs(page, {
    home: startable("/work/demo", ["claude"], (home) => {
      home.merged = true;
    }),
    answers: { "apps.open": () => PASS, "apps.start": () => PASS },
  });
  await open(page);
  const scribe = side(page).getByRole("button", { name: "Open Scribe", exact: true });
  await expect(scribe).toHaveAttribute("data-open", "true");
  await scribe.click({ button: "right" });
  await menuItem(page, "Remove from Dock").click();
  await scribe.click({ button: "right" });
  await menuItem(page, "Pin to Dock").click();

  const closed = await request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: id } });
  expect(closed.ok()).toBe(true);
  await expect(scribe).not.toHaveAttribute("data-open", "true");
  await page.reload();
  await expect(scribe).toBeVisible();
  await scribe.click();
  await expect(sideBox(page).locator(".head")).toContainText("New Scribe");
  expect(routed.calls.filter((call) => call.call === "apps.open" || call.call === "apps.start")).toEqual([]);
});

test("an app kept running when closed goes to the background as its last window closes, and its Dock menu stops it", async ({
  page,
  request,
}) => {
  const opened = await request.post("/api/apps/open", {
    data: { app: "notepad", gatherer: GATHERER, folder: "/w/kept-notepad" },
  });
  expect(opened.ok()).toBe(true);
  const { id } = (await opened.json()) as { id: string };
  // (no test app has schedules: Notepad listed as one the reader keeps running, to the page and to the Sidebar)
  const state = { background: "running" };
  const kept = (value: unknown) => {
    const got = value as { apps?: { name: string }[] };
    return { ...got, apps: (got.apps || []).map((a) => (a.name === "notepad" ? { ...a, ...state } : a)) };
  };
  (await galaxiaRouted(page)).replies.push((call, _args, value) => (call === "apps.list" ? kept(value) : value));
  const routed = await panelRouted(page, "sidebar");
  routed.replies.push((call, _args, value) => (call === "apps.list" ? kept(value) : value));
  routed.answers["apps.background"] = (args) => {
    state.background = args.run ? "running" : "stopped";
    return { background: state.background };
  };
  await open(page);

  const dock = side(page).getByRole("group", { name: "App Dock", exact: true });
  const notepad = dock.getByRole("button", { name: "Open Notepad", exact: true });
  const pane = appPane(page, "notepad");
  await notepad.click();
  await expect(pane).toBeVisible();
  await expect(notepad).toHaveAttribute("data-open", "true");
  await expect(notepad).not.toHaveAttribute("data-background", "true");

  // its last window closed: its panel goes, its instance stays open -- in the background
  await pane.locator(".app-x").click();
  await expect(pane).toHaveCount(0);
  await expect(notepad).toHaveAttribute("data-background", "true");
  await expect(notepad).not.toHaveAttribute("data-open", "true");
  await expect(notepad).toHaveAttribute("title", /^Notepad · Running in the background/);
  const still = await request.get("/api/apps?gatherer=" + GATHERER);
  expect(((await still.json()) as { instances: { id: string }[] }).instances.map((i) => i.id)).toContain(id);

  // clicked again, the same instance is shown
  await notepad.click();
  await expect(pane.locator("iframe")).toHaveAttribute("src", new RegExp("instance=" + id));
  await pane.locator(".app-x").click();
  await expect(notepad).toHaveAttribute("data-background", "true");

  await notepad.click({ button: "right" });
  await expect(menuItem(page, "Start Background")).toHaveCount(0);
  await menuItem(page, "Stop Background").click();
  await expect
    .poll(() => routed.calls.filter((c) => c.call === "apps.background").map((c) => c.args))
    .toEqual([{ app: "notepad", run: false }]);
});
