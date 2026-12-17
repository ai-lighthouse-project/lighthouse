import { listFrom } from "@lighthouse/ui/home/list";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { FakeLighthouse } from "@lighthouse/kit/testing";
import type { PanelLighthouse } from "./lighthouse";
import { Launcher } from "./Launcher";
import { start } from "./start";
import { NO_TAB, useLauncher } from "./store";

const CAPABILITIES = {
  home: true,
  organize: true,
  chat: true,
  layout: true,
  notifications: true,
  docs: true,
};
export const NEW = "a1012e00-0000-4000-8000-0000000000e1";

export const actor = (channel: string, cwd: string, last: number, more: Record<string, unknown> = {}) => ({
  channel,
  cwd,
  last,
  status: "idle",
  ...more,
});
/** A home: groups demo and side, the list's folder "fixes" (what starts in it: demo's), both harnesses running, Claude
 * Code's mark none. */
export function home(over: Record<string, unknown> = {}) {
  return {
    gatherers: [
      { name: "demo", last: 5, agents: [actor("a", "/h/demo", 5)] },
      { name: "side", last: 9, agents: [actor("c", "/h/side", 9)] },
    ],
    ...listFrom({ tree: { folders: [{ id: 7, parent: null, name: "fixes", group: "demo" }], filed: {} } }),
    merged: false,
    cwd: "/h",
    home_dir: "/h",
    harnesses: ["claude", "codex"],
    harness_info: {
      claude: { runs: true, mcp: true, label: "Claude Code" },
      codex: { runs: true, mcp: true, label: "Codex" },
    },
    instances: {},
    ...over,
  };
}
const APPS = {
  apps: [
    { name: "notepad", label: "Notepad", description: "notes" },
    {
      name: "docwriter",
      label: "DocWriter",
      agent: { offered: true },
      opens_with_agent: true,
    },
    { name: "browser", label: "Browser", agent: { offered: true }, opens_with_agent: true },
    { name: "chat", label: "Chat", first_party: true },
  ],
};

export let fake: FakeLighthouse;
let stop: () => void;
/** This browser's start pick, as the page keeps it (layout.set_start) and gives it (layout.new_tab's `start`). */
let pick: { place: unknown; harness: unknown };
export function setPick(value: typeof pick): void {
  pick = value;
}
export const order = () =>
  fake.calls.map((c) => c.call).filter((c) => !["home.launch_options", "layout.new_tab", "apps.list"].includes(c));
export const box = () =>
  screen.getByRole("textbox", {
    name: "Message a new agent",
  }) as HTMLTextAreaElement;
export const chip = (which: string) => document.querySelector(`.nt-chip[data-pop="nt:${which}"] .val`)?.textContent;
export const tab = (over: Record<string, unknown> = {}) =>
  act(() =>
    fake.push("layout.new_tab", {
      tab: "t1",
      draft: "",
      focus: 1,
      selected: { group: "demo", channel: "a" },
      desktop: false,
      start: pick,
      ...over,
    }),
  );
export const homeIs = (h: Record<string, unknown>) =>
  act(() => useLauncher.setState({ home: h as unknown as ReturnType<typeof useLauncher.getState>["home"] }));
export const enter = () => act(async () => void fireEvent.keyDown(box(), { key: "Enter" }));

export function startLauncher(): void {
  stop = start(fake.lighthouse as unknown as PanelLighthouse);
}

export function stopLauncher(): void {
  stop();
}

beforeEach(() => {
  localStorage.clear();
  pick = { place: null, harness: null };
  useLauncher.setState({
    home: null,
    apps: [],
    tab: NO_TAB,
    text: "",
    place: null,
    cwd: null,
    harness: null,
    machine: null,
    suggested: null,
  });
  useLauncher.setState({ error: "", busy: "" });
  vi.stubGlobal("requestAnimationFrame", (fn: () => void) => setTimeout(fn, 0));
  fake = new FakeLighthouse({
    manifest: {
      name: "launcher",
      label: "Launcher",
      capabilities: CAPABILITIES,
    },
    firstParty: true,
    instance: { app: "launcher", group: "demo", id: "l1" },
    answers: {
      "apps.list": APPS,
      "home.launch_options": {},
      "agents.create": (a: Record<string, unknown>) => ({
        session_id: NEW,
        gatherer: a.alone ? `self:${NEW}` : a.group,
      }),
      "agents.send": (a: Record<string, unknown>) => ({
        channel: a.channel,
        queued: false,
        terminal: false,
      }),
      "tree.move": { folders: {} },
      "layout.set_start": (a: Record<string, unknown>) => void (pick = { ...pick, ...a }),
      "apps.open": { id: "i9", app: "notepad", gatherer: "demo" },
      "apps.start": {
        instance: { id: "i8" },
        session: { session_id: "s8", gatherer: "demo" },
      },
    },
  });
  render(<Launcher />);
  startLauncher();
});
afterEach(() => {
  stopLauncher();
  cleanup();
  vi.unstubAllGlobals();
});
