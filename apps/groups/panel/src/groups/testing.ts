// Groups' tests: a home of actors and groups, and its host played by the test -- each call of Lighthouse's it makes
// (groups.*, folders.*) answered by `answers` (a value, or fn(args) -> it; thrown: refused) and kept, as are what it
// asks of the page (follow, say, close).
import { vi } from "vitest";
import type { Follow, GroupsCalls, GroupsHost } from "./host";
import { setGroupsHost } from "./host";
import { actorOf, gathererOf } from "@lighthouse/ui/home/testing";
import type { Actor, AppItem, AppManifest, Gatherer, Home } from "./model/types";

export const actor = (channel: string, more: Partial<Actor> = {}): Actor =>
  actorOf(channel, { harness: "claude", last: 100, last_user_message: `Asked ${channel}`, ...more });
export const gatherer = (name: string, agents: Actor[], more: Partial<Gatherer> = {}): Gatherer =>
  gathererOf(name, agents, { last: 1000, ...more });
/** A home of `gatherers`, merged, seen as of every actor's last activity. */
export function homeOf(home: Partial<Home> & { gatherers: Gatherer[] }): Home {
  const seen: Record<string, Record<string, number>> = {};
  for (const g of home.gatherers) for (const a of g.agents) (seen[g.name] ||= {})[a.channel] = a.last || 0;
  return { merged: true, now: 2000, seen, ...home };
}

export interface Played {
  host: GroupsHost;
  /** each call made, in order: its name ("tree.regroup") and its arguments, as made */
  made: { call: string; args: unknown[] }[];
  follows: Follow[];
  said: string[];
  closed: number;
  /** the home changed: told as home.watch tells it */
  setHome(home: Home): void;
}
/** Groups' host, played: its home `home`, its apps `apps` (by group), its calls answered by `answers`. */
export function playHost(
  home: Home,
  answers: Record<string, unknown> = {},
  apps: Record<string, AppItem[]> = {},
  manifests: AppManifest[] = [],
): Played {
  const played: Played = {
    made: [],
    follows: [],
    said: [],
    closed: 0,
    setHome: (h: Home) => {
      now = h;
      for (const fn of told) fn();
    },
  } as unknown as Played;
  let now = home;
  const told = new Set<() => void>();
  const calls = {
    tree: Object.fromEntries(
      [
        "make",
        "rename",
        "move",
        "task",
        "merge",
        "makeGroup",
        "alone",
        "remove",
        "close",
        "reopen",
        "hide",
        "regroup",
        "setGroup",
      ].map((c) => {
        const full = `tree.${c.replace(/[A-Z]/g, (x) => "_" + x.toLowerCase())}`;
        return [
          c,
          vi.fn(async (...args: unknown[]) => {
            played.made.push({ call: full, args });
            const a = answers[full];
            return typeof a === "function" ? (a as (...x: unknown[]) => unknown)(...args) : (a ?? {});
          }),
        ];
      }),
    ),
  } as unknown as GroupsCalls;
  const kept = new Map<string, unknown>();
  played.host = {
    calls,
    home: () => now,
    onHome: (fn) => {
      told.add(fn);
      return () => told.delete(fn);
    },
    manifest: (name) => manifests.find((m) => m.name === name),
    apps: (gname) => apps[gname] || [],
    follow: async (f) => {
      played.follows.push(f);
    },
    say: (text) => played.said.push(text),
    close: () => played.closed++,
    avatarSrc: () => null,
    kept: {
      list: (key) => (kept.get(key) as unknown[] | undefined) ?? null,
      keep: (key, value) => kept.set(key, value),
    },
  };
  setGroupsHost(played.host);
  return played;
}
