// What the list reads of the home (data.py's, the stream's `home`: its types generated from the server's schema,
// core/api/types.ts), and what the page tells it besides: each actor's status facts, the apps open, the reader's
// choices, what is shown.
import type * as api from "../core/api/types";
import type { PageActor as Actor, PageHome as ListHome } from "../page/types";

/** A status as the list says it: [its class, its word] ("running", "Running"). */
export type Status = readonly [cls: string, label: string];

/** A session the page started or keeps, an actor (the home's, keyed by the page), a gatherer or group with its actors, an
 * app instance's notifications, and the home itself as the page has it -- the server's, or a snapshot's
 * (core/page/types.ts). */
export type {
  AppNotice,
  AppNotices,
  PageActor as Actor,
  PageGatherer as Gatherer,
  PageHome as ListHome,
  PageSession as Session,
} from "../page/types";

/** What an actor waits on the reader for (data.py's `asking`), as the monitor says it. */
export type Asking = api.Ask;

/** A folder of the list's tree. */
export type Folder = api.Folder;

/** The tasks: each task, and the task each item is in. */
export type Task = api.Task;
export type Tasks = api.Tasks;

/** An app as its manifest says (the app host's, apps.list). */
export type AppManifest = api.AppListed;

/** An open instance of an app, as the list has it (apps.ts's appOf). */
export interface AppItem {
  app: AppManifest;
  id: string;
  title: string;
  /** (1.29) a line more its app says of what it shows (a Browser's page's address; "": none), under its title in the
   * Dock's menu in place of its folder */
  detail: string;
  /** the user's name for it ("": none) */
  name: string;
  folder: string | null;
  group: string;
  inst: unknown;
}

/** What the list's derivations read besides their arguments: the home, and what the page knows of it. */
export interface ListCtx {
  readonly home: ListHome;
  /** a snapshot of the page: no server, nothing to press */
  readonly snapshot: boolean;
  /** the time now, in seconds (the server's clock where the home has one: its `now`) */
  now(): number;
  /** when the reader last looked at each item, by its key (seen.ts's `seen.at`) */
  readonly seenAt: Readonly<Record<string, number>>;
  /** whether the actor's harness opened a turn the page shows before ag stored it (chat's `opened`) */
  opened(a: Actor): boolean;
  /** a gatherer's open app instances, as the list has them */
  apps(gname: string): AppItem[];
}
