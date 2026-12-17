// What machines/ offers the other parts (DESIGN.md, step 23, 6: the machines as the platform sees them): each machine
// -- the home itself, `local`, and those the machines service lists -- reachable or not, and its supervisor, as apps/
// starts an app's backend there and reaches it.
import type { SupervisorCalls } from "./services.ts";

/** The home's own machine: never listed by the machines service, always reachable. */
export const LOCAL = "local";
/** Where Lighthouse's SDK is beside an app placed on another machine: on its Python's path there. */
export const SDK_THERE = ".lighthouse/sdk";

/** An app's folder on a machine whose Lighthouse folder there is `there` (the installer's `apps.place` puts it there; an
 * instance there runs its backend in it): <there>/apps/<app>. */
export function appFolderOn(there: string, app: string): string {
  return `${there.replace(/\/+$/, "")}/apps/${app}`;
}

/** A machine as machines.list says it: its name, what the page calls it (`label`: the home's own, what its home names
 * it -- machines/'s ownLabel: the name it was started as on another machine, "This Mac", or its host's name --, any
 * other, its name), the command that reaches it and its Lighthouse folder there (the home's: none, and the home's folder),
 * and how it is reached now -- "reachable", "connecting" or "unreachable" (`since` when, `why`). */
export interface MachineSeen {
  name: string;
  label: string;
  reach: string[];
  home: string;
  state: string;
  since: number | null;
  why: string | null;
  /** its Lighthouse folder's real path there, as its link last said (the home's: its folder; null: not reached yet) */
  there: string | null;
  /** (step 32.1) a client that dialed in -- reached back over its own link, as the machines service says (1.5) --
   * not one this home reaches itself; absent for the rest */
  dialed?: true;
  /** (machines 1.6, step 32.3d1) a client of this home -- one that joined it, a Lighthouse of its own there -- where an
   * agent's run can be placed; a machine lent (27.3) is dialed too, but no client */
  client?: true;
  /** (machines 1.7, step 34) not used by this home as a client of its own: added, and nothing placed there until the
   * user starts a client there (machines.use); absent for one used -- every one listed before 1.7 */
  used?: false;
  /** (machines 1.7) its Lighthouse folders, where said (none: the defaults) */
  folders?: string[];
  /** (machines 1.8, step 34c) a client with no window onto this home's page (it joined with --no-window): no agent's
   * run is placed there; absent for one with a window, and every other machine */
  window?: false;
}

/** (machines 1.7, step 34) Why nothing new is placed on machine `name`, added and not used by this home as a client
 * (MachineSeen's `used: false`), in words for a refusal. */
export const notClient = (name: string): string =>
  `${name} is no client of this Lighthouse: start a client there first (Settings -> Machines, "Start a client here")`;

/** (1.23) A machine a Files instance can show, as instances.machines answers it (shared/files_machines.ts). */
export interface MachineChoice {
  name: string;
  label: string;
  state: "reachable" | "unreachable";
  /** why it can't be reached now, in words (null: it can) */
  why: string | null;
  /** the machine the instance shows now */
  current: boolean;
  /** (the current one's) the placement it shows, `<machine>@<moves>`: what instances.move's `view` and a Files panel's
   * requests (`files_view`) are checked against */
  view?: string;
}

export interface MachinesOffered {
  /** every machine: the home first, then those listed, by name, as last told */
  list(): MachineSeen[];
  /** why machine `name` can't be reached now (in words for a refusal), or null: it can */
  unreachable(name: string): string | null;
  /** machine `name`'s supervisor, the platform its client there (null: not one listed) */
  supervisor(name: string): SupervisorCalls | null;
  /** told each time a machine's state changes (its name) */
  onChange(fn: (name: string) => void): void;
}
