// What the Sidebar's start tests share (sidebar-starts.spec.ts, sidebar-head-plus.spec.ts, sidebar-app-machines.spec.ts):
// a home as they make it startable, the "+" menu's items, its lines' chips and their boxes as they find them, a popup's place, a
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
const esc = (t: string) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** A line of a "+" menu (`text`: "Agent", "Coordinator agent", an app's label). */
export const lineOf = (page: Page, text = "Agent") => sideMenu(page).getByRole("group", { name: text, exact: true });
/** A chip of a line (list/AgentLine.tsx: "Group", "Where", "Harness", an app's "Runs on"), its box a click away. */
export const lineChip = (page: Page, name: string, text = "Agent") =>
  lineOf(page, text).getByRole("button", { name: new RegExp(`^${esc(name)}: `) });
/** What a chip of a line says (its value: not its mark's own words, a harness's badge's title). */
export const chipValue = (page: Page, name: string, text = "Agent") => lineChip(page, name, text).locator(".al-val");
/** The choices of a line's open chip (its group, its harness, an app's Runs on), as said. */
export const lineOptions = (page: Page, text = "Agent") => lineOf(page, text).locator(".al-opt .nm");
/** A choice of a line's open chip, by what it says. */
export const lineOption = (page: Page, said: string, text = "Agent") =>
  lineOf(page, text)
    .locator(".al-opt")
    .filter({ has: popupPage(page).locator(".nm", { hasText: new RegExp(`^${esc(said)}$`) }) });
/** Where's Machine drop-down and Folder box on a line (Where's chip clicked first). */
export const whereMachine = (page: Page, text = "Agent") =>
  lineOf(page, text).getByRole("combobox", { name: "Machine" });
export const whereFolder = (page: Page, text = "Agent") => lineOf(page, text).getByRole("textbox", { name: "Folder" });
/** A line's Start. */
export const lineStart = (page: Page, text = "Agent") => lineOf(page, text).getByRole("button", { name: "Start" });
/** A machine of Settings -> Machines, as the home lists it (machines.list's). */
export const machine = (name: string, state = "reachable") => ({
  name,
  reach: name === "local" ? [] : ["ssh"],
  home: name === "local" ? "/h" : "~/.lighthouse",
  state,
  since: null,
  why: null,
  there: null,
});
