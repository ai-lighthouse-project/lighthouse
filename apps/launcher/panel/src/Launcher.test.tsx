// The Launcher's page (Launcher.tsx, actions.ts, where.ts) on a fake Lighthouse (@lighthouse/kit/testing's FakeLighthouse: the
// Launcher's own manifest, first party): drawn from the home it follows and the new tab the page tells it; Enter starts
// an actor where its line says -- filed, shown in the tab, sent what was typed -- or says why not; an app opened in the
// tab, or started with its agent; where the next new tab starts.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { failure } from "@lighthouse/protocol";
import { useLauncher } from "./store";
import {
  NEW,
  actor,
  box,
  chip,
  enter,
  fake,
  home,
  homeIs,
  order,
  setPick,
  startLauncher,
  stopLauncher,
  tab,
} from "./Launcher.testing";

describe("a new tab's page", () => {
  it("draws its tab's draft and where things start: the list's top in the selected agent's group, its directory, the first harness", async () => {
    homeIs(home());
    tab({ draft: "half a thought" });
    await act(async () => {}); // (the apps read)
    expect(box().value).toBe("half a thought");
    expect([chip("in"), chip("group"), chip("where"), chip("on")]).toEqual([
      "Top of the list",
      "demo",
      "~/demo",
      "Claude Code",
    ]);
    expect([...document.querySelectorAll(".nt-app")].map((b) => b.textContent)).toEqual([
      "Browser",
      "DocWriter",
      "Notepad",
      "Apps…",
    ]); // (none of Lighthouse's own)
    fireEvent.change(box(), { target: { value: "half a thought, more" } });
    expect(fake.made("layout.set_draft").pop()).toEqual({
      text: "half a thought, more",
    }); // kept with the tab
    tab({ draft: "half a thought, more" }); // (the page's word of it, as it keeps it)
    tab({ tab: "t2", draft: "" }); // another new tab: its own draft, nothing chosen
    expect(box().value).toBe("");
    fireEvent.change(box(), { target: { value: "q" } }); // typed as a tab comes in sight, before the page's word of it:
    tab({ tab: "t3", draft: "" }); // kept, that tab's draft
    expect(box().value).toBe("q");
    expect(fake.made("layout.set_draft").pop()).toEqual({ text: "q" });
  });

  it("starts an agent on Enter where its line says: filed in its folder, sent what was typed, shown in this tab", async () => {
    homeIs(home());
    tab();
    act(() => useLauncher.setState({ place: { folder: 7 }, harness: "codex" })); // (picked from its chips)
    expect([chip("in"), chip("group")]).toEqual(["fixes", "demo"]); // (fixes': demo)
    fireEvent.change(box(), { target: { value: " Look at the parser " } });
    await enter();
    expect(order()).toEqual([
      "layout.set_draft",
      "agents.create",
      "layout.set_start",
      "tree.move",
      "layout.show",
      "agents.send",
    ]);
    expect(fake.made("agents.create")).toEqual([
      { group: "demo", cwd: "~/demo", harness: "codex", initial_folder: "folder:7" },
    ]);
    expect(fake.made("tree.move")).toEqual([{ to: "folder:7", items: [NEW], group: "demo" }]);
    expect(fake.made("layout.show")).toEqual([
      { group: "demo", item: NEW, view: "files", tab: "t1", session: { session_id: NEW, gatherer: "demo" } },
    ]);
    expect(fake.made("agents.send")).toEqual([
      { channel: NEW, text: "Look at the parser", group: "demo", fullscreen: true },
    ]);
    expect(box().value).toBe("");
    // the next new tab: where it started -- this browser's start pick, the page's -- on the home's default harness
    expect(fake.made("layout.set_start")).toEqual([{ place: { folder: 7 } }]);
    act(() => useLauncher.setState({ place: null, harness: null }));
    tab({ tab: "t2" });
    expect([chip("in"), chip("on")]).toEqual(["fixes", "Claude Code"]);
    // a start made since elsewhere (an agent, another browser): this browser's pick kept as it is
    const side = { ...home().gatherers[1] };
    side.agents = [
      ...side.agents,
      actor("z", "/h/side", 1, {
        session: { harness: "claude", created_at: "2031-01-01T00:00:00Z" },
      }),
    ];
    homeIs(home({ gatherers: [home().gatherers[0], side] }));
    tab({ tab: "t3" });
    expect([chip("in"), chip("on")]).toEqual(["fixes", "Claude Code"]);
    // the place picked gone (its group): where the home started something last; a harness kept from before not read
    tab({ tab: "t4", start: { place: { folder: null, group: "gone" }, harness: "codex" } });
    expect([chip("in"), chip("group"), chip("on")]).toEqual(["Top of the list", "side", "Claude Code"]);
    // the home's default harness Codex (Settings -> General's [start] harness, step 25): a new tab starts on it
    homeIs(home({ gatherers: [home().gatherers[0], side], start_harness: "codex" }));
    tab({ tab: "t5", start: { place: null, harness: null } });
    expect([chip("group"), chip("on")]).toEqual(["side", "Codex"]);
  });

  it("starts at the list's top where the selected agent's group is not one offered here (another Lighthouse keeps it): its Group and Where there", async () => {
    const h = home();
    for (const g of h.gatherers) for (const a of g.agents) delete (a as { session?: unknown }).session; // (no start)
    homeIs(h);
    tab({ selected: { group: "elsewhere", channel: "x" } });
    await act(async () => {});
    // (the top's group none of the home's: the latest active one's, as ever)
    expect([chip("in"), chip("group"), chip("where")]).toEqual(["Top of the list", "side", "~/side"]);
    expect((document.querySelector('.nt-chip[data-pop="nt:where"]') as HTMLButtonElement).disabled).toBe(false);
  });

  it("draws its choices as a chat app's composer: marks that keep their names, and a send button that starts as Enter", async () => {
    homeIs(home());
    tab();
    const go = screen.getByRole("button", { name: "Start a new agent" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true); // (nothing typed)
    // each choice named for what it is and its value, though attach, In and Group are drawn as their marks alone; a
    // tip's words, drawn on hover, no part of its name
    expect(screen.getByRole("button", { name: "Attach image" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^In\s?Top of the list$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Context Group\s?demo$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Where\s?~\/demo$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^On\s?Claude Code/ })).toBeTruthy();
    fireEvent.change(box(), { target: { value: " Look at the parser " } });
    expect(go.disabled).toBe(false);
    await act(async () => void fireEvent.click(go));
    expect(fake.made("agents.create")).toEqual([{ group: "demo", cwd: "~/demo", harness: "claude" }]);
    expect(fake.made("agents.send")).toEqual([
      { channel: NEW, text: "Look at the parser", group: "demo", fullscreen: true },
    ]);
    expect(box().value).toBe("");
    expect(go.disabled).toBe(true);
  });

  it("keeps a place picked from its chip as this browser's pick; one an earlier Launcher kept moved to the page once", async () => {
    homeIs(home());
    tab();
    await act(() => new Promise((r) => setTimeout(r, 5))); // (its box given the keyboard as the tab came: before)
    fireEvent.keyDown(document.querySelector('.nt-chip[data-pop="nt:in"]')!, { key: "Enter" });
    const fixes = (await screen.findAllByRole("menuitem")).find((m) => m.textContent?.startsWith("fixes"))!;
    fireEvent.click(fixes);
    expect(fake.made("layout.set_start")).toEqual([{ place: { folder: 7 } }]);
    // kept in its own storage by an earlier Launcher: moved into the page's pick where the page keeps none, then dropped
    stopLauncher();
    localStorage.setItem(
      "launcher-start",
      JSON.stringify({ place: { value: { g: "demo", folder: 7 }, after: 3 }, harness: "codex" }),
    );
    startLauncher();
    tab({ tab: "t2", start: { place: null, harness: null } });
    expect(fake.made("layout.set_start").pop()).toEqual({ place: { g: "demo", folder: 7 } }); // (its harness not)
    expect(localStorage.getItem("launcher-start")).toBeNull();
    expect([chip("in"), chip("group"), chip("on")]).toEqual(["fixes", "demo", "Claude Code"]); // (read as step 35's)
  });

  it("says why nothing started, keeping what was typed: refused, no harness, no group", async () => {
    homeIs(home());
    tab();
    fake.answers["agents.create"] = () => {
      throw failure("invalid", "no directory ~/demo");
    };
    fireEvent.change(box(), { target: { value: "try" } });
    await enter();
    expect(document.querySelector(".nt-err")!.textContent).toBe("Not started: no directory ~/demo");
    expect(box().value).toBe("try");
    expect(fake.made("layout.show")).toEqual([]);
    homeIs(home({ harnesses: [] }));
    await enter();
    expect(document.querySelector(".nt-err")!.textContent).toMatch(/^None of .* is set up/);
    expect(document.querySelector(".nt-none")!.textContent).toBe("No harness here");
    homeIs(home({ gatherers: [] }));
    await enter();
    expect(document.querySelector(".nt-err")!.textContent).toBe("Make a group first in Manage groups.");
  });

  it("shows the agent started whatever comes of its first message: refused, said over the page once it is shown", async () => {
    homeIs(home());
    tab();
    fake.answers["agents.send"] = () => {
      throw failure("refused", "its message box can't take it now");
    };
    fireEvent.change(box(), { target: { value: "Look at the parser" } });
    await enter();
    expect(order().slice(-3)).toEqual(["agents.send", "layout.show", "notify.say"]);
    expect(fake.made("layout.show")).toEqual([
      { group: "demo", item: NEW, view: "files", tab: "t1", session: { session_id: NEW, gatherer: "demo" } },
    ]);
    expect(fake.made("notify.say")).toEqual([{ text: "Not sent: its message box can't take it now" }]);
    expect(box().value).toBe("");
    expect(document.querySelector(".nt-busy")).toBeNull();
  });

  it("opens the new chat while its first send is still pending", async () => {
    homeIs(home());
    tab();
    let sent: (v: unknown) => void = () => {};
    fake.answers["agents.send"] = () => new Promise((r) => (sent = r));
    fireEvent.change(box(), { target: { value: "Look at the parser" } });
    await enter();
    expect(fake.made("agents.send")).toHaveLength(1);
    expect(fake.made("layout.show")).toEqual([
      { group: "demo", item: NEW, view: "files", tab: "t1", session: { session_id: NEW, gatherer: "demo" } },
    ]);
    expect(document.querySelector(".nt-busy")).toBeNull();
    await act(async () => sent({ channel: NEW, queued: true, terminal: false }));
    expect(fake.made("notify.say")).toEqual([]);
  });

  it("takes a directory from its box -- typed, or one its group's agents work in, a click away -- and starts there", async () => {
    const demo = { name: "demo", last: 5, agents: [actor("a", "/h/demo", 5), actor("b", "/h/demo/sub", 2)] };
    homeIs(home({ gatherers: [demo, home().gatherers[1]] }));
    tab();
    await act(() => new Promise((r) => setTimeout(r, 5))); // (its box given the keyboard as the tab came: before)
    fireEvent.click(document.querySelector('.nt-chip[data-pop="nt:where"]')!);
    const dialog = await screen.findByRole("dialog", { name: "Where it works" });
    const input = screen.getByRole("textbox", { name: "Working directory" }) as HTMLInputElement;
    expect(input.value).toBe("~/demo");
    expect([...dialog.querySelectorAll(".folders button")].map((b) => b.getAttribute("title"))).toEqual([
      "~/demo",
      "~/demo/sub",
    ]);
    fireEvent.change(input, { target: { value: " " } });
    fireEvent.click(screen.getByRole("button", { name: "Use" }));
    expect(dialog.querySelector(".err")!.textContent).toBe("Which directory?"); // nothing typed: asked
    fireEvent.click(dialog.querySelector(".folders button[title='~/demo/sub']")!);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(chip("where")).toBe("~/demo/sub");
    expect(screen.queryByRole("dialog", { name: "Where it works" })).toBeNull();
    fireEvent.change(box(), { target: { value: "here" } });
    await enter();
    expect(fake.made("agents.create")).toEqual([{ group: "demo", cwd: "~/demo/sub", harness: "claude" }]);
  });

  it("browses this machine's folders from its Where box: a click goes into one, putting it in the box", async () => {
    const disk: Record<string, string[]> = { "/h/demo": ["api", "web"], "/h/demo/web": [] };
    fake.answers["docs.listing"] = (a: Record<string, unknown>) => ({
      dir: a.dir,
      entries: (disk[String(a.dir)] ?? []).map((name) => ({ name, dir: true })),
    });
    homeIs(home());
    tab();
    await act(() => new Promise((r) => setTimeout(r, 5)));
    fireEvent.click(document.querySelector('.nt-chip[data-pop="nt:where"]')!);
    const dialog = await screen.findByRole("dialog", { name: "Where it works" });
    const input = screen.getByRole("textbox", { name: "Working directory" }) as HTMLInputElement;
    fireEvent.click(screen.getByRole("button", { name: "Browse…" }));
    const browse = await screen.findByRole("group", { name: "Browse folders" });
    await screen.findByText("web");
    expect(browse.querySelector(".b-at")!.textContent).toBe("~/demo");
    expect(fake.made("docs.listing")).toEqual([{ dir: "/h/demo", root: "/" }]);
    fireEvent.click(screen.getByText("web"));
    await screen.findByText("No folders in it");
    expect(input.value).toBe("~/demo/web");
    fireEvent.click(screen.getByRole("button", { name: "Use" }));
    expect(chip("where")).toBe("~/demo/web");
    expect(dialog.isConnected).toBe(false);
  });

  it("keeps the directory it suggests while its place stays -- its group's agents working on move it not -- anew for another place, a new tab", async () => {
    const demo = (latest: string) => ({
      name: "demo",
      last: 5,
      agents: [actor("a", "/h/demo", latest === "a" ? 9 : 5), actor("b", "/h/demo/sub", latest === "b" ? 9 : 5)],
    });
    const homeWith = (latest: string) => home({ gatherers: [demo(latest), home().gatherers[1]] });
    homeIs(homeWith("a"));
    tab();
    expect(chip("where")).toBe("~/demo");
    fireEvent.change(box(), { target: { value: "typing" } });
    homeIs(homeWith("b")); // b at work: the group's latest active actor now
    fireEvent.change(box(), { target: { value: "typing on" } });
    expect(chip("where")).toBe("~/demo"); // as it was suggested
    await enter();
    expect(fake.made("agents.create")).toEqual([{ group: "demo", cwd: "~/demo", harness: "claude" }]);
    tab({ tab: "t2" }); // a new tab: the place's directory as it is now
    expect(chip("where")).toBe("~/demo/sub");
    homeIs(homeWith("a"));
    expect(chip("where")).toBe("~/demo/sub");
    act(() => useLauncher.setState({ place: { folder: null, group: "side" }, cwd: null })); // (another place)
    expect(chip("where")).toBe("~/side");
    act(() => useLauncher.setState({ place: { folder: null, group: "demo" }, cwd: null }));
    expect(chip("where")).toBe("~/demo"); // another place, then this one again: taken anew
  });

  it("starts one on its own, on the home's one database: filed in no folder", async () => {
    homeIs(home({ merged: true }));
    tab();
    act(() => useLauncher.setState({ group: "self:" })); // (picked under Context Group)
    expect([chip("in"), chip("group")]).toEqual(["Top of the list", "On its own"]);
    expect((document.querySelector(".nt-app") as HTMLButtonElement).disabled).toBe(true); // apps open in a group
    fireEvent.change(box(), { target: { value: "Something of its own" } });
    await enter();
    // (run under the selected actor's group, in the directory of the latest active actor of any)
    expect(fake.made("agents.create")).toEqual([{ group: "demo", cwd: "~/side", harness: "claude", alone: true }]);
    expect(fake.made("tree.move")).toEqual([]);
    expect(fake.made("layout.show")).toEqual([
      {
        group: `self:${NEW}`,
        item: NEW,
        view: "files",
        tab: "t1",
        session: { session_id: NEW, gatherer: `self:${NEW}` },
      },
    ]);
  });

  it("opens an app in this tab, a new one filed in its folder; one with an agent of its own started with it", async () => {
    homeIs(home());
    tab();
    await act(async () => {});
    act(() => useLauncher.setState({ place: { folder: 7 } }));
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Notepad" })));
    expect(fake.made("apps.open")).toEqual([{ app: "notepad", group: "demo", folder: "~/demo" }]);
    expect(fake.made("tree.move")).toEqual([{ to: "folder:7", items: ["app:i9"], group: "demo" }]);
    expect(fake.made("layout.show")).toEqual([{ group: "demo", item: "app:i9" }]);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "DocWriter" })));
    expect(fake.made("apps.start")).toEqual([{ app: "docwriter", group: "demo", cwd: "~/demo", harness: "claude" }]);
    expect(fake.made("layout.show").slice(1)).toEqual([
      { group: "demo", item: "s8", view: "files" },
      { group: "demo", item: "app:i8" },
    ]);
    fake.answers["apps.open"] = () => {
      throw failure("refused", "not here");
    };
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Notepad" })));
    expect(document.querySelector(".nt-err")!.textContent).toBe("Notepad: not here");
    fireEvent.click(screen.getByRole("button", { name: "Apps…" }));
    expect(fake.made("ui.link")).toEqual([{ href: "ag://settings/apps" }]);
  });

  it("starts agents and apps on the selected same-server client, in the folder picked there", async () => {
    const machine = "lighthouse:peer";
    homeIs(
      home({
        this_instance: { id: "me", name: "First Lighthouse", machine: "mac" },
        launch_instances: [
          { id: "peer", name: "Second Lighthouse", machine: "vm", up: true },
          { id: "down", name: "Offline client", machine: "elsewhere", up: false },
        ],
      }),
    );
    tab();
    await act(() => new Promise((r) => setTimeout(r, 5))); // (its box given the keyboard as the tab came: before)
    expect(chip("where")).toBe("~/demo"); // (this client's own folder: no machine said)
    expect(screen.getByRole("button", { name: /^Where\s?~\/demo$/ })).toBeTruthy();
    fireEvent.click(document.querySelector('.nt-chip[data-pop="nt:where"]')!);
    const dialog = await screen.findByRole("dialog", { name: "Where it works" });
    const pick = within(dialog).getByRole("combobox", { name: "Machine" }) as HTMLSelectElement;
    // this client first, by its alias and machine as any other; one not running offered, said so, not to be picked
    expect([...pick.options].map((o) => [o.text, o.disabled])).toEqual([
      ["First Lighthouse · mac", false],
      ["Second Lighthouse · vm", false],
      ["Offline client · elsewhere · not running", true],
    ]);
    fireEvent.change(pick, { target: { value: machine } });
    const input = within(dialog).getByRole("textbox", { name: "Working directory" }) as HTMLInputElement;
    expect(input.value).toBe("~"); // (its folders are not this one's: from its home)
    expect(dialog.querySelector(".folders")).toBeNull(); // (nor the folders this one's agents work in)
    fireEvent.change(input, { target: { value: "~/work/api" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(chip("where")).toBe("Second Lighthouse · vm · ~/work/api");
    expect(dialog.isConnected).toBe(false);

    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Notepad" })));
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browser" })));
    fireEvent.change(box(), { target: { value: "Look at this project" } });
    await enter();

    expect(fake.made("apps.open")).toEqual([{ app: "notepad", group: "demo", machine, folder: "~/work/api" }]);
    expect(fake.made("apps.start")).toEqual([
      { app: "browser", group: "demo", machine, harness: "claude", cwd: "~/work/api" },
    ]);
    expect(fake.made("agents.create")).toEqual([{ group: "demo", machine, cwd: "~/work/api", harness: "claude" }]);
  });

  it("browses the folders of the machine picked under Where: another Lighthouse's for the start's group, a commands machine's, this one's", async () => {
    const disk: Record<string, string[]> = { "/h/demo": ["api"], "/home/u": ["proj", "srv"], "/home/u/proj": [] };
    fake.answers["docs.listing"] = (a: Record<string, unknown>) => ({
      dir: a.dir,
      entries: (disk[String(a.dir)] ?? []).map((name) => ({ name, dir: true })),
    });
    fake.answers["machines.listing"] = (a: Record<string, unknown>) => {
      const dir = a.dir === "~" ? "/home/u" : String(a.dir);
      return { dir, home: "/home/u", folders: disk[dir] ?? [], more: false };
    };
    homeIs(
      home({
        machines: [{ name: "vm1", state: "reachable", used: true }],
        launch_instances: [{ id: "peer", name: "Second Lighthouse", machine: "vm", up: true }],
      }),
    );
    tab();
    await act(() => new Promise((r) => setTimeout(r, 5)));
    fireEvent.click(document.querySelector('.nt-chip[data-pop="nt:where"]')!);
    const dialog = await screen.findByRole("dialog", { name: "Where it works" });
    const pick = within(dialog).getByRole("combobox", { name: "Machine" });
    const input = within(dialog).getByRole("textbox", { name: "Working directory" }) as HTMLInputElement;
    const browse = async () => {
      fireEvent.click(within(dialog).getByRole("button", { name: "Browse…" }));
      return within(dialog).findByRole("group", { name: "Browse folders" });
    };

    fireEvent.change(pick, { target: { value: "lighthouse:peer" } });
    await browse();
    await within(dialog).findByText("proj");
    expect(fake.made("machines.listing")).toEqual([{ name: "lighthouse:peer", dir: "~", group: "demo" }]);
    fireEvent.click(within(dialog).getByText("proj"));
    await within(dialog).findByText("No folders in it");
    expect(input.value).toBe("/home/u/proj");

    fireEvent.change(pick, { target: { value: "vm1" } }); // (its own folder: from its home, the peer's kept for it)
    expect(input.value).toBe("~");
    await browse();
    await within(dialog).findByText("srv");
    expect(fake.made("machines.listing").at(-1)).toEqual({ name: "vm1", dir: "~" }); // (no group: not a launch)

    fireEvent.change(pick, { target: { value: "lighthouse:peer" } });
    expect(input.value).toBe("/home/u/proj");
    fireEvent.change(pick, { target: { value: "local" } });
    expect(input.value).toBe("~/demo");
    await browse();
    await within(dialog).findByText("api");
    expect(fake.made("docs.listing")).toEqual([{ dir: "/h/demo", root: "/" }]);
  });

  it("(1.28) runs a SSH or backend machine's commands there: the agent starts here, in its own folder, its commands in the folder picked there", async () => {
    fake.answers["apps.list"] = { apps: [{ name: "notepad", label: "Notepad" }] };
    homeIs(home({ machines: [{ name: "vm1", state: "reachable", used: true }] }));
    tab();
    await act(() => new Promise((r) => setTimeout(r, 5)));
    fireEvent.click(document.querySelector('.nt-chip[data-pop="nt:where"]')!);
    const dialog = await screen.findByRole("dialog", { name: "Where it works" });
    fireEvent.change(within(dialog).getByRole("combobox", { name: "Machine" }), { target: { value: "vm1" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Use" }));
    expect(chip("where")).toBe("vm1 · commands · ~"); // the folder there, from its home
    // no app opens on a commands machine: its folder is not one of this Lighthouse
    expect(screen.getByRole("button", { name: "Notepad" }).hasAttribute("disabled")).toBe(true);
    fireEvent.change(box(), { target: { value: "Check the build" } });
    await enter();
    expect(fake.made("agents.create")).toEqual([
      expect.objectContaining({ group: "demo", harness: "claude", commands_on: "vm1", commands_folder: "~" }),
    ]);
    const made = fake.made("agents.create")[0] as { cwd: string; machine?: string };
    expect(made.cwd).not.toBe("~"); // the agent's own folder here, never the remote one
    expect(made.machine).toBeUndefined(); // (it runs here; only its commands are there)
  });

  it("opens Files with the chosen backend-only machine and its directory", async () => {
    fake.answers["apps.list"] = { apps: [{ name: "files", label: "Files" }] };
    homeIs(
      home({
        machines: [
          { name: "vm1", state: "reachable" },
          { name: "vm2", state: "reachable", used: false },
        ],
      }),
    );
    tab();
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "Files" }));
    const offered = [...screen.getByRole("combobox", { name: "Machine" }).querySelectorAll("option")].map(
      (o) => o.value,
    );
    expect(offered).toEqual(["local", "vm1", "vm2"]); // (vm2: connected, not used as a client -- its files all the same)
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "vm1" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Folder" }), { target: { value: "/srv/project" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Open Files" })));
    expect(fake.made("apps.open")).toEqual([{ app: "files", group: "demo", folder: "/srv/project", machine: "vm1" }]);
  });

  it("(44.8) leaves an app's own agent in App agents unless a folder is picked on this tab for this launch", async () => {
    homeIs(home());
    setPick({ place: { folder: 7 }, harness: null }); // a place remembered from an earlier start, none picked now
    tab();
    await act(async () => {});
    expect(chip("in")).toBe("fixes"); // (its line says where plain agents start: unchanged)
    const docWriter = () => act(async () => void fireEvent.click(screen.getByRole("button", { name: "DocWriter" })));
    await docWriter();
    expect(fake.made("apps.start")).toEqual([{ app: "docwriter", group: "demo", cwd: "~/demo", harness: "claude" }]);
    expect(fake.made("tree.move")).toEqual([]); // left where the platform filed it
    act(() => useLauncher.setState({ place: { folder: 7 } })); // picked under In now
    await docWriter();
    expect(fake.made("tree.move")).toEqual([{ to: "folder:7", items: ["s8"], group: "demo" }]);
  });

  it("lets the platform file Browser and pick its directory unless the user set one", async () => {
    homeIs(home());
    tab();
    await act(async () => {});
    act(() => useLauncher.setState({ place: { folder: 7 } }));
    const openBrowser = () => act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browser" })));
    await openBrowser();
    act(() => useLauncher.setState({ cwd: "~/browser-work" }));
    await openBrowser();

    expect(fake.made("apps.start")).toEqual([
      { app: "browser", group: "demo", harness: "claude" },
      { app: "browser", group: "demo", harness: "claude", cwd: "~/browser-work" },
    ]);
    expect(fake.made("tree.move")).toEqual([]);
  });

  it("reads launch settings independently and refreshes them when a new tab opens", async () => {
    await act(async () => {});
    const before = fake.made("home.launch_options").length;
    await act(async () => tab({ tab: "second" }));
    expect(fake.made("home.launch_options")).toHaveLength(before + 1);
    expect(fake.made("home.watch")).toEqual([]);
  });
});
