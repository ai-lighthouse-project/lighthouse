// The app manager (AppsPage.tsx, Dialogs.tsx, store.ts): its sections and search, a row's ⋯ menu, and a dialog that
// asks before it does anything, then says what it did; an app opened from its details; an agent's request answered.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeLighthouse } from "../testing";
import { AppsPage } from "./AppsPage";
import { Dialogs } from "./Dialogs";
import { reload, useCatalog } from "./store";
import type { Catalog } from "./types";

const CATALOG: Catalog = {
  installed: [
    {
      name: "browser",
      label: "Browser",
      version: "1.0",
      description: "a browser you and an agent use together",
      mark: false,
      origin: "home",
      kind: "git",
      source: "https://github.com/ai-lighthouse-project/lighthouse-browser",
      commit: "a92852cd",
      installed_at: null,
      access: "task",
      with_agent: false,
      opens_with_agent: false,
      links_open: "here",
      instances: "many",
      on_task: "join",
      on_task_own: "join",
      on_task_can: ["join", "folder", "no"],
      tools: ["browser_open", "browser_click"],
      tokens: 8900,
      can: [],
      adds: [],
      own_process: false,
      panel: true,
      schedules: [],
      open: { demo: 3, other: 1 },
      data: { path: "/home/u/.lighthouse/apps/browser/data", bytes: 7_340_032, there: true },
      failed: null,
    },
  ],
  available: [
    {
      name: "pager",
      label: "Pager",
      description: "pages you",
      origin: "index",
      kind: "git",
      source: "https://x/pager",
      needs: "",
      default: false,
      state: "",
      error: "",
      data: { path: "/home/u/.lighthouse/apps/pager/data", bytes: 0, there: false },
    },
  ],
  broken: [{ name: "bad", folder: "/home/u/apps/bad", error: "no manifest", origin: "home" }],
  found: { added: [], gone: [], changed: [] },
};

/** The panel's `lighthouse` (a fake), its calls answered as `answers` says (a value, or fn(args) -> it), each kept. */
const answering = (answers: Record<string, unknown>) => fakeLighthouse(answers);

beforeAll(() => {
  // what Radix's menus need of a browser that jsdom lacks
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});
beforeEach(() =>
  useCatalog.setState({ got: null, error: "", note: "", sel: null, q: "", updates: {}, dialog: null, busy: "" }),
);
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function shown() {
  render(
    <>
      <AppsPage />
      <Dialogs />
    </>,
  );
  await act(() => reload());
}

describe("the Apps page", () => {
  it("lists the apps installed, those to install and those that couldn't load; a search narrows them", async () => {
    answering({ "apps.catalog": CATALOG });
    await shown();
    expect([...document.querySelectorAll(".ap-sec span:first-child")].map((n) => n.textContent)).toEqual([
      "Installed",
      "Available to install",
      "Couldn't load",
    ]);
    const browser = document.querySelector<HTMLElement>('.ap-row[data-app="browser"]')!;
    expect(browser.querySelector(".ap-big")!.textContent).toBe("≈8.9k tokens per agent");
    expect(within(browser).getByText("4 open")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search apps"), { target: { value: "click" } }); // a tool's name
    expect(document.querySelectorAll(".ap-row")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Search apps"), { target: { value: "nothing like it" } });
    expect(screen.getByText("No app matches “nothing like it”.")).toBeTruthy();
  });

  it("uninstalls from a row's menu, asked first, its data deleted when ticked, and says so", async () => {
    const fake = answering({ "apps.catalog": CATALOG, "apps.uninstall": { name: "browser", how: "home" } });
    await shown();
    const more = screen.getByRole("button", { name: "More for Browser" });
    await act(async () => fireEvent.keyDown(more, { key: "Enter" }));
    await act(async () => fireEvent.click(screen.getByRole("menuitem", { name: "Uninstall…" })));
    const dialog = screen.getByRole("dialog", { name: "Uninstall Browser?" });
    expect(dialog.textContent).toContain("Its 4 open windows close (demo 3, other 1).");
    fireEvent.click(within(dialog).getByLabelText(/Also delete its data/));
    await act(async () => fireEvent.click(within(dialog).getByRole("button", { name: "Uninstall" })));
    expect(fake.made("apps.uninstall")).toEqual([{ name: "browser", data: true }]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Uninstalled Browser. Its data was deleted.");
    expect(fake.made("apps.catalog").length).toBeGreaterThan(1); // (read again: what the page shows follows the home)
  });

  it("a connected app (step 28): said Connected, not opened from here, forgotten from its menu -- not uninstalled", async () => {
    const memo = {
      ...CATALOG.installed[0],
      name: "memo",
      label: "Memo",
      origin: "connected",
      kind: "",
      source: "",
      commit: "",
      running: false,
      panel: false,
      open: { demo: 1 },
      data: { path: "/home/u/.lighthouse/apps/memo/data", bytes: 0, there: false },
    };
    const fake = answering({
      "apps.catalog": { ...CATALOG, installed: [...CATALOG.installed, memo] },
      "apps.uninstall": { name: "memo", how: "connected" },
    });
    await shown();
    const more = screen.getByRole("button", { name: "More for Memo" });
    await act(async () => fireEvent.keyDown(more, { key: "Enter" }));
    expect(screen.queryByRole("menuitem", { name: "Open" })).toBeNull();
    await act(async () => fireEvent.click(screen.getByRole("menuitem", { name: "Forget…" })));
    const dialog = screen.getByRole("dialog", { name: "Forget Memo?" });
    expect(dialog.textContent).toContain("Lighthouse forgets it. If it runs again later, it connects again.");
    expect(dialog.textContent).toContain("connected to Lighthouse · not running now");
    await act(async () => fireEvent.click(within(dialog).getByRole("button", { name: "Forget" })));
    expect(fake.made("apps.uninstall")).toEqual([{ name: "memo", data: false }]);
    expect(screen.getByRole("status").textContent).toBe(
      "Forgot Memo. Its data is kept in /home/u/.lighthouse/apps/memo/data.",
    );
  });

  it("a connected app with a panel (step 28, C4b): opened from its menu, as an installed app is", async () => {
    const memo = {
      ...CATALOG.installed[0],
      name: "memo",
      label: "Memo",
      origin: "connected",
      running: true,
      panel: true,
    };
    answering({ "apps.catalog": { ...CATALOG, installed: [...CATALOG.installed, memo] } });
    await shown();
    await act(async () => fireEvent.keyDown(screen.getByRole("button", { name: "More for Memo" }), { key: "Enter" }));
    expect(screen.getByRole("menuitem", { name: "Open" })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "Forget…" })).toBeTruthy();
  });

  it("chooses where a link to something in an app opens: kept by the server, the one chosen pressed (29.4)", async () => {
    const fake = answering({
      "apps.catalog": CATALOG,
      "apps.choose": (b: { links: string }) => ({ links: b.links }),
    });
    await shown();
    await act(async () => useCatalog.setState({ sel: "browser" }));
    const side = screen.getByRole("complementary", { name: "Browser's details" });
    const links = within(within(side).getByRole("group", { name: "Where a link to something in Browser opens" }));
    expect(links.getByText("This tab").getAttribute("aria-pressed")).toBe("true");
    expect(within(side).getByText("Over the current tab.")).toBeTruthy();
    await act(async () => fireEvent.click(links.getByText("New window")));
    await act(async () => fireEvent.click(links.getByText("New window"))); // (chosen already: nothing asked)
    expect(fake.made("apps.choose")).toEqual([{ app: "browser", links: "window" }]);
    expect(useCatalog.getState().got!.installed[0].links_open).toBe("window");
    expect(links.getByText("New window").getAttribute("aria-pressed")).toBe("true");
    expect(links.getByText("This tab").getAttribute("aria-pressed")).toBe("false");
  });

  it("keeps an app with scheduled work running in the background, or not: kept by the server", async () => {
    const fake = answering({
      "apps.catalog": {
        ...CATALOG,
        installed: [{ ...CATALOG.installed[0], background: "off", open: {} }, ...CATALOG.installed.slice(1)],
      },
      "apps.choose": (b: { background: boolean }) => ({ background: b.background ? "running" : "off" }),
      "home.read": { gatherers: [{ name: "g", last: 2 }], cwd: "/w" },
      "apps.open": { id: "i1", gatherer: "g" },
      "apps.start": { instance: { id: "i1", gatherer: "g" } },
    });
    await shown();
    const name = CATALOG.installed[0].name;
    await act(async () => useCatalog.setState({ sel: name }));
    const side = screen.getByRole("complementary");
    const when = within(within(side).getByRole("group", { name: /does when none of its windows is open/ }));
    expect(when.getByText("Stops").getAttribute("aria-pressed")).toBe("true");
    await act(async () => fireEvent.click(when.getByText("Keeps running")));
    expect(fake.made("apps.choose")).toEqual([{ app: name, background: true }]);
    expect(useCatalog.getState().got!.installed[0].background).toBe("running");
    expect(when.getByText("Keeps running").getAttribute("aria-pressed")).toBe("true");
    expect(within(side).getByText(/Keeps running in the Dock/)).toBeTruthy();
    // none of its windows open: started in the background now, so its notifications have an instance to come through
    await waitFor(() => expect(useCatalog.getState().note).toBe(""));
    expect(fake.made("apps.open").length + fake.made("apps.start").length).toBe(1);
    expect(fake.made("layout.show")).toEqual([]);
  });

  it("sets an app's own settings in its details: on or off, a choice, a path -- each kept by the server", async () => {
    const settings = [
      {
        name: "loud",
        label: "Loud",
        type: "boolean",
        default: false,
        description: "Rings.",
        choices: [],
        value: false,
      },
      {
        name: "color",
        label: "Colour",
        type: "choice",
        default: "red",
        description: "",
        choices: ["red", "blue"],
        value: "red",
      },
      { name: "where", label: "Folder", type: "path", default: "", description: "", choices: [], value: "" },
    ] as const;
    const catalog = { ...CATALOG, installed: [{ ...CATALOG.installed[0], settings: settings.map((x) => ({ ...x })) }] };
    const kept: Record<string, unknown> = { loud: false, color: "red", where: "" }; // the server's, all of them
    const fake = answering({
      "apps.catalog": catalog,
      "apps.choose": (b: { settings: Record<string, unknown> }) => ({
        settings: Object.assign(kept, b.settings),
      }),
    });
    await shown();
    await act(async () => useCatalog.setState({ sel: "browser" }));
    const side = screen.getByRole("complementary", { name: "Browser's details" });
    expect(within(side).getByText("Settings")).toBeTruthy();
    await act(async () =>
      fireEvent.click(within(within(side).getByRole("group", { name: "Browser: Loud" })).getByText("On")),
    );
    await act(async () =>
      fireEvent.click(within(within(side).getByRole("group", { name: "Browser: Colour" })).getByText("blue")),
    );
    const box = within(side).getByPlaceholderText("A path on this computer");
    fireEvent.change(box, { target: { value: "~/pads" } });
    await act(async () => fireEvent.keyDown(box, { key: "Enter" }));
    expect(fake.made("apps.choose")).toEqual([
      { app: "browser", settings: { loud: true } },
      { app: "browser", settings: { color: "blue" } },
      { app: "browser", settings: { where: "~/pads" } },
    ]);
    const now = useCatalog.getState().got!.installed[0].settings!;
    expect(now.map((x) => x.value)).toEqual([true, "blue", "~/pads"]);
    expect(
      within(within(side).getByRole("group", { name: "Browser: Colour" }))
        .getByText("blue")
        .getAttribute("aria-pressed"),
    ).toBe("true");
  });

  it("says an app a new home installs is installing, then why it failed, and retries it", async () => {
    const news = {
      ...CATALOG.available[0],
      name: "paper_news",
      label: "Paper news",
      source: "https://github.com/ai-lighthouse-project/lighthouse-paper-news",
      default: true,
    };
    let state = { state: "installing", error: "" };
    const fake = answering({
      "apps.catalog": () => ({ ...CATALOG, available: [{ ...news, ...state }] }),
      "apps.retry": { name: "paper_news", state: "waiting" },
    });
    await shown();
    const row = () => document.querySelector<HTMLElement>('.ap-row[data-app="paper_news"]')!;
    expect(within(row()).getByText("installing…")).toBeTruthy();
    expect(within(row()).getByRole("button", { name: "Installing…" }).hasAttribute("disabled")).toBe(true);
    expect(within(row()).getByText("comes with a new home")).toBeTruthy();
    state = {
      state: "failed",
      error: "no access to https://github.com/ai-lighthouse-project/lighthouse-paper-news: private",
    };
    await act(() => reload());
    expect(row().dataset.state).toBe("failed");
    expect(within(row()).getByText(/^no access to/)).toBeTruthy();
    state = { state: "waiting", error: "" };
    await act(async () => fireEvent.click(within(row()).getByRole("button", { name: "Retry" })));
    expect(fake.made("apps.retry")).toEqual([{ name: "paper_news" }]);
    expect(fake.made("apps.install")).toEqual([]);
    expect(within(row()).getByText("waiting")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull(); // (installed as the first run installs it: not asked)
  });

  it("discards an app staged for installing when its dialog is closed", async () => {
    const staged = { ...CATALOG.available[0], id: "s1", origin: "staged", description: "pages you" };
    const fake = answering({ "apps.catalog": CATALOG, "apps.stage": staged });
    await shown();
    fireEvent.click(screen.getByRole("button", { name: "+ Install from a folder or git URL…" }));
    fireEvent.change(screen.getByLabelText("Folder or git URL"), { target: { value: "/work/pager" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Check" })));
    expect(screen.getByRole("dialog", { name: "Install Pager?" })).toBeTruthy();
    await act(async () => fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(fake.made("apps.discard")).toEqual([{ id: "s1" }]);
  });

  it("opens an app from its details where things start, then shows it as a click on its row shows it", async () => {
    const fake = answering({
      "apps.catalog": CATALOG,
      "home.read": {
        gatherers: [
          { name: "old", last: 1 },
          { name: "g", last: 9 },
        ],
        cwd: "/w",
      },
      "apps.open": { id: "i9", app: "browser", gatherer: "g", folder: null, title: "", data: {}, name: "" },
    });
    await shown();
    await act(async () => useCatalog.setState({ sel: "browser" }));
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /^Open/ })));
    expect(fake.made("apps.open")).toEqual([{ app: "browser", group: "g", folder: "/w" }]); // the group at work last
    expect(fake.made("layout.show")).toEqual([{ group: "g", item: "app:i9" }]);
    expect(useCatalog.getState().note).toBe("");
  });

  it("puts an agent's request to the reader as the apps are read, and answers it", async () => {
    const request = {
      id: "r1",
      actor: "c1",
      gatherer: "g",
      who: "Ada (g)",
      op: "install",
      args: { id: "s1" },
      about: { ...CATALOG.available[0], origin: "staged", description: "pages you" },
      state: "waiting",
      said: "",
      at: 1,
    };
    let waiting = [request];
    const fake = answering({
      "apps.catalog": () => ({ ...CATALOG, requests: waiting }),
      "apps.decide": () => {
        waiting = [];
        return { ...request, state: "approved", said: "The user approved." };
      },
    });
    await shown();
    const dialog = screen.getByRole("dialog", { name: "Ada (g) asks to install Pager" });
    await act(async () => fireEvent.click(within(dialog).getByRole("button", { name: "Install" })));
    expect(fake.made("apps.decide")).toEqual([{ id: "r1", approve: true }]);
    expect(screen.queryByRole("dialog")).toBeNull();
    await act(() => reload());
    expect(screen.queryByRole("dialog")).toBeNull(); // (answered: not asked again)
  });
});
