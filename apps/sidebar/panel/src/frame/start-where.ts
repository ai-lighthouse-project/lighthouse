// WHERE A NEW AGENT RUNS (DESIGN.md "Step 34", 34b): a "+" line's two picks, as each start carries them -- the
// instance it runs on (`machine`: this home's own, or a full client of it) and, where it is not that one, the instance
// its commands run on (`commands`: this home's, or any client it uses, backend-only ones too) -- turned into
// agents.create's `machine`, `folder` and `commands_on`, and said in a start box's head -- and (2026-12-16) the folder
// its Where says, put where it goes (pickedStart).
import { ago } from "@lighthouse/ui/format";
import { folderNamedOn, LOCAL, machinesOffered } from "@lighthouse/ui/home/executors";
import { instanceName, peerLaunch, peerLaunches } from "@lighthouse/ui/home/instances";

import { state } from "../page/state";
import { browseFrom } from "./browse";

/** Where a new agent runs (`machine`; none: this home) and its commands run (`commands`; none: where it runs). */
export interface StartWhere {
  machine?: string;
  commands?: string;
  /** (1.28) the folder on `commands`'s machine its commands' executor opens at, as a start box's Browse… picked it */
  commandsFolder?: string;
  /** (2026-12-16) on a full client `machine`, the folder there its run starts in, as its Where said it (none: the
   * folder here's last part under the home there) */
  runFolder?: string;
}

/** (2026-12-16) Where a "+" line's start works -- the folder its Where says (`p.dir`; none said: `local`, the place's
 * folder here, as ever) put where it goes: on This Lighthouse, or another Lighthouse of this server it runs on, the
 * folder it starts in (`cwd`); on a full client it runs on, its folder there (`runFolder`), the agent's own here `local`;
 * on a machine its commands alone run on, the folder its commands' executor opens at there (`commandsFolder`), the
 * agent itself starting here in `local`. */
export function pickedStart(p: StartWhere & { dir?: string }, local: string): { cwd: string; where: StartWhere } {
  const where = whereOf(p);
  if (p.dir === undefined) return { cwd: local, where };
  if (where.machine && peerLaunch(where.machine)) return { cwd: p.dir, where };
  if (where.machine) return { cwd: local, where: { ...where, runFolder: p.dir } };
  if (where.commands) return { cwd: local, where: { ...where, commandsFolder: p.dir } };
  return { cwd: p.dir, where };
}

/** The picks of a line (AgentPicked's, or none) as a start's StartWhere: only what differs from the defaults. */
export function whereOf(p: StartWhere | null | undefined): StartWhere {
  const machine = p?.machine && p.machine !== LOCAL ? p.machine : undefined;
  const commands = p?.commands && p.commands !== (machine ?? LOCAL) ? p.commands : undefined;
  return { ...(machine ? { machine } : {}), ...(commands ? { commands } : {}) };
}

/** agents.create's arguments for `where`, an agent started in `cwd` here: its run on `machine` (a full client), at
 * `cwd`'s last part there; its commands on `commands_on` where they are not where it runs. */
export function createArgs(
  where: StartWhere,
  cwd: string,
): { machine?: string; folder?: string; commands_on?: string; commands_folder?: string } {
  const { machine, commands } = whereOf(where);
  const folder = where.commandsFolder && commands ? where.commandsFolder : undefined;
  return {
    ...(machine
      ? { machine, folder: peerLaunch(machine) ? cwd : (where.runFolder ?? folderNamedOn(cwd, machine)) }
      : {}),
    ...(commands ? { commands_on: commands } : {}),
    ...(folder ? { commands_folder: folder } : {}),
  };
}

/** What a start box's head says of `where`: " · on mac-client", " · its commands on box", both; "" for this home. */
export function whereWords(where: StartWhere): string {
  const { machine, commands } = whereOf(where);
  const label = state.home && peerLaunches(state.home).find((peer) => peer.name === machine)?.label;
  return (
    (machine ? ` · on ${label || instanceName(machine)}` : "") +
    (commands ? ` · its commands on ${instanceName(commands)}` : "")
  );
}

/** The machines a start box's picker offers, as machines.list offers them (This Mac first). */
export const machinesWire = () =>
  (state.home ? machinesOffered(state.home, ago) : []).map((m) => ({
    value: m.name,
    label: m.label,
    trouble: m.trouble,
  }));

/** The start where a start box's machine pick and folder put it: the machine its commands run on (`commands`) when
 * it is not this one; the folder there (`commandsFolder`, the one browsed to, sent as commands_folder). A pick of this
 * machine, or none, is where the start already is. */
export function pickedWhere(picked: string | undefined, folder: string | undefined, where: StartWhere): StartWhere {
  if (picked === undefined) return where; // (no picker: the start as the line made it)
  if (picked === LOCAL) return { ...where, commands: undefined, commandsFolder: undefined }; // (an explicit This Mac)
  return { ...where, commands: picked, ...(folder ? { commandsFolder: folder } : {}) };
}

/** The machine picker and Browse… of a start box, for a start on `machine` (none: This Mac): the picker's machines as
 * machines.list offers them, the machine it shows picked (`shown`, else This Mac), and the home folder Browse… walks there
 * (this home's on This Mac; "~" on another machine; none for another Lighthouse of this server). */
export function pickerWire(shown: string | undefined, machine: string | undefined) {
  return {
    machine: shown || LOCAL,
    machines: machinesWire(),
    browse: browseFrom(machine),
    // each machine's home folder there, for Browse… when it is picked (this home's for This Mac; none for a peer)
    homes: Object.fromEntries(machinesWire().map((m) => [m.value, browseFrom(m.value)])),
  };
}

/** The picker of a start box that starts where `shown` says (none: This Mac). A run on another Lighthouse (a peer, or a
 * full client the line picked) keeps its own folder and where its commands run: no picker. */
export function pickerFor(shown: string | undefined) {
  if (peerLaunch(shown)) return NO_PICKER;
  return pickerWire(shown, shown);
}
/** No picker: the start is where the line made it. */
export const NO_PICKER = { machine: undefined, machines: [], browse: "", homes: {} };

/** The machine a start box picked when it is not this one (none: this one). */
export const remoteMachine = (picked?: string): string | undefined => (picked && picked !== LOCAL ? picked : undefined);

/** The folder a start runs in: on a remote pick the typed folder is the folder THERE (its commands' executor's), so the
 * agent itself starts in `local` here; on This Mac, the typed one as before. */
export function startDir(picked: string | undefined, typed: string, local: string): string {
  return remoteMachine(picked) ? local : typed;
}

/** The picker of a "+" line's start: none where the line runs it on another Lighthouse, else where its commands run. */
export const linePicker = (where: StartWhere) => (whereOf(where).machine ? NO_PICKER : pickerFor(where.commands));

/** A start box's Browse… for a start on another Lighthouse of this server (`machine`; none, or another: nothing): its
 * folders there, from its home there, listed for a start in `group` (`alone`: on its own) -- as its launch is checked. */
export const peerBrowse = (machine: string | undefined, group: string, alone: boolean) =>
  peerLaunch(machine) && group
    ? { browse: "~", machine, homes: { [machine as string]: "~" }, scope: { group, ...(alone ? { alone } : {}) } }
    : {};
