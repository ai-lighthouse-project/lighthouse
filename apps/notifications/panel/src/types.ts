// What Notifications reads of the home (the system tier's home.watch, its fields TOPICS) and of the apps found
// (apps.list): the server's own types (application_layer/server/models.py's Home, Gatherer, Actor, AppNotices, Notice,
// OpenInstance, AppListed), generated from its schema (@lighthouse/ui's home/types.gen.ts, named by @lighthouse/ui/home/types'
// Schemas), so it reads nothing of whoever draws it.
import type { AppManifest, Schemas } from "@lighthouse/ui/home/types";

/** The home's fields followed (home.watch's `topics`). */
export const TOPICS = [
  "gatherers",
  "nodes",
  "items",
  "seen",
  "instances",
  "harness_info",
  "harness_default",
  "apps_version",
];

/** What an actor waits on the reader for (the home's `asking`). */
export type Ask = Schemas["AskView"];

/** An actor of a group, as the home has it. */
export type Actor = Schemas["Actor"];

/** One notification of an app's instance: where it pops up in `show` (some of "ag", "system"; none, only listed). */
export type Notice = Schemas["Notice"];

/** An instance's open notifications. */
export type AppNotices = Schemas["AppNotices"];

/** A group and its actors; each open instance's open notifications, by its id (`apps`). */
export type Group = Schemas["Gatherer"];

/** An open app instance (`instances`): the user's name for it, what it shows. */
export type Instance = Schemas["OpenInstance"];

/** The home's fields Notifications follows (TOPICS): its groups always; when the reader last looked at each item
 * (`seen`: {group: {item: last}}, an item an actor's channel or "app:<id>"); `apps_version`, one more each time the
 * apps installed change (the apps found read again). */
export type Home = Pick<Schemas["Home"], "gatherers"> &
  Partial<
    Pick<
      Schemas["Home"],
      "nodes" | "items" | "seen" | "instances" | "harness_info" | "harness_default" | "apps_version"
    >
  >;

/** An app as the apps found list it (apps.list), as far as it is known. */
export type AppFound = AppManifest;

/** What the page shows, as layout.watch tells it, as far as Notifications reads it. */
export interface Shown {
  shown: { group: string; item: string; focus?: boolean }[];
  /** the page in sight and in focus */
  front: boolean;
  /** (29.3) the page one of the desktop app's windows that leaves what wants the reader to another (one in front, or
   * the main window): nothing popped up or put on the computer from here. None: false. */
  quiet?: boolean;
}
