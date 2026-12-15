// AN AGENT'S EXECUTOR as the home says it (DESIGN.md, step 25): where its commands and edits run, by the platform's
// executor rule (relationships/access/serving.ts's `executorOf`) read off the home -- its open instances (`instances`:
// each its app, folder, `machine` -- none: the home's -- and `agent`, the one agent whose own it is) and its machines
// (`machines`: the home's first, then each the machines service lists; none where none other is listed). An agent's
// executor is its own executor window; else its task's executor window that is no agent's own; else the Local one, on
// this machine at its folder (opened on its first command). And the machines it can be moved to (the hover card's
// picker, Chat's agent section: agents.executor), This Mac first, each its state, and the folder offered on each
// (`executorChoices`: what the picker, ../ExecutorPicker.tsx, offers); and the other apps given to it (Chat's agent
// section, step 25.4: `appsGiven`).
import { tildePath } from "../highlight/command";
import { instanceLabel, instanceName, LOCAL } from "./instance-names";
import { appItem } from "./keys";
import { listViews } from "./list";
import type { Actor, Ctx, Schemas } from "./types";

/** The home's own machine (`local`), and what it is called where the home says nothing of it (a home from before step
 * 27): This Mac. Its `label` in the home's machines says what it is called: the name it was started as on another
 * machine (a window onto a server's home names that machine so), "This Mac", or its host's name. */
export { LOCAL };
export const THIS_MAC = "This Mac";

/** A machine as the home lists it (machines.list's). */
export type MachineSeen = Schemas["MachineSeen"];
/** An agent's executor: the instance (`id`; null for the Local one not opened yet), its machine and folder, and why
 * it is its executor -- its own, its task's, else the Local one at its folder. */
export interface ExecutorAt {
  id: string | null;
  machine: string;
  folder: string | null;
  via: "own" | "task" | "local";
}

/** The machines, the home's own first, then each listed (the home's `machines`; none: the home's own alone). */
export function machinesOf(home: { machines?: readonly MachineSeen[] | null }): MachineSeen[] {
  const listed = (home.machines || []).filter((m) => m.name !== LOCAL);
  const local = (home.machines || []).find((m) => m.name === LOCAL);
  return [
    local || { name: LOCAL, reach: [], home: "", state: "reachable", since: null, why: null, there: null },
    ...listed,
  ];
}
/** A machine as said: its `label` in the home's machines (the home's own: what the home calls it, module doc), else
 * its name -- the home's own, This Mac. */
export function machineLabel(
  home: { machines?: readonly MachineSeen[] | null } | null | undefined,
  name: string | null | undefined,
): string {
  const at = name || LOCAL;
  return home?.machines?.find((m) => m.name === at)?.label || (at === LOCAL ? THIS_MAC : at);
}
/** A machine's label inside a sentence: "this Mac" for This Mac, any other as it is. */
export const inSentence = (label: string): string => (label === THIS_MAC ? "this Mac" : label);

/** The channels an agent is known by: its own, and the one it was started under. */
const channelsOf = (a: Actor): string[] =>
  [a.channel, a.session?.session_id, a.session?.started_as].filter((c): c is string => !!c);

/** The agent's executor (module doc): `isExecutor` says which apps have the [executor] role (apps.list's
 * `executor`). */
export function executorOf(ctx: Ctx, gname: string, a: Actor, isExecutor: (app: string) => boolean): ExecutorAt {
  const open = Object.values(ctx.home.instances || {}).filter((i) => i.gatherer === gname && isExecutor(i.app));
  const mine = channelsOf(a);
  const own = open.find((i) => !!i.agent && mine.includes(i.agent));
  const at = (i: (typeof open)[number], via: ExecutorAt["via"]): ExecutorAt => ({
    id: i.id,
    machine: i.machine || LOCAL,
    folder: i.folder,
    via,
  });
  if (own) return at(own, "own");
  const tasked = listViews(ctx.home).tasks.tasked;
  const task = mine.map((c) => tasked[c]).find((t) => t !== undefined);
  const theirs = task === undefined ? undefined : open.find((i) => !i.agent && tasked[appItem(i.id)] === task);
  if (theirs) return at(theirs, "task");
  return { id: null, machine: LOCAL, folder: a.cwd || a.session?.cwd || null, via: "local" };
}

/** What is wrong with reaching machine `name` now, in words -- "unreachable since 10:04", "connecting", "not listed
 * any more" -- else "" (This Mac, or reachable). `ago` says a time. */
export function machineTrouble(
  home: { machines?: readonly MachineSeen[] | null },
  name: string,
  ago: (t: number | null | undefined) => string = () => "",
): string {
  if (!name || name === LOCAL) return "";
  const m = (home.machines || []).find((x) => x.name === name);
  if (!m) return "not listed any more";
  if (m.state === "reachable") return "";
  if (m.state === "unreachable") return m.since ? `unreachable since ${ago(m.since)}` : "unreachable";
  return m.state || "connecting";
}

/** The folder offered on `machine` for work in `cwd` here: on This Mac `cwd` itself; on another machine its last part
 * under that machine's home (`~/<name>`). */
export function folderNamedOn(cwd: string, machine: string): string {
  if (!machine || machine === LOCAL) return cwd;
  const name = cwd.replace(/\/+$/, "").split("/").pop() || "";
  return name ? `~/${name}` : "~";
}
/** The folder offered for an agent's executor on `machine` (folderNamedOn's, for its own folder). */
export const folderOn = (a: Actor, machine: string): string => folderNamedOn(a.cwd || a.session?.cwd || "", machine);

/** The machines one can be put on, This Mac first (machinesOf's): each its name, its name as said, and what is wrong
 * with reaching it ("" none; machineTrouble's) -- the executor picker's, and a new agent's machine drop-down in a "+"
 * (the Sidebar's). `ago` says a time. */
export function machinesOffered(
  home: { machines?: readonly MachineSeen[] | null },
  ago: (t: number | null | undefined) => string = () => "",
  keep: string | null = null,
): { name: string; label: string; trouble: string }[] {
  // (step 34) a machine added and not used by this home as a client is offered nowhere -- nothing is placed there --
  // but the one something already runs on (`keep`)
  return machinesOf(home)
    .filter((m) => m.used !== false || m.name === keep)
    .map((m) => ({
      name: m.name,
      label: machineLabel(home, m.name),
      trouble: machineTrouble(home, m.name, ago),
    }));
}

/** What the executor picker offers for an agent's executor (../ExecutorPicker.tsx): its head; the Lighthouse instances,
 * this home first (step 34c: each by instance and kind, as the "+" says them) -- each what is wrong with reaching it
 * ("" none), the folder offered there (where its executor is, that folder; else folderOn's), whether its executor is
 * there now; the one picked first and its executor's folder now. */
export interface ExecutorChoices {
  title: string;
  machines: { name: string; label: string; trouble: string; folder: string; now: boolean }[];
  machine: string;
  folder: string;
}
/** The picker's choices for agent `a` whose executor is `x` (executorOf's), over the home's machines; `ago` says a
 * time. */
export function executorChoices(
  home: { machines?: readonly MachineSeen[] | null; home_dir?: string | null },
  a: Actor,
  x: ExecutorAt,
  ago: (t: number | null | undefined) => string = () => "",
): ExecutorChoices {
  const machines = machinesOffered(home, ago, x.machine).map((m) => ({
    ...m,
    label: instanceLabel(home, m.name),
    folder: m.name === x.machine && x.folder ? x.folder : folderOn(a, m.name),
    now: m.name === x.machine,
  }));
  const at = x.machine === LOCAL && x.folder ? tildePath(x.folder, home.home_dir) : x.folder || "";
  return {
    title: `Where ${a.name?.text || "this agent"} runs its commands · now ${instanceName(x.machine)}${at ? ` · ${at}` : ""}`,
    machines,
    machine: x.machine,
    folder: x.folder || "",
  };
}

/** The other apps given to agent `a` of `gname` (Chat's agent section, step 25.4): the open instances of its group that
 * are its own (`agent`), attached to it, in its task, or of an app every agent of the group may use (`isGroupApp`: its
 * manifest's access "group") -- panel-less ones too -- but an executor that is some agent's own (its own is its
 * executor; another's runs that agent's commands, not its). In the home's order. */
export function appsGiven(
  ctx: Ctx,
  gname: string,
  a: Actor,
  isExecutor: (app: string) => boolean,
  isGroupApp: (app: string) => boolean = () => false,
): Schemas["OpenInstance"][] {
  const mine = channelsOf(a);
  const tasked = listViews(ctx.home).tasks.tasked;
  const task = mine.map((c) => tasked[c]).find((t) => t !== undefined);
  return Object.values(ctx.home.instances || {}).filter(
    (i) =>
      i.gatherer === gname &&
      !(i.agent && isExecutor(i.app)) &&
      ((!!i.agent && mine.includes(i.agent)) ||
        (i.attached || []).some((c) => mine.includes(c)) ||
        (task !== undefined && tasked[appItem(i.id)] === task) ||
        isGroupApp(i.app)),
  );
}

/** The agents of the home whose own executor runs on machine `name` (Settings -> Machines' "agents running there"):
 * each {group, channel}. */
export function agentsOn(
  home: { instances?: Record<string, { app: string; gatherer: string; machine?: string; agent?: string }> | null },
  name: string,
  isExecutor: (app: string) => boolean,
): { group: string; channel: string }[] {
  return Object.values(home.instances || {})
    .filter((i) => !!i.agent && (i.machine || LOCAL) === name && isExecutor(i.app))
    .map((i) => ({ group: i.gatherer, channel: i.agent as string }));
}
