// THE HOME as its rules read it (the platform's /api/home, as home.watch and the page's stream send it): the server's own
// types, generated from its schema until step 15.12a (./types.gen.ts: kept by hand since), each part as far as a
// caller has it -- a home of some of its fields (a panel's home.watch of some topics), an actor of some (a test's) --
// what a field holds always the server's. Generic over the group (`G`) and the open app (`O`) a caller has, so what a
// rule hands back is the caller's own: the actors of a group it was given, the groups of its home, its apps.
import type { components } from "./types.gen";

/** The server's types of the home and what it holds (application_layer/server/models.py), by their schema's names:
 * what a panel that reads the home types it by (`Schemas["Actor"]`, ...). */
export type Schemas = components["schemas"];

/** A name the user or its harness gave. */
export type Name = Schemas["Name"];
/** A session the platform started or keeps (sessions.py's). */
export type Session = Schemas["Session"];
/** An actor of a group, as far as a caller has it (its channel always) -- and its key, `${group}\0${channel}`
 * (keys.ts), where its home gave it one. */
export type Actor = Pick<Schemas["Actor"], "channel"> & Partial<Schemas["Actor"]> & { key?: string };
/** A group (a gatherer), with its actors. */
export type Group<A extends Actor = Actor> = Pick<Schemas["Gatherer"], "name"> &
  Partial<Omit<Schemas["Gatherer"], "agents">> & { agents: A[] };
/** A folder of the list's tree. */
export type Folder = Schemas["Folder"];
export type Task = Schemas["Task"];
/** The tasks, and the task each item is in. */
export type Tasks = Schemas["Tasks"];
/** The home, as far as a caller has it (home.watch's topics: its groups always). */
export type Home<G extends Group = Group> = Partial<Omit<Schemas["Home"], "gatherers">> & {
  gatherers: G[];
  launch_instances?: import("./list").ListHome["launch_instances"];
  this_instance?: import("./list").ListHome["this_instance"];
};
/** An app as its manifest says (apps.list's), as far as a caller has it. */
export type AppManifest = Pick<Schemas["AppListed"], "name" | "label"> & Partial<Schemas["AppListed"]>;
/** An open instance of an app, with its manifest. */
export interface AppItem {
  app: AppManifest;
  id: string;
  title: string;
  /** the user's name for it ("": none) */
  name: string;
  folder: string | null;
  /** its group's name (where the caller has it) */
  group?: string;
}
/** A status, as the list says it: [its class, its word] ("running", "Running"). */
export type Status = readonly [cls: string, label: string];

/** What the rules read besides their arguments: the home; the time; a group's open apps; and, where the caller has
 * them, what the reader has seen (by key: else the home's `seen`), the actors whose turn a pane saw open before ag stored
 * it, whether there is no server (a snapshot). */
export interface Ctx<G extends Group = Group, O extends AppItem = AppItem> {
  readonly home: Home<G>;
  /** the time now, in seconds (the home's own clock where it has one: its `now`) */
  now(): number;
  /** a group's open app instances */
  apps(gname: string): O[];
  /** when the reader last looked at each item, by its key; none: the home's `seen` */
  readonly seenAt?: Readonly<Record<string, number>>;
  /** whether the actor's harness opened a turn a pane shows before ag stored it (Chat's `opened`) */
  opened?(a: Actor): boolean;
  /** a snapshot of the page: no server, nothing to press */
  readonly snapshot?: boolean;
}
/** The actors of group `G`. */
export type ActorOf<G extends Group> = G["agents"][number];
