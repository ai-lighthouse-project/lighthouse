// WHERE A NEW TAB STARTS THINGS, worked out from the home (@lighthouse/ui/start-rules: the rules the page's own start boxes
// and the list's form share) and this browser's start pick. To start with: the place the reader picked or last started
// in from this browser -- on a new tab, or from the list's or the rail's start -- whatever starts elsewhere since (an
// agent, another browser); else (none kept, or that place gone) the latest start the home has (anywhere), else the
// list's top, in the group of the actor the list has selected (step 35: a place is a folder of the list, and the group
// picked where it is not the folder's). The harness: the one a new agent starts on,
// the home's default (step 25: Settings -> General's, as the Sidebar's "+ Agent" starts) -- none kept from before. The
// directory: the place's latest active actor's, as it was when the tab's page first had that place (takeDir). Each
// changed on the tab's page, from its chip.
//
// The pick is the page's, kept in its storage for every start box of it, the Launcher's among them: given in
// layout.new_tab's `start`, set with layout.set_start (the Launcher's frame has its own origin's storage, no other box's).
import {
  aloneUnder,
  canAlone,
  groupOfPlace,
  latestStart,
  placeCwd,
  placeGroupName,
  placeNow,
  startable,
  startPlace,
  type Place,
  type StartGroup,
} from "@lighthouse/ui/start-rules";
import { startGroupOf } from "@lighthouse/ui/home/folder-groups";
import { nodeOf } from "@lighthouse/ui/home/list";
import { lighthouse } from "./lighthouse";
import { useLauncher, type LauncherState, type NewTab } from "./store";

/** A place kept as this browser's start pick (the page's: layout.set_start): picked on a new tab or started in from
 * one. Kept in the tab's word of it at once, as the page's next item will say. (Its harness is not kept: a new tab
 * starts on the home's default, step 25.) */
export function keep(what: { place: Place }): void {
  const s = useLauncher.getState(),
    start = { ...s.tab.start, place: what.place };
  useLauncher.setState({ tab: { ...s.tab, start } });
  void lighthouse()
    .system.layout.setStart({ place: what.place as Record<string, unknown> })
    .catch(() => {});
}

/** What an earlier Launcher kept in its own origin's storage ("launcher-start": {place, harness}, each maybe as
 * {value, after}): its place moved, once, into the page's pick where the page keeps none -- then dropped. */
const OLD = "launcher-start";
export function movedOnce(given: NewTab["start"] | undefined): void {
  let old: Record<string, unknown> | null;
  try {
    old = JSON.parse(localStorage.getItem(OLD) || "null") as Record<string, unknown> | null;
    localStorage.removeItem(OLD);
  } catch {
    return; // (no storage here)
  }
  if (!old || typeof old !== "object") return;
  const valueOf = (v: unknown): unknown =>
    v && typeof v === "object" && "value" in v ? (v as { value: unknown }).value : v;
  const place = valueOf(old.place) as Place | undefined;
  if (!given?.place && place && typeof place === "object") keep({ place });
}

/** The name of the group of the actor the list has selected. */
const selectedGroup = (s: LauncherState): string | null => s.tab.selected?.group || null;

/** The group an actor on its own runs under. */
export const under = (s: LauncherState): StartGroup | null => (s.home ? aloneUnder(s.home, selectedGroup(s)) : null);
/** Whether an actor can start on its own here. */
export const aloneOk = (s: LauncherState): boolean => !!s.home && canAlone(s.home, selectedGroup(s));

/** The place things start in: the one picked on this tab's page, else where things start. */
export function placeOf(s: LauncherState): Place | null {
  const h = s.home;
  if (!h) return null;
  const sel = selectedGroup(s);
  const picked = placeNow(h, s.place, sel);
  if (picked) return picked;
  const kept = placeNow(h, s.tab.start.place, sel) ?? latestStart(h)?.place ?? null; // (this browser's, else the home's)
  const place = startPlace(h, kept, sel);
  if (place && groupOfPlace(h, place, under(s))) return place;
  const fallback = under(s);
  return place && fallback ? { ...place, group: fallback.name } : place;
}
/** The group a start goes into (the one picked on this tab's page, else the place's) as a group -- on its own: the one
 * it runs under; null: none (a group not made yet). */
export const groupOf = (s: LauncherState, p: Place | null): StartGroup | null =>
  s.home && p ? groupOfPlace(s.home, { ...p, group: groupOfStart(s, p) ?? undefined }, under(s)) : null;
/** The harnesses a new actor can run on here: the one a new agent starts on first (start-rules' `defaultHarness`). */
export const harnesses = (s: LauncherState): string[] => startable(s.home);
/** The harness: the one picked on this tab's page, else the one a new agent starts on (the home's default). */
export function harnessOf(s: LauncherState): string | null {
  const hs = harnesses(s);
  if (s.harness && hs.includes(s.harness)) return s.harness;
  return hs[0] || null;
}
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
/** The directory: the one typed on this tab's page, else the place's -- as it was taken for that place (takeDir), else
 * as it is now. */
export function cwdOf(s: LauncherState, p: Place | null): string {
  if (s.cwd !== null) return s.cwd;
  if (s.commandsOn) return "~"; // (a folder on that machine: never a suggestion of this one's)
  return localDirOf(s, p);
}
/** This Lighthouse's own directory for the place (the ordinary default: the one taken for it, else the place's, else the
 * home's) -- what an agent starts in here, whatever its commands' folder on another machine is. */
export function localDirOf(s: LauncherState, p: Place | null): string {
  if (!s.home) return "";
  const at = p && { ...p, group: groupOfStart(s, p) ?? undefined };
  return s.suggested && same(s.suggested.place, at) ? s.suggested.dir : placeCwd(s.home, at, under(s));
}
/** The place's directory taken, once, as the one the line suggests: not again while the place stays (its group's latest
 * active actor changing, as its actors work, moves nothing while the reader types) -- anew for another place (one picked
 * under In, or the place where things start moving on), and for each new tab (store.ts's tabTold). Called on each change
 * of the store (start.ts). */
export function takeDir(): void {
  const s = useLauncher.getState();
  if (!s.home || s.cwd !== null) return;
  const p = placeOf(s),
    at = p && { ...p, group: groupOfStart(s, p) ?? undefined };
  if (!at || (s.suggested && same(s.suggested.place, at))) return;
  useLauncher.setState({ suggested: { place: at, dir: placeCwd(s.home, at, under(s)) } });
}

/** (Step 35) The group place `p` gives what starts there: the one kept with it, else its folder's (a folder's setting,
 * the start group at the top) -- "self:" on its own; null: no place. */
export const placeGroup = (s: LauncherState, p: Place | null): string | null =>
  s.home && p ? placeGroupName(s.home, p) : null;
/** The place kept as started in: its folder, and the group a start went into where it is not the one that folder gives. */
export function placeKept(s: LauncherState, p: Place): Place {
  const into = groupOfStart(s, p);
  const own = s.home ? startGroupOf(s.home as Parameters<typeof startGroupOf>[0], nodeOf(p.folder)) : null;
  return into && into !== own ? { folder: p.folder, group: into } : { folder: p.folder };
}
/** (Step 35) The group a start goes into: the one picked on this tab's page, else the place's. */
export const groupOfStart = (s: LauncherState, p: Place | null): string | null => s.group ?? placeGroup(s, p);
