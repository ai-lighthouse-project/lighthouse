// What Groups asks of what is around it -- Lighthouse's calls, the home, the page -- one interface, filled by its frame
// (frame.ts: the overlay slot's, DESIGN.md "The end", step 10), as the page filled it while Manage groups was drawn in
// the page, and as a test does (testing.ts). Each member says what it is in the frame.
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import type { Actor, AppItem, AppManifest, Home } from "./model/types";

/** What a change of groups took, for the page to follow (in a frame: the system tier's layout.follow): the group it
 * came from and the one it went to, the actors and the apps' instances that moved, those apps closed for `to`'s own
 * ({id: that one's}), and the folders of `to` to show open in the list, where it went -- none of them given: the home
 * read again alone (a group made). */
export interface Follow {
  group?: string;
  to?: string;
  actors?: string[];
  apps?: string[];
  joined?: Record<string, string>;
  open?: number[];
}

/** Lighthouse's calls Groups makes: groups.* and folders.* (capability `organize`). */
export type GroupsCalls = Pick<LighthouseFirstParty["system"], "tree">;

export interface GroupsHost {
  /** the server's calls (the panel's lighthouse.system) */
  readonly calls: GroupsCalls;
  /** the home now -- null before it is read (in a frame: home.watch, followed) -- and its changes, each told */
  home(): Home | null;
  onHome(fn: () => void): () => void;
  /** an app's manifest, by its name (in a frame: apps.list) */
  manifest(name: string): AppManifest | undefined;
  /** a group's open app instances, each with its manifest (in a frame: the home's `instances`, apps.list's) */
  apps(gname: string): AppItem[];
  /** what a change took, followed by the page: the home read again, the panes and panels showing what moved shown in
   * its new group, the list opened where it went (in a frame: layout.follow) */
  follow(f: Follow): Promise<void>;
  /** a short note of what was done, or not and why (in a frame: notify.say) */
  say(text: string): void;
  /** Manage groups closed (in a frame: ui.close) */
  close(): void;
  /** an actor's avatar's picture (the platform's /avatars/<id>.svg, in its frame: a coordinator agent's in a hexagon),
   * none: null */
  avatarSrc(a: Pick<Actor, "avatar" | "role">): string | null;
  /** what is kept in this browser (localStorage): a list by its key, read and kept */
  kept: { list(key: string): unknown[] | null; keep(key: string, value: unknown): void };
}

let held: GroupsHost | null = null;
/** What Groups asks of what is around it, once given. */
export function host(): GroupsHost {
  if (!held) throw new Error("Groups: no host yet");
  return held;
}
export function setGroupsHost(h: GroupsHost): void {
  held = h;
}
