// WHERE AN APP OPENS (step 27.3), picked in the "+": an app's line of the menu (frame/starts.ts's moreStarts) has the
// Lighthouse instance it opens on picked in its "…" form's Runs on, as a new agent's line has (list/AgentLine.tsx draws
// both; step 34b: by instance) -- This Lighthouse first, then the instances it may run on -- where there is one besides. An
// app opened alone goes to apps.open with that machine, and no folder: the home's folders are not there; one with an
// agent of its own carries the pick into its start box and on to apps.start, its agent running here, in its folder.
import { ago } from "@lighthouse/ui/format";
import { LOCAL } from "@lighthouse/ui/home/executors";
import {
  instanceName,
  instancesOffered,
  peerLaunch,
  peerLaunches,
  runsOnOffered,
  type InstanceOffered,
} from "@lighthouse/ui/home/instances";
import type { AgentPicks } from "../list/card-wire";
import { htmlOf } from "../list/menu-popup";
import type { AppManifest } from "../list/types";
import { state } from "../page/state";
import { appMarkImg } from "./apps";

/** How an app is opened or started (openAppTab, appStartBox, startWithApp): `machine`, where it runs -- none, or This
 * Mac: where the home is. */
export interface AppOpening {
  machine?: string;
  /** (step 31, provisional: the list head's "+") on its own: an app's agent an actor on its own, the app in its group
   * of one; one with no agent in a group of one of its own */
  alone?: boolean;
}

/** The machine an opening names besides the home's own, else null. */
export const elsewhere = (opening: AppOpening): string | null =>
  opening.machine && opening.machine !== LOCAL ? opening.machine : null;

/** apps.open's and apps.start's `machine` for an opening: {machine}, or nothing where it is the home's own. */
export function onMachine(opening: AppOpening): { machine?: string } {
  const there = elsewhere(opening);
  return there ? { machine: there } : {};
}

/** The folder an app opens in: a folder of the home's, here. On another machine, where the home's folders are not:
 * (32.4c) for an app with a panel that works in a folder (it asks `docs`, or its instances are "per-folder"), on a full
 * client, the folder an agent started there would work in -- `~/<the folder's last part>`, the platform's
 * shared/folders_there.ts's `lastPartOn`, made there by the platform: the user's "same as an agent"; else none. */
export function folderOn(folder: string | null, opening: AppOpening, app?: AppManifest): string | null {
  const there = elsewhere(opening);
  if (!there) return folder;
  if (peerLaunch(there)) return folder;
  const machine = state.home?.machines?.find((m) => m.name === there);
  const inFolder = !!app?.panel && (!!app.capabilities?.docs || app.instances === "per-folder");
  if (app?.name === "files" && (!machine?.client || machine.window === false)) return "~";
  if (!machine?.client || !inFolder) return null;
  const name = (folder ?? "").replace(/\/+$/, "").split("/").pop() || "";
  return name ? `~/${name}` : "~";
}

/** What a start box's head says of where the app starts: " · on <instance>", or nothing for the home's own. */
export function onWords(opening: AppOpening): string {
  const there = elsewhere(opening);
  const label = state.home && peerLaunches(state.home).find((peer) => peer.name === there)?.label;
  return there ? ` · on ${label || instanceName(there)}` : "";
}

/** The instances app `a` may run on (32.4a, DESIGN.md "Step 32"; 34b: by instance): any this home uses for an app with
 * no panel; for one with a panel, where Lighthouse's platform runs alone -- this home, and its full clients (machines.list's
 * `client`), never a backend-only client (the platform refuses it there, saying why: its shared/panels_there.ts's
 * `panelRefusal`). */
export function machinesFor(a: AppManifest): InstanceOffered[] {
  if (!state.home) return [];
  if (a.name === "files") return [...instancesOffered(state.home, ago), ...peerLaunches(state.home)];
  return a.panel ? runsOnOffered(state.home, ago) : [...instancesOffered(state.home, ago), ...peerLaunches(state.home)];
}

/** An app's line, where it may run on an instance besides the home's own (machinesFor): the instance it opens on, in
 * its "…" form's Runs on -- {picks}, else nothing to pick. */
export function machinePicks(a: AppManifest): { picks?: AgentPicks } {
  const machines = machinesFor(a);
  if (machines.length < 2) return {};
  return {
    picks: {
      harnesses: [],
      machines: machines.map((m) => ({ value: m.name, label: m.label, trouble: m.trouble })),
      harness: "",
      machine: LOCAL,
      mark: a.mark ? htmlOf(appMarkImg(a)) : "",
    },
  };
}
