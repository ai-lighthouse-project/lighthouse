// What Groups reads of the home (home.watch's: the home as the platform's list has it -- its fields TOPICS, frame.ts's)
// and of the apps found (apps.list's): the server's own types, generated from its schema (@lighthouse/ui's home/types.gen.ts,
// named by @lighthouse/ui/home/types' Schemas) -- and what Groups makes of them: an open instance with its manifest, and
// what its derivations read besides.
import type { AppManifest, Folder, Schemas, Task, Tasks } from "@lighthouse/ui/home/types";

/** A name the user or its harness gave. */
export type Name = Schemas["Name"];
/** A session the platform started or keeps (sessions.py's). */
export type Session = Schemas["Session"];
/** An actor of a group. */
export type Actor = Schemas["Actor"];
/** A group (a gatherer), with its actors. */
export type Gatherer = Schemas["Gatherer"];
/** A folder of the list's tree, the tasks. */
export type { Folder, Task, Tasks };
/** An open instance of an app (home.watch's `instances`). */
export type OpenInstance = Schemas["OpenInstance"];
/** The home, as far as Groups follows it (frame.ts's TOPICS): whether it is one database and its groups always. */
export type Home = Pick<Schemas["Home"], "merged" | "gatherers"> &
  Partial<
    Pick<
      Schemas["Home"],
      "now" | "saved" | "nodes" | "items" | "seen" | "harness_info" | "instances" | "apps_version" | "start_group"
    >
  >;
/** An app as its manifest says (apps.list's), as far as it is known (its name and label, of one not found). */
export type { AppManifest };
/** An open instance of an app, with its manifest. */
export interface AppItem {
  app: AppManifest;
  id: string;
  title: string;
  /** the user's name for it ("": none) */
  name: string;
  folder: string | null;
  group: string;
}
/** What the derivations read besides their arguments: the home, the time, the apps open. */
export interface Ctx {
  readonly home: Home;
  /** the time now, in seconds (the home's own clock where it has one) */
  now(): number;
  /** a group's open app instances */
  apps(gname: string): AppItem[];
}
