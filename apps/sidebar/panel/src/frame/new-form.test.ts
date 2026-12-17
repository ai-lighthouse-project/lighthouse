// The list's form for a new actor (starts.ts's newForm, opened by the "+" menu's Agent line where no directory is
// known): what it offers is an actor's start -- a button for each harness, and Cancel. The apps are the "+" menu's own
// lines, each opening its own box; none is offered in the form (an app with its agent drawn there twice, once for each
// harness, its mark at its full size, and started on This Mac whatever machine the line picked).
import { describe, expect, it, vi } from "vitest";
import { harnessInfoOf } from "@lighthouse/ui/home/testing";

// (jsdom has no matchMedia, which the list's hover card asks as its module loads)
vi.hoisted(() => {
  globalThis.matchMedia ??= ((q: string) => ({
    matches: false,
    media: q,
    addEventListener() {},
    removeEventListener() {},
  })) as never;
});
vi.mock("./features", () => ({ lighthouse: { origin: "http://lighthouse.test", system: {} } }));

import { state } from "../page/state";
import { setListPage } from "../list/link";
import { takeApps } from "./apps";
import { newForm } from "./starts";
import { agentItems } from "./agent-line";
import { folderOn, machinePicks } from "./app-machines";
import type { AppManifest } from "../list/types";

describe("the list's form for a new agent", () => {
  it("offers a button for each harness and Cancel, never the apps -- an app with an agent of its own neither", () => {
    setListPage({ page: { state, SNAPSHOT: false, PANE: false } } as never);
    state.home = {
      gatherers: [{ name: "test", agents: [] }],
      harnesses: ["claude", "codex"],
      harness_info: {
        claude: harnessInfoOf({ runs: true, mcp: true, label: "Claude Code" }),
        codex: harnessInfoOf({ runs: true, mcp: true, label: "Codex" }),
      },
      home_dir: "/h",
      cwd: "/h",
    } as unknown as typeof state.home;
    takeApps([
      { name: "browser", label: "Browser", mark: "browser.svg", agent: { offered: true }, opens_with_agent: true },
      { name: "slack", label: "Slack", mark: "slack.svg" },
    ] as unknown as AppManifest[]);
    state.adding = { gatherer: "test", harness: "claude", machine: "gcpt" } as typeof state.adding;
    const form = newForm();
    const buttons = [...form.querySelectorAll("button")].map((b) => b.value || b.textContent);
    // (Browse… beside its directory: this home's folders; each harness's button by what it starts)
    expect(buttons).toEqual(["Browse…", "Cancel", "claude", "codex"]);
    expect(form.querySelector(".app-mark")).toBeNull();
    expect(form.querySelector<HTMLButtonElement>("button.primary")?.value).toBe("claude");
    expect(form.querySelector(".desc")?.textContent).toBe("New agent in test · on gcpt");
    // a start on another Lighthouse of this server: its own folders browsed (listed there, for a start in this group)
    state.adding = { gatherer: "test", harness: "claude", machine: "lighthouse:c2" } as typeof state.adding;
    expect(newForm().querySelector(".browse-btn")).not.toBeNull();
  });

  it("(34b) offers where it runs (this server, its full clients) apart from where its commands run (any), by instance", () => {
    setListPage({ page: { state, SNAPSHOT: false, PANE: false } } as never);
    const at = { reach: [], home: "~/.g", state: "reachable", since: null, why: null, there: "/r" };
    state.home = {
      gatherers: [{ name: "test", agents: [] }],
      machines: [
        { ...at, name: "local", label: "This Mac" },
        { ...at, name: "mac-client", label: "mac-client", dialed: true, client: true },
        { ...at, name: "vm", label: "vm", dialed: true }, // (one lent, 27.3: dialed, but no client)
      ],
    } as unknown as typeof state.home;
    const [line] = agentItems(["claude"]);
    expect(line.picks.machines.map((m) => [m.value, m.label])).toEqual([
      ["local", "This Lighthouse"],
      ["mac-client", "mac-client · a full client"],
    ]);
    // (a full client: what may come of picking it, said under the row)
    expect(line.picks.machines.map((m) => m.note ?? "")).toEqual([
      "",
      "Refused at start if mac-client's window onto this Lighthouse has stopped",
    ]);
    expect(line.picks.commands?.map((m) => m.label)).toEqual([
      "This Lighthouse",
      "mac-client · a full client",
      "vm · a backend-only client", // (one lent, 27.3: its commands alone)
    ]);
    expect(line.picks.machine).toBe("local");
  });

  it("(32.4a) offers an app with a panel only where the platform runs: this server and its full clients", () => {
    setListPage({ page: { state, SNAPSHOT: false, PANE: false } } as never);
    const at = { reach: [], home: "~/.g", state: "reachable", since: null, why: null, there: "/r" };
    state.home = {
      gatherers: [{ name: "test", agents: [] }],
      machines: [
        { ...at, name: "local", label: "This Mac" },
        { ...at, name: "mac-client", label: "mac-client", dialed: true, client: true },
        { ...at, name: "vm", label: "vm" }, // (a backend-only client: reached by the server, its code sent)
      ],
    } as unknown as typeof state.home;
    const browser = { name: "browser", label: "Browser", panel: "http://127.0.0.1:1" } as unknown as AppManifest;
    const executor = { name: "executor", label: "Executor", panel: null } as unknown as AppManifest;
    expect(machinePicks(browser).picks?.machines.map((m) => m.value)).toEqual(["local", "mac-client"]);
    expect(machinePicks(executor).picks?.machines.map((m) => m.value)).toEqual(["local", "mac-client", "vm"]);
    state.home = { ...state.home, machines: [state.home!.machines![0], state.home!.machines![2]] } as typeof state.home;
    expect(machinePicks(browser)).toEqual({}); // (none but this server: nothing to pick)
    expect(machinePicks(executor).picks?.machines.map((m) => m.value)).toEqual(["local", "vm"]);
  });

  it("(32.4c) opens an app that works in a folder on a full client in the folder an agent there would work in", () => {
    const at = { reach: [], home: "~/.g", state: "reachable", since: null, why: null, there: "/r" };
    state.home = {
      gatherers: [{ name: "test", agents: [] }],
      machines: [
        { ...at, name: "local", label: "This Mac" },
        { ...at, name: "mac-client", label: "mac-client", client: true },
        { ...at, name: "vm", label: "vm" },
      ],
    } as unknown as typeof state.home;
    const files = { name: "files", panel: "http://x", capabilities: { docs: true }, instances: "many" } as never;
    const memo = { name: "memo", panel: "http://x", capabilities: {}, instances: "per-folder" } as never;
    const browser = { name: "browser", panel: "http://x", capabilities: {}, instances: "many" } as never;
    expect(folderOn("/work/demo", {}, files)).toBe("/work/demo"); // (here: the home's folder, as before)
    expect(folderOn("/work/demo/", { machine: "mac-client" }, files)).toBe("~/demo");
    expect(folderOn("/work/demo", { machine: "mac-client" }, memo)).toBe("~/demo");
    expect(folderOn("/work/demo", { machine: "mac-client" }, browser)).toBeNull(); // (works in no folder)
    expect(folderOn("/work/demo", { machine: "vm" }, files)).toBe("~");
  });
});
