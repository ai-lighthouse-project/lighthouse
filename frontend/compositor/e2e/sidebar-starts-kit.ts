// What the Sidebar's start tests share (sidebar-starts.spec.ts, sidebar-head-plus.spec.ts, sidebar-app-machines.spec.ts):
// a home as they make it startable, the "+" menu's items, drop-downs and "…" forms as they find them, a popup's place, a
// machine as Settings -> Machines lists it, and what the platform's home read calls this machine.
import os from "node:os";
import type { Page } from "@playwright/test";
import { GATHERER } from "./home";
import { popupPage, sideMenu, sidePopup } from "./sidebar";
import { expect } from "./test";

export type Home = Record<string, unknown>;
export type Actor = Record<string, unknown> & { channel: string; harness?: string };
export type Group = { name: string; alone?: boolean; agents: Actor[] };

export const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
/** What the home read calls this machine where the test's platform runs: "This Mac" on a Mac, else its host name
 * (the platform's machines/' ownLabel), so this passes on a Linux runner as on the user's Mac. */
export const THIS_MACHINE = process.platform === "darwin" ? "This Mac" : os.hostname();

/** A home with both harnesses running here (`hs`), every actor of the test's group working in `cwd` (null: none
 * known) -- as the Sidebar and the Launcher follow it. */
export function startable(cwd: string | null, hs = ["claude", "codex"], also: (home: Home) => void = () => {}) {
  return (home: Home): Home => {
    const demo = (home.gatherers as Group[]).find((g) => g.name === GATHERER)!;
    for (const a of demo.agents) {
      a.cwd = cwd;
      if (!cwd && a.session) (a.session as Record<string, unknown>).cwd = null;
    }
    home.harnesses = hs;
    const info = home.harness_info as Record<string, Record<string, unknown>>;
    for (const h of hs) info[h] = { ...info[h], runs: true };
    also(home);
    return home;
  };
}
/** The Sidebar's popup open, once it is placed and grown in: its box. */
export async function settled(page: Page) {
  await expect(sidePopup(page)).not.toHaveClass(/placing/);
  await page.waitForTimeout(200);
  return (await sidePopup(page).boundingBox())!;
}
export type Box = { x: number; y: number; width: number; height: number };
/** Whether two popups hang from the same place: their left edges, and their tops (both below it) or their bottoms
 * (both above it). */
export const hungAlike = (a: Box, b: Box) =>
  Math.abs(a.x - b.x) < 2 && (Math.abs(a.y - b.y) < 2 || Math.abs(a.y + a.height - (b.y + b.height)) < 2);
export const menuItem = (page: Page, text: string) =>
  sideMenu(page)
    .getByRole("menuitem")
    .filter({ has: popupPage(page).locator(".nm", { hasText: new RegExp(`^${text}$`) }) });
/** A drop-down of a new agent's line of a "+" menu ("Harness"), or (step 34b) of a line's "…" form: the Lighthouse it
 * runs on ("Runs on"), the one its commands run on ("Its commands on"). */
export type PickName = "Harness" | "Runs on" | "Its commands on";
export const pick = (page: Page, name: PickName) => sideMenu(page).getByRole("combobox", { name, exact: true });
/** A drop-down's options, as said. */
export const options = (page: Page, name: PickName) => pick(page, name).locator("option");
/** (step 34b) The "…" of a "+" menu's line (`text`: "Agent", an app's label), which opens its form. */
export const moreOf = (page: Page, text = "Agent") =>
  sideMenu(page).getByRole("group", { name: text, exact: true }).getByRole("button", { name: "More: where it starts" });
/** (step 34b) The form a line's "…" opened, and its Start. */
export const startWith = (page: Page) => sideMenu(page).getByRole("group", { name: "Start with" });
/** A machine of Settings -> Machines, as the home lists it (machines.list's). */
export const machine = (name: string, state = "reachable") => ({
  name,
  reach: name === "local" ? [] : ["ssh"],
  home: name === "local" ? "/h" : "~/.galaxia",
  state,
  since: null,
  why: null,
  there: null,
});
