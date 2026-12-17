// What the page answers of the system tier's calls that are the page's own (shell-calls.ts): each of the definition's
// (`where` "panel") answered once -- a stream as one of the page's -- Settings' look among them, but an agent pane's `ui`
// calls (calls.ts's, as a panel's `ui` calls are); checked as
// the platform checks every call (an app of Lighthouse's own, asking the call's capability); answered by the features it is
// of, through the page's core.
import { SYSTEM } from "@lighthouse/protocol";
import { afterEach, describe, expect, it, vi } from "vitest";
import { layout } from "../layout/provide";
import { notify } from "../notify/provide";
import { shell } from "../layout/shell";
import type { AppInfo, AppPane } from "./host";
import { ANSWERS, SYSTEM_UI } from "./calls";
// the features' parts this test stands in for, filled by each test as it needs them (the layout's whole graph not loaded)
vi.mock("../layout/provide", () => ({ layout: {}, home: {} }));
vi.mock("../notify/provide", () => ({ notify: {} }));
vi.mock("../layout/shell", () => ({ shell: {} }));
import { checked, isShell, SHELL, SHELL_STREAMS, shellServed } from "./shell-calls";

const app = (o: { capabilities?: Record<string, unknown>; first_party?: boolean } = {}): AppInfo =>
  ({ name: "side", label: "Side", first_party: true, capabilities: {}, ...o }) as unknown as AppInfo;
const pane = (a: AppInfo): AppPane => ({ app: a, agents: () => [] }) as unknown as AppPane;
const SHELL_CAPS = { home: true, organize: true, layout: true, config: true, manage_apps: true, notifications: true };

describe("the page's answers to the system tier's calls of the page's", () => {
  it("answer each of the definition's once, a stream as a stream, Settings' look among them", () => {
    for (const [name, c] of Object.entries(SYSTEM)) {
      if (c.where !== "panel") continue;
      if (name.startsWith("ui.")) {
        // an agent pane's (Chat's: the agent slot's), as any panel's `ui` calls are answered (calls.ts), not here
        expect([isShell(name), SYSTEM_UI.includes(name)], name).toEqual([false, true]);
        continue;
      }
      expect(isShell(name), name).toBe(true);
      expect([name in SHELL, name in SHELL_STREAMS].filter(Boolean), name).toHaveLength(1);
      expect(name in SHELL_STREAMS, name).toBe(c.stream);
      expect(name in ANSWERS, name).toBe(false); // (no `ui` call's)
    }
    for (const name of Object.keys({ ...SHELL, ...SHELL_STREAMS })) expect(SYSTEM[name]?.where, name).toBe("panel");
  });

  it("the page's look as Settings picks it: set by the page's own look, to an app asking config alone", () => {
    const picked: unknown[] = [];
    Object.assign(shell, { look: (a: unknown) => (picked.push(a), { theme: "light", avatars: "acting" }) });
    const settings = pane(app({ name: "settings", capabilities: { config: true, manage_apps: true } } as never));
    expect(shellServed(app({ capabilities: { config: true } }))).toEqual(["config.look"]);
    checked(settings, "config.look", { theme: "light" });
    expect(SHELL["config.look"](settings, { theme: "light" })).toEqual({ theme: "light", avatars: "acting" });
    expect(picked).toEqual([{ theme: "light" }]);
    expect(() => checked(settings, "config.look", { theme: 1 })).toThrow(/theme is string/);
    expect(() => checked(pane(app({ capabilities: { layout: true } })), "config.look", {})).toThrow(
      /capabilities.config/,
    );
  });

  it("serve them to an app of Lighthouse's own asking each one's capability alone, checked as the platform checks", () => {
    expect(shellServed(app({ capabilities: { layout: true } })).sort()).toEqual([
      "layout.close",
      "layout.dock_action",
      "layout.follow",
      "layout.new_tab",
      "layout.panel_menu",
      "layout.set_draft",
      "layout.set_start",
      "layout.show",
      "layout.watch",
    ]);
    expect(shellServed(app({ capabilities: SHELL_CAPS, first_party: false }))).toEqual([]);
    const side = pane(app({ capabilities: { layout: true } }));
    checked(side, "layout.show", { group: "g", item: "c1", keys: { alt: true } });
    expect(() => checked(side, "notify.say", { text: "x" })).toThrow(/capabilities.notifications/);
    expect(() => checked(side, "layout.show", { group: "g" })).toThrow(/item is required/);
    const notOurs = pane(app({ capabilities: SHELL_CAPS, first_party: false }));
    expect(() => checked(notOurs, "layout.show", { group: "g", item: "c1" })).toThrow(/comes with Lighthouse/);
  });

  it("show and close an item as its row's click and × do, a note said, a notification opened", async () => {
    const shown: unknown[] = [];
    Object.assign(layout, {
      showItem: async (...a: unknown[]) => void shown.push(["show", ...a]),
      closeItem: async (...a: unknown[]) => void shown.push(["close", ...a]),
      paneNote: (t: string) => void shown.push(["note", t]),
    });
    Object.assign(notify, { openNotice: async (...a: unknown[]) => void shown.push(["open", ...a]) });
    const p = pane(app({ capabilities: SHELL_CAPS }));
    await SHELL["layout.show"](p, { group: "g", item: "app:i9", keys: { meta: true } });
    await SHELL["layout.show"](p, { group: "g", item: "c1", view: "terminal" });
    await SHELL["layout.close"](p, { group: "g", item: "t3" });
    await SHELL["notify.say"](p, { text: "Not moved" });
    await SHELL["notify.open"](p, { group: "g", id: "i9", which: "n1" });
    expect(shown).toEqual([
      ["show", "g", "app:i9", { meta: true }, null],
      ["show", "g", "c1", {}, "terminal"],
      ["close", "g", "t3"],
      ["note", "Not moved"],
      ["open", "g", "i9", "n1"],
    ]);
  });

  it("open an app's panel's menu at a point of the asking frame, in the page's coordinates", () => {
    const asked: unknown[] = [];
    Object.assign(layout, { panelMenu: (...a: unknown[]) => (asked.push(a), true) });
    const frame = { getBoundingClientRect: () => ({ left: 40, top: 100 }) };
    const p = { ...pane(app({ capabilities: { layout: true } })), frame } as unknown as AppPane;
    checked(p, "layout.panel_menu", { group: "g", item: "app:i9", x: 12, y: 30 });
    expect(() => checked(p, "layout.panel_menu", { group: "g", item: "app:i9" })).toThrow(/x is required/);
    expect(SHELL["layout.panel_menu"](p, { group: "g", item: "app:i9", x: 12, y: 30 })).toBe(true);
    expect(asked).toEqual([["g", "app:i9", 52, 130]]);
  });

  it("follow what a change of groups made elsewhere took, as the list follows its own (Groups')", async () => {
    const followed: unknown[] = [];
    Object.assign(layout, { follow: async (f: unknown) => void followed.push(f) });
    const p = pane(app({ capabilities: SHELL_CAPS }));
    checked(p, "layout.follow", { group: "demo", to: "lab", actors: ["c1"], open: [5] });
    await SHELL["layout.follow"](p, {
      group: "demo",
      to: "lab",
      actors: ["c1"],
      apps: ["n1"],
      joined: { n1: "n2" },
      open: [5, 60],
    });
    await SHELL["layout.follow"](p, {}); // (a group made: the home read again alone)
    expect(followed).toEqual([
      { group: "demo", to: "lab", actors: ["c1"], apps: ["n1"], joined: { n1: "n2" }, open: [5, 60] },
      { group: undefined, to: undefined, actors: undefined, apps: undefined, joined: undefined, open: undefined },
    ]);
  });

  it("show what a new tab's page opens in its tab, an agent's box in focus, and keep what is typed as its draft", async () => {
    const did: unknown[] = [];
    Object.assign(layout, {
      showItem: async (...a: unknown[]) => void did.push(["show", ...a]),
      filling: async (run: () => Promise<unknown>) => {
        did.push("filling");
        const got = await run();
        did.push("filled");
        return got;
      },
      setNewTabDraft: (t: string) => void did.push(["draft", t]),
      focusBox: () => void did.push("box"),
    });
    const launcher = pane({ ...app({ capabilities: SHELL_CAPS }), slot: "new_tab" } as AppInfo);
    await SHELL["layout.show"](launcher, { group: "g", item: "c1", view: "files" });
    await SHELL["layout.show"](launcher, { group: "g", item: "app:i9" });
    SHELL["layout.set_draft"](launcher, { text: "half a thought" });
    await SHELL["layout.show"](pane(app({ capabilities: SHELL_CAPS })), { group: "g", item: "c2" }); // (another's)
    expect(did).toEqual([
      "filling",
      ["show", "g", "c1", {}, "files"],
      "filled",
      "box", // (an actor started: its box given the keyboard)
      "filling",
      ["show", "g", "app:i9", {}, null],
      "filled",
      ["draft", "half a thought"],
      ["show", "g", "c2", {}, null],
    ]);
  });

  it("(step 34) open a Lighthouse page this machine serves: through the desktop app, else a loopback page in a tab", async () => {
    const p = pane(app({ capabilities: { manage_apps: true } }));
    const opened: unknown[] = [];
    const open = vi.spyOn(window, "open").mockImplementation((...a: unknown[]) => (opened.push(a), null));
    try {
      // in a browser: a page on 127.0.0.1 alone, in a new tab; the desktop app's window asked for, said
      expect(
        await SHELL["layout.open_lighthouse"](p, { folder: "/g", where: "browser", url: "http://127.0.0.1:4300" }),
      ).toEqual({ opened: true });
      expect(opened).toEqual([["http://127.0.0.1:4300", "_blank", "noopener"]]);
      for (const url of ["http://10.0.0.5:4200", "https://example.com", "javascript:alert(1)", ""])
        expect(await SHELL["layout.open_lighthouse"](p, { folder: "/g", where: "browser", url }), url).toEqual({
          opened: false,
          why: "not a Lighthouse page this machine serves",
        });
      expect(
        (await SHELL["layout.open_lighthouse"](p, {
          folder: "/g",
          where: "desktop",
          url: "http://127.0.0.1:4300",
        })) as {
          opened: boolean;
        },
      ).toMatchObject({ opened: false });
      expect(opened).toHaveLength(1);
      // in the desktop app: the folder handed to it (it reads the address there), nothing opened by the page
      const asked: unknown[] = [];
      (window as unknown as { agApp: unknown }).agApp = {
        openLighthouse: async (f: string, w: string) => (asked.push([f, w]), { opened: true }),
      };
      expect(await SHELL["layout.open_lighthouse"](p, { folder: "/g", where: "desktop", url: "http://x" })).toEqual({
        opened: true,
      });
      expect(asked).toEqual([["/g", "desktop"]]);
      expect(opened).toHaveLength(1);
    } finally {
      delete (window as unknown as { agApp?: unknown }).agApp;
      open.mockRestore();
    }
  });

  it("keep where this browser starts things next, for every start box of the page: a folder, and a group picked", () => {
    const kept: unknown[] = [];
    Object.assign(layout, { setStart: (p: unknown) => void kept.push(p) });
    const launcher = pane({ ...app({ capabilities: SHELL_CAPS }), slot: "new_tab" } as AppInfo);
    checked(launcher, "layout.set_start", { place: { folder: 7 }, harness: "codex" });
    SHELL["layout.set_start"](launcher, { place: { folder: 7 }, harness: "codex" });
    SHELL["layout.set_start"](launcher, { place: { folder: null, group: "self:" } });
    SHELL["layout.set_start"](launcher, { place: { g: "demo", folder: 3 } }); // (one kept before step 35: its folder)
    SHELL["layout.set_start"](launcher, { harness: "claude" });
    expect(kept).toEqual([
      { place: { folder: 7 }, harness: "codex" },
      { place: { folder: null, group: "self:" }, harness: undefined },
      { place: { folder: 3 }, harness: undefined },
      { place: undefined, harness: "claude" },
    ]);
    expect(() => SHELL["layout.set_start"](launcher, { place: { folder: "x" } })).toThrow(/place: \{folder, group\?\}/);
    expect(() => checked(launcher, "layout.set_start", { harness: 1 })).toThrow(/harness is string/);
  });

  it("tell the Launcher its new tab first, then each time it changes, and stop when it lets go", () => {
    let now = { tab: "t1", draft: "", focus: 1, selected: null, desktop: false, start: { place: null, harness: null } };
    const fns: (() => void)[] = [];
    const stopped = vi.fn();
    Object.assign(layout, {
      newTab: () => now,
      onNewTab: (fn: () => void) => (fns.push(fn), stopped),
      onShown: (fn: () => void) => (fns.push(fn), stopped),
    });
    const items: unknown[] = [];
    const stop = SHELL_STREAMS["layout.new_tab"](
      pane(app()),
      {},
      (v) => items.push(v),
      () => {},
    );
    fns.forEach((fn) => fn()); // (nothing changed: nothing told)
    now = { ...now, focus: 2 };
    fns[0]();
    expect(items).toEqual([{ ...now, focus: 1 }, now]);
    stop();
    expect(stopped).toHaveBeenCalledTimes(2);
  });

  it("tell what the page shows first, then each time it changes, and stop when the panel lets go", () => {
    let now = { tabs: [], shown: [], front: true };
    let told: (() => void) | null = null;
    const stopped = vi.fn();
    Object.assign(layout, {
      shown: () => now,
      onShown: (fn: () => void) => {
        told = fn;
        return stopped;
      },
    });
    const items: unknown[] = [];
    const stop = SHELL_STREAMS["layout.watch"](
      pane(app()),
      {},
      (v) => items.push(v),
      () => {},
    );
    expect(items).toEqual([{ tabs: [], shown: [], front: true }]);
    told!(); // (nothing changed: nothing told)
    now = { ...now, front: false };
    told!();
    expect(items).toEqual([
      { tabs: [], shown: [], front: true },
      { tabs: [], shown: [], front: false },
    ]);
    stop();
    expect(stopped).toHaveBeenCalled();
  });

  afterEach(() => vi.unstubAllGlobals());

  it("say whether the computer may be notified, and notify it only so, a click told", async () => {
    vi.stubGlobal("Notification", undefined);
    delete (window as unknown as Record<string, unknown>).Notification;
    expect(await SHELL["notify.leave"](pane(app()), {})).toBe("none");
    expect(() =>
      SHELL_STREAMS["notify.system"](
        pane(app()),
        { title: "t" },
        () => {},
        () => {},
      ),
    ).toThrow(/no notif/);
    const made: { title: string; onclick?: () => void; onclose?: () => void; close: () => void }[] = [];
    class Fake {
      static permission = "denied";
      onclick?: () => void;
      onclose?: () => void;
      constructor(readonly title: string) {
        made.push(this as never);
      }
      close() {
        this.onclose?.();
      }
    }
    vi.stubGlobal("Notification", Fake);
    expect(await SHELL["notify.leave"](pane(app()), {})).toBe("denied");
    expect(() =>
      SHELL_STREAMS["notify.system"](
        pane(app()),
        { title: "t" },
        () => {},
        () => {},
      ),
    ).toThrow(/not let the platform notify/);
    Fake.permission = "granted";
    const items: unknown[] = [];
    let ended = false;
    const stop = SHELL_STREAMS["notify.system"](
      pane(app()),
      { title: "Done", text: "c1 finished" },
      (v) => items.push(v),
      () => (ended = true),
    );
    made[0].onclick!();
    expect((made[0] as { title: string }).title).toBe("Done");
    expect(items).toEqual([{ event: "clicked" }]);
    stop();
    expect(ended).toBe(true);
  });
});
