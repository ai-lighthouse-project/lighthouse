// The list's rules, as far as the Monitor reads them -- each the same as the page's list has it (its
// features/list/status.ts, groups.ts and tree.ts; core/model/session.ts), so a card is put where the list puts its row:
// an actor's status and the group of the list it is in; whether it is saved, its folder hidden, its group's title; the
// folder it is filed in. Read from the home the Monitor follows (MonCtx), not the page's.
import { listViews, type TreeFolder as Folder } from "@lighthouse/ui/home/list";
import { userTurnLast } from "@lighthouse/ui/home/status";
import type { Actor, Gatherer, Home, Session, Status } from "./types";

/** What the rules read: the home, when the reader last looked at each actor (by its key), the time now (seconds). */
export interface MonCtx {
  readonly home: Home;
  readonly seenAt: Readonly<Record<string, number>>;
  now(): number;
}

/** The key the page keys an actor by: its group and its channel. */
export const key = (group: string, id: string): string => `${group}\u0000${id}`;

/** When the reader last looked at each actor, by its key: the home's `seen` -- before any platform kept a look
 * (null), every actor taken as seen, as of its latest activity. */
export function seenOf(home: Home): Record<string, number> {
  const at: Record<string, number> = {};
  for (const [g, chs] of Object.entries(home.seen || {}))
    for (const [c, last] of Object.entries(chs)) at[key(g, c)] = last;
  if (home.seen === null)
    for (const g of home.gatherers)
      for (const a of g.agents) if (a.last && !at[key(g.name, a.channel)]) at[key(g.name, a.channel)] = a.last;
  return at;
}

/** A session started from the platform says first what its agent is doing: starting, a message waiting, failed; null:
 * none of those (or no session), what data.py decided then. */
export const sessionStatus = (s: Session | null | undefined): Status | null =>
  !s
    ? null
    : s.status === "starting"
      ? ["building", "Starting"]
      : s.status === "running" || (s.queued && s.queued.length)
        ? ["running", "Running"]
        : s.status === "failed"
          ? ["failed", "Failed"]
          : null;

/** An actor that has stopped with activity of the reader's since the reader last looked at it: finished, not yet seen
 * -- never for a turn the reader did not open (the page's `userTurnLast`). */
export const unseen = (ctx: MonCtx, a: Actor): boolean => {
  const at = userTurnLast(a);
  return !!a.key && !!at && at > (ctx.seenAt[a.key] || 0);
};

/** What the platform started says first (starting, a message waiting, failed); then what data.py decided: waiting for
 * the reader, an error, a build, running, something in the background, finished (not yet seen), closed, idle. */
export const statusOf = (ctx: MonCtx, a: Actor): Status =>
  sessionStatus(a.session) ||
  (a.status === "asking"
    ? ["asking", "Waiting for you"]
    : a.status === "error"
      ? ["error", "Error"]
      : a.building
        ? ["building", "Building"]
        : (a.status ? a.status === "running" : a.running)
          ? ["running", "Running"]
          : a.status === "background"
            ? ["background", "Background"]
            : unseen(ctx, a)
              ? ["finished", "Finished"]
              : a.status === "closed"
                ? ["closed", "Closed"]
                : ["idle", "Idle"]);

export const isCoordinator = (a: Actor | null | undefined): boolean => !!a && a.role === "coordinator";

/** The channel the actor was saved as (its own, or the one it was started under); null: not saved. */
export function savedAs(ctx: MonCtx, gname: string, a: Actor): string | null {
  const kept = (ctx.home.saved || {})[gname] || {};
  return a.channel in kept
    ? a.channel
    : a.session && a.session.started_as && a.session.started_as in kept
      ? a.session.started_as
      : null;
}

/** The groups of the list an actor is listed under, in the list's order. */
export const GROUPS = [
  "Waiting for you",
  "Error",
  "Saved",
  "Running",
  "Background",
  "Finished",
  "Idle",
  "Closed",
] as const;
export type Group = (typeof GROUPS)[number];
const BY_STATUS: Record<string, Group> = {
  "Waiting for you": "Waiting for you",
  Error: "Error",
  Failed: "Error",
  Building: "Running",
  Running: "Running",
  Starting: "Running",
  Background: "Background",
  Finished: "Finished",
  Closed: "Closed",
};
/** The group of the list an actor is listed under: by its status -- closed and saved, Saved. */
export function groupOf(ctx: MonCtx, g: Gatherer, a: Actor): Group {
  const by = BY_STATUS[statusOf(ctx, a)[1]] || "Idle";
  return by === "Closed" && savedAs(ctx, g.name, a) ? "Saved" : by;
}
/** Each group's mark, as the list marks its actors. */
export const GROUP_CLS: Partial<Record<Group, string>> = {
  "Waiting for you": "asking",
  Error: "error",
  Running: "running",
  Background: "background",
  Finished: "finished",
  Idle: "idle",
  Closed: "closed",
};

// HIDDEN folders (step 35: a folder's mark, "hidden"; a group is hidden no more): an actor filed in one, or in a folder
// in one, is out of the Monitor as it is out of the list.
// FOLDERS: the list's one tree (step 35), and where each actor is filed in it, whatever its group.
const folderById = (ctx: MonCtx, id: number | null | undefined): Folder | null =>
  id === null || id === undefined ? null : listViews(ctx.home).tree.folders.find((f) => f.id === id) || null;
/** The folder the actor is filed in (by its own channel, or the one it was started under); null: the list's top. */
export function folderOf(ctx: MonCtx, a: Actor): number | null {
  const filed = listViews(ctx.home).tree.filed;
  const at =
    a.channel in filed
      ? a.channel
      : a.session && a.session.started_as && a.session.started_as in filed
        ? a.session.started_as
        : null;
  const id = at ? filed[at] : null;
  return folderById(ctx, id) ? id : null;
}
/** Whether folder `id` is hidden, or in one hidden. */
export function hiddenAt(ctx: MonCtx, id: number | null): boolean {
  for (let f = folderById(ctx, id), n = 0; f && n < 500; f = folderById(ctx, f.parent), n++)
    if (f.hidden === "hidden") return true;
  return false;
}
/** A folder's path from the list's top: its names, `sep` apart. */
export function folderPath(ctx: MonCtx, id: number | null, sep = " / "): string {
  const names: string[] = [],
    seen = new Set<number>();
  for (let f = folderById(ctx, id); f && !seen.has(f.id); f = folderById(ctx, f.parent)) {
    seen.add(f.id);
    names.unshift(f.name);
  }
  return names.join(sep);
}
/** The reader's title for a group (the home's `title`), shown in place of its name; an actor on its own's. */
export const titleOf = (g: Gatherer): string => (g.alone ? "On its own" : g.title || g.name);

/** A harness's name for a person (the home's harness_info). */
export const harnessName = (home: Home, h: string | null | undefined): string =>
  (home.harness_info || {})[h ?? ""]?.label || "Unknown harness";
