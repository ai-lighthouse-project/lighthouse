// WHERE SOMETHING RUNS, BY GALAXIA INSTANCE (DESIGN.md "Step 34"): every agent and app instance runs on a Galaxia
// instance -- this home (the server: "This Galaxia"), or a client of it, full (one that joined it, with a Galaxia of its
// own there: machines.list's `client`) or backend-only (a machine it reaches, its commands and panel-less apps alone)
// -- named by its name, its kind the detail after it. And what a new agent's "+" offers (step 34b): where it runs (this
// home, or a full client) and where its commands run (any instance this home uses), each by instance.
import { machinesOffered, type MachineSeen } from "./executors";
import { aliasOn, instanceLabel, kindOf, windowed, type InstanceKind } from "./instance-names";
import type { Home as HomeView } from "./types";

export {
  aliasOn,
  instanceLabel,
  instanceName,
  kindOf,
  THIS_GALAXIA,
  thisInstanceLabel,
  windowed,
  type InstanceKind,
} from "./instance-names";

type Home = {
  machines?: readonly MachineSeen[] | null;
  launch_instances?: HomeView["launch_instances"];
  this_instance?: HomeView["this_instance"];
};

export const peerLaunch = (machine: string | undefined): boolean => !!machine?.startsWith("galaxia:");

export function peerLaunches(home: Home): InstanceOffered[] {
  return (home.launch_instances ?? []).map((peer) => ({
    name: `galaxia:${peer.id}`,
    label: aliasOn(peer.name, peer.machine),
    trouble: peer.up === true ? "" : peer.up === false ? "not running" : "connecting",
    kind: "same-server client",
  }));
}

/** An instance as a pick offers it: its name (calls' `machine`), how it is said, and what is wrong with reaching it
 * now ("" none). */
export interface InstanceOffered {
  name: string;
  label: string;
  trouble: string;
  kind: InstanceKind | "same-server client";
}

/** Every instance this home uses, this home first (machinesOffered's, each said by instance): where an agent's
 * commands, or an app without a panel, may run. `ago` says a time. */
export function instancesOffered(
  home: Home,
  ago: (t: number | null | undefined) => string = () => "",
): InstanceOffered[] {
  return machinesOffered(home, ago).map((m) => ({
    name: m.name,
    label: instanceLabel(home, m.name),
    trouble: m.trouble,
    kind: kindOf(home, m.name),
  }));
}

/** Where a new agent, or an app with a panel, may run: this home and its full clients (instancesOffered's), never a
 * backend-only client -- it has no Galaxia of its own to run one in -- nor (34c) a full client with no window, whose
 * agents' tools would have no way to the server. */
export const runsOnOffered = (home: Home, ago?: (t: number | null | undefined) => string): InstanceOffered[] => [
  ...instancesOffered(home, ago).filter(
    (i) => i.kind !== "backend-only client" && (i.kind !== "full client" || windowed(home, i.name)),
  ),
  ...peerLaunches(home),
];
