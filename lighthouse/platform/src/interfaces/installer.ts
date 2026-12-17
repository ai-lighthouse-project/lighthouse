// What the installer offers the other parts (DESIGN.md, step 15, section 2: `Installed`): the apps found -- each its
// manifest, as @lighthouse/protocol reads one -- those whose manifest can't be read (`broken`, each with why), whether an
// app is first party (shipped with Lighthouse), where an app keeps its data and its own Python, what changed each time
// they are found again, and the agents' requests to install waiting for the user. And what it asks of the parts that
// keep what the Apps page's catalog shows beside it (`CatalogParts`: main.ts hands them in).
import type { SupervisorCalls } from "./services.ts";
import type { Manifest } from "@lighthouse/protocol";

export interface Found {
  /** each app found, by its name: its manifest */
  apps: Map<string, Manifest>;
  /** each folder holding an app.toml that can't be run here: why */
  broken: Map<string, string>;
  /** each app's installed code, by its name, where the installer recorded one (installing.ts's `installedCode`: its
   * commit, or its files' hash): one found with another is changed, as one whose manifest is */
  codes?: Map<string, string>;
}

/** What changed since the apps were last found: the names added, gone and changed (each sorted). */
export interface FoundChanges {
  added: string[];
  gone: string[];
  changed: string[];
}

/** An agent's asking to install, update or uninstall an app, kept until the user answers it (the installer's
 * requests.ts): what the home lists (`app_requests`) and Settings shows. */
export interface InstallRequest {
  id: string;
  actor: string;
  gatherer: string | null;
  op: string;
  args: Record<string, unknown>;
  about: Record<string, unknown>;
  state: string;
  said: string;
  at: number;
}

export interface InstalledApps {
  /** the apps as found now (found again by `refind`) */
  found(): Found;
  /** whether app `m` is first party: shipped with Lighthouse (or, a test's, in a folder LIGHTHOUSE_FIRST_PARTY_APPS names) */
  firstParty(m: Manifest): boolean;
  /** where an app's folder is: "home" (installed in the home), "lighthouse" (shipped with it) or "path" */
  origin(folder: string): string;
}

/** The installer's offer beyond the apps found (the parts that run apps and list the home read these). */
export interface Installed extends InstalledApps {
  /** the apps found again now, whoever put them there -> what changed since; those that follow it told (`follow`) */
  refind(): FoundChanges;
  /** `fn` told each time the apps found change (an app installed, updated, uninstalled, put in or taken from a
   * folder by hand) -> what stops it */
  follow(fn: (changed: FoundChanges) => void): () => void;
  /** one more each time the apps found change (the home's `apps_version`) */
  version(): number;
  /** what is listed of an app changed, the apps found the same (the reader's choice of its background work): the
   * version one more */
  listedChanged(): void;
  /** app `name`'s data folder, <home>/apps/<name>/data -- made, unless `make` is false */
  dataFolder(name: string, make?: boolean): string;
  /** the Python of the app in `folder`'s own environment (<folder>/.venv's, made as it was installed), if it has one */
  environment(folder: string): string | null;
  /** the agents' requests waiting for the user, oldest first */
  requests(): InstallRequest[];
}

/** What the Apps page's catalog shows of an app that another part keeps, and what an answer to an agent's request
 * does through another (main.ts hands each in; the Python server's app_catalog.py read them of its host). */
export interface CatalogParts {
  /** apps/: why its backend failed to start (null: it did not fail) */
  failed(name: string): string | null;
  /** apps/: how it opens, as the reader chose (app_settings.json) -- with an agent of its own, and where a link to
   * something in it opens, clicked in the page (step 29.4: else its default) */
  opens(m: Manifest): { agent: boolean; links: string; background?: string | null };
  /** apps/: its [[settings]] as the Apps page shows them, each as declared with its value now */
  settingsOf(m: Manifest): Promise<Record<string, unknown>[]>;
  /** relationships/: what adding it to an actor or a task does now (app_policy's `of`) */
  onTask(m: Manifest): string;
  /** relationships/: whether it may be given `value` (app_policy's `allowed`) */
  onTaskAllowed(m: Manifest, value: string): boolean;
  /** relationships/: {app: {group: its instances open there}}, every group's records read first */
  open(): Promise<Record<string, Record<string, number>>>;
  /** apps/: an agent told in its conversation, a message from "Apps", and `record` kept beside it */
  tellAgent(group: string, channel: string, text: string, record: Record<string, unknown>): Promise<void>;
  /** (step 23) machines/: machine `name`'s supervisor and its Lighthouse folder there, reachable now (null: not one, or
   * unreachable -- `why`); (32.4a) `client`: a full client of this home (machines.list's), where an app with a panel
   * may run */
  machine?(name: string): { sup: SupervisorCalls; there: string; client?: boolean } | { why: string };
  /** (step 28) apps/: the apps that connected and no installed app's name is, each its manifest and whether it runs */
  connected?(): { manifest: Manifest; running: boolean }[];
  /** (step 28) apps/: one of those forgotten (`uninstall`'s) -- its windows closed, its manifest dropped, its log (and
   * `data`, its data) deleted -> how ("connected"). Error: it runs now, or is none of them */
  forget?(name: string, data: boolean): Promise<string>;
}
