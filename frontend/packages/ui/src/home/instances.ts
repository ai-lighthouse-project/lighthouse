// WHERE SOMETHING RUNS, BY LIGHTHOUSE INSTANCE (DESIGN.md "Step 34"): every agent and app instance runs on a Lighthouse
// instance -- this home (the server: "This Lighthouse"), or a client of it, full (one that joined it, with a Lighthouse of its
// own there: machines.list's `client`) or backend-only (a machine it reaches, its commands and panel-less apps alone)
// -- named by its name, its kind the detail after it. And what a new agent's "+" offers (step 34b): where it runs (this
// home, or a full client) and where its commands run (any instance this home uses), each by instance.
import { machinesOf, machinesOffered, machineTrouble, type MachineSeen } from "./executors";
import { aliasOn, instanceLabel, kindOf, windowed, type InstanceKind } from "./instance-names";
import type { Home as HomeView } from "./types";

export {
  aliasOn,
  instanceLabel,
  instanceName,
  kindOf,
  THIS_LIGHTHOUSE,
  thisInstanceLabel,
  windowed,
  type InstanceKind,
} from "./instance-names";

type Home = {
  machines?: readonly MachineSeen[] | null;
  launch_instances?: HomeView["launch_instances"];
  this_instance?: HomeView["this_instance"];
};

export const peerLaunch = (machine: string | undefined): boolean => !!machine?.startsWith("lighthouse:");

/** (step 43) Where the files of this server's other Lighthouse client called `name` are, as this home opens Files on them
 * -- an agent of it runs there (its `instance`), or it opened an app instance (its `elsewhere`): its "local" is its own
 * machine, never this one's. The machine of this home's it runs on (the home's `machines`, by name or as said: a
 * client on this machine is "local"), whose files this home reads itself; else the client (`lighthouse:<id>`), Files
 * opened through it; null: no client of this server's now. */
export function peerFilesOn(home: Home, name: string | null | undefined): string | null {
  const peer = name ? (home.launch_instances ?? []).find((p) => p.name === name) : undefined;
  if (!peer) return null;
  const on = (home.machines ?? []).find((m) => m.name === peer.machine || m.label === peer.machine);
  return on ? on.name : `lighthouse:${peer.id}`;
}

export function peerLaunches(home: Home): InstanceOffered[] {
  return (home.launch_instances ?? []).map((peer) => ({
    name: `lighthouse:${peer.id}`,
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

/** Where Files may show files: every machine this home is connected to, this home first, each said by instance -- one
 * not used as a client of this home too (step 34's `used: false`: nothing is placed there, its files are read through
 * its supervisor) -- then each other Lighthouse client of this server on a machine this home doesn't reach (peerFilesOn:
 * one on a machine it reaches is that machine's). `ago` says a time. */
export function filesMachinesOffered(
  home: Home,
  ago: (t: number | null | undefined) => string = () => "",
): InstanceOffered[] {
  const machines: InstanceOffered[] = machinesOf(home).map((m) => ({
    name: m.name,
    label: instanceLabel(home, m.name),
    trouble: machineTrouble(home, m.name, ago),
    kind: kindOf(home, m.name),
  }));
  const through = new Set((home.launch_instances ?? []).map((p) => peerFilesOn(home, p.name)));
  return [...machines, ...peerLaunches(home).filter((p) => through.has(p.name))];
}

/** Where a new agent, or an app with a panel, may run: this home and its full clients (instancesOffered's), never a
 * backend-only client -- it has no Lighthouse of its own to run one in -- nor (34c) a full client with no window, whose
 * agents' tools would have no way to the server. */
export const runsOnOffered = (home: Home, ago?: (t: number | null | undefined) => string): InstanceOffered[] => [
  ...instancesOffered(home, ago).filter(
    (i) => i.kind !== "backend-only client" && (i.kind !== "full client" || windowed(home, i.name)),
  ),
  ...peerLaunches(home),
];
