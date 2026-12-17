// Settings' Machines' state (MachinesPage.tsx draws it): the machines (the public machines.list: the home first, each
// reachable or not), what is known of each and the adds and removes under way (the system tier's machines.details and
// machines.jobs, `manage_apps`: the machines service's own work, passed through by the platform), the agents running on
// each (step 25.3: the home's open instances and groups, home.read, and the apps found, apps.list) -- read when the page
// is shown, and again each second while a job runs, until none does. Adding, removing and answering what a job asks
// are the system tier's machines.create, delete and answer. (Step 25's "Trouble") A machine that is down: read again
// every TROUBLE_WATCH ms while shown, tried again now (machines.retry), or handed to a new actor to diagnose
// (diagnose.ts's brief, given as Settings' own message).
import { create } from "zustand";
import { lighthouse } from "../lighthouse";
import { brief, DIAGNOSE, fieldsOf, startOf, type HomeRead } from "./diagnose";
import { hereOf, type Here } from "./lighthouses";
import { createArgs, machinesOf, runningOn, troubled, type Kind } from "./model";
import { LOCAL, type Details, type Found, type Job, type Listed, type Machine, type Server } from "./types";

interface MachinesState {
  machines: Machine[] | null;
  jobs: Job[];
  /** (step 27) the Lighthouse homes started on machines, by machine: read apart (each asked there), never waited on */
  servers: Record<string, Server>;
  /** (step 34) the instances found in each machine's Lighthouse folders (machines.instances), as last looked; null: not
   * looked yet, or a platform that can't say; `looking`: a look under way */
  found: Found[] | null;
  looking: boolean;
  /** (step 34) this machine's Lighthouse folders, as kept (machines.folders "local"); null: not read */
  localFolders: string[] | null;
  /** (step 34) what runs on each of this Lighthouse's instances (lighthouses.ts's hereOf), as last read */
  here: Record<string, Here>;
  /** this Lighthouse instance as its server lists it (the home read's `this_instance`): its alias and its machine */
  own: { name: string; machine: string } | null;
  groups: { name: string; title?: string }[];
  /** why they couldn't be read, or what was just refused */
  error: string;
  /** the add form shown */
  adding: boolean;
  /** (step 27.2) a window opened that the browser would not show as a tab: its address, shown as a link */
  opened: { machine: string; url: string } | null;
  /** (Step 25's "Trouble") the machines being tried again now, and the one whose diagnosing actor is starting */
  retrying: string[];
  diagnosing: string | null;
}

export const useMachines = create<MachinesState>()(() => ({
  machines: null,
  jobs: [],
  servers: {},
  found: null,
  looking: false,
  localFolders: null,
  here: {},
  own: null,
  groups: [],
  error: "",
  adding: false,
  opened: null,
  retrying: [],
  diagnosing: null,
}));
const set = useMachines.setState;

/** How often the page reads again while a job runs, in ms. */
export const WATCH = 1000;
/** (Step 25's "Trouble") and while a machine is down: its state, and when it is tried next, kept current */
export const TROUBLE_WATCH = 5000;
/** how long a machine tried again now is read again for, until that try has ended, in ms */
export const RETRY_WAIT = 20000;
let watching = 0;
let shown = false;

const said = (e: unknown): string => String((e as Error)?.message || e);

/** Everything read again: the machines, what is known of each, the jobs -- and again in WATCH ms while one runs. */
export async function load(): Promise<void> {
  const g = lighthouse();
  void loadServers();
  void loadLocalFolders();
  try {
    const [listed, details, jobs, { running, here, own, groups }] = await Promise.all([
      g.machines.list() as Promise<unknown> as Promise<Listed[]>,
      g.system.machines.details() as Promise<unknown> as Promise<Details[]>,
      g.system.machines.jobs() as Promise<unknown> as Promise<Job[]>,
      agentsRunning(),
    ]);
    const machines = machinesOf(listed || [], details || [], running);
    set({ machines, jobs: jobs || [], here, own, groups });
    startsDone(jobs || []);
    if ((jobs || []).some((j) => j.state === "running")) watch();
    else if (machines.some(troubled)) watch(TROUBLE_WATCH);
  } catch (e) {
    set({ error: `Couldn't read the machines: ${said(e)}` });
  }
}

/** The agents running on each machine (model.ts's runningOn), and (step 34) what runs on each of this Lighthouse's
 * instances (lighthouses.ts's hereOf), read now; none known where they can't be read. */
async function agentsRunning(): Promise<{
  running: Record<string, string[]>;
  here: Record<string, Here>;
  own: { name: string; machine: string } | null;
  groups: MachinesState["groups"];
}> {
  const g = lighthouse();
  try {
    const [home, found] = await Promise.all([
      g.system.home.read({ topics: ["instances", "gatherers", "this_instance"] }) as Promise<unknown> as Promise<
        Parameters<typeof runningOn>[0] &
          Parameters<typeof hereOf>[0] &
          HomeRead & { this_instance?: { name: string; machine: string } | null }
      >,
      g.system.apps.list() as Promise<unknown> as Promise<{ apps?: Parameters<typeof hereOf>[1] }>,
    ]);
    const groups: HomeRead["gatherers"] = home?.gatherers;
    const shareableGroups = (groups ?? []).filter((g) => !g.alone).map(({ name, title }) => ({ name, title }));
    return {
      running: runningOn(home || {}, found?.apps || []),
      here: hereOf(home || {}, found?.apps || []),
      own: home?.this_instance?.name ? { name: home.this_instance.name, machine: home.this_instance.machine } : null,
      groups: shareableGroups,
    };
  } catch {
    return { running: {}, here: {}, own: null, groups: [] };
  }
}

// read again in `ms`, once (the next load sets it again while a job still runs, or a machine is down)
function watch(ms = WATCH): void {
  if (watching || !shown) return;
  watching = window.setTimeout(() => {
    watching = 0;
    void load();
  }, ms);
}

/** The page shown (read, and followed while a job runs) or not (no longer read). */
export function showing(on: boolean): void {
  shown = on;
  if (on) void load();
  else if (watching) {
    window.clearTimeout(watching);
    watching = 0;
  }
}

/** Everything read again, if the page is shown (Settings shown again: its tab come back to). */
export function again(): void {
  if (shown) void load();
}

/** The Lighthouse homes started on machines (step 27), read apart: each is asked on its machine, which may take seconds,
 * and nothing else waits for it. Not read: none shown (an older platform has no such call). */
async function loadServers(): Promise<void> {
  try {
    const got = (await lighthouse().system.machines.servers()) as unknown as Server[];
    set({ servers: Object.fromEntries((got || []).map((s) => [s.machine, s])) });
  } catch {
    // (none shown)
  }
}

/** A window onto the Lighthouse home on machine `name` (step 27.2): opened (machines.connect), then shown -- in the
 * desktop app a window of its own, in a browser a tab; the browser refusing a tab, its address kept to show as a
 * link. Refused: said. */
export async function connect(name: string): Promise<void> {
  try {
    const got = (await lighthouse().system.machines.connect(name)) as unknown as { url: string };
    const shown = window.open(`${got.url}/`, "_blank");
    set({ error: "", opened: shown ? null : { machine: name, url: `${got.url}/` } });
  } catch (e) {
    set({ error: `Couldn't connect to Lighthouse on ${name}: ${said(e)}` });
  }
}

/** A Lighthouse home started on machine `name` (step 27): its job started, followed from then on. Refused: said. */
export async function serve(name: string): Promise<void> {
  try {
    await lighthouse().system.machines.serve(name);
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't start Lighthouse on ${name}: ${said(e)}` });
  }
  await load();
}

/** The Lighthouse home started on machine `name` stopped: its job started. */
export async function unserve(name: string): Promise<void> {
  try {
    await lighthouse().system.machines.unserve(name);
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't stop Lighthouse on ${name}: ${said(e)}` });
  }
  await load();
}

/** (step 27.3) This machine lent to the Lighthouse home on machine `name` (machines.lend): its job started, followed
 * from then on. Refused: said. */
export async function lend(name: string): Promise<void> {
  try {
    await lighthouse().system.machines.lend(name);
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't let Lighthouse on ${name} run apps here: ${said(e)}` });
  }
  await load();
}

/** (step 27.3) This machine taken back from the Lighthouse home on machine `name` (machines.unlend): what it ran here
 * ended at once, the rest a job. Refused: said. */
export async function unlend(name: string): Promise<void> {
  try {
    await lighthouse().system.machines.unlend(name);
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't take this machine back from Lighthouse on ${name}: ${said(e)}` });
  }
  await load();
}

/** A machine added, as the form says: its job started (followed from then on), the form closed. Refused: said. */
export async function add(kind: Kind, values: Record<string, string>): Promise<boolean> {
  const [name, k, options] = createArgs(kind, values);
  try {
    await lighthouse().system.machines.create(name, k, options);
    set({ error: "", adding: false });
    await load();
    return true;
  } catch (e) {
    set({ error: `Couldn't add ${name}: ${said(e)}` });
    return false;
  }
}

/** A machine removed: one Lighthouse added by kind, with what adding it made (its job started); (step 34) any other, no
 * longer reached (machines.remove), nothing on it taken away. */
export async function remove(name: string, made = true): Promise<void> {
  try {
    if (made) await lighthouse().system.machines.delete(name);
    else await lighthouse().machines.remove(name);
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't remove ${name}: ${said(e)}` });
  }
  await load();
}

/** What job `job` asks, answered: copy into the folder there, into another (`folder`, a full path there), or not. */
export async function answer(job: string, choice: "into" | "other" | "skip", folder?: string): Promise<void> {
  try {
    await lighthouse().system.machines.answer(job, choice, folder ? { folder } : {});
    set({ error: "" });
  } catch (e) {
    set({ error: said(e) });
  }
  await load();
}

/** (Step 25's "Trouble") Machine `name`'s link tried again now (machines.retry), then read again until that try has
 * ended -- its tries counted on and its next try set, or it is up -- or RETRY_WAIT ms on. Refused: said. */
export async function retry(name: string): Promise<void> {
  const of = () => useMachines.getState().machines?.find((m) => m.name === name);
  const before = of()?.tries ?? 0;
  set({ retrying: [...useMachines.getState().retrying, name], error: "" });
  try {
    await lighthouse().system.machines.retry(name);
    const end = Date.now() + RETRY_WAIT;
    while (Date.now() < end) {
      await load();
      const m = of();
      if (!m || m.state === "reachable" || (m.next && (m.tries ?? 0) > before)) break;
      await new Promise((ok) => setTimeout(ok, 500));
    }
  } catch (e) {
    set({ error: `Couldn't try ${name} again: ${said(e)}` });
  } finally {
    set({ retrying: useMachines.getState().retrying.filter((x) => x !== name) });
  }
}

/** (Step 25's "Trouble") Machine `name` handed to a new actor to find what's wrong and fix it: an actor on its own (in
 * no folder) under the group the list head's "+" would pick, in Lighthouse's home folder, on the default harness --
 * agents.create -- given diagnose.ts's brief as Settings' own message (agents.send's `said`: its kind "diagnose",
 * not the user's words), and shown. Refused, or none can start on its own here: said. */
export async function diagnose(name: string): Promise<void> {
  const all = useMachines.getState().machines || [];
  const m = all.find((x) => x.name === name);
  if (!m) return;
  const g = lighthouse().system;
  set({ diagnosing: name, error: "" });
  try {
    const here = all.find((x) => x.local)?.home || null; // (Lighthouse's home folder: This Mac's `home`)
    const where = startOf((await g.home.read()) as unknown as HomeRead, here);
    if (!where) {
      set({ error: `Couldn't start an agent to diagnose ${name}: this home can't start an agent on its own.` });
      return;
    }
    const s = (await g.agents.create(where.group, { cwd: where.cwd, alone: true })) as unknown as {
      session_id: string;
      gatherer: string;
    };
    // (the system tier's send, a first party app's with `chat`, takes the app's own message as `said`)
    const said = { kind: DIAGNOSE, fields: fieldsOf(m), by_user: false };
    await g.agents.send(s.session_id, brief(m, all), { said, group: s.gatherer });
    await g.layout.show(s.gatherer, s.session_id, { focus: true });
  } catch (e) {
    set({ error: `Couldn't start an agent to diagnose ${name}: ${said(e)}` });
  } finally {
    set({ diagnosing: null });
  }
}

/** The add form shown, or closed. */
export const openForm = (on: boolean): void => set({ adding: on, error: "" });

// ---- (step 34) Lighthouses: the instances found, and the machines this home uses as clients

let lookAgain = false;

/** Each machine's Lighthouse folders looked through now (machines.instances: reading only). */
export async function look(afterJob = false): Promise<void> {
  if (useMachines.getState().looking) {
    lookAgain ||= afterJob;
    return;
  }
  set({ looking: true, error: "" });
  try {
    const got = (await lighthouse().system.machines.instances()) as unknown as Found[];
    if (!lookAgain) set({ found: Array.isArray(got) ? got : null });
  } catch (e) {
    if (!lookAgain) set({ found: null, error: `Couldn't look for instances: ${said(e)}` });
  } finally {
    const repeat = lookAgain;
    lookAgain = false;
    set({ looking: false });
    if (repeat) void look();
  }
}

/** Machine `name` used by this home as a client from now on, or no longer (machines.use / unuse). Refused: said. */
export async function use(name: string, used: boolean): Promise<void> {
  try {
    await (used ? lighthouse().system.machines.use(name) : lighthouse().system.machines.unuse(name));
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't ${used ? "start a client on" : "stop the client on"} ${name}: ${said(e)}` });
  }
  await load();
}

/** Machine `name`'s Lighthouse folders said (none: the defaults again); `local`: this one's. Refused: said. */
export async function setFolders(name: string, folders: string[]): Promise<void> {
  try {
    await lighthouse().system.machines.folders(name, { folders });
    set({ error: "" });
  } catch (e) {
    set({ error: `Couldn't keep ${name}'s Lighthouse folders: ${said(e)}` });
  }
  await load();
}

/** This machine's Lighthouse folders, as kept, read apart; a platform that can't say: none shown (the defaults). */
async function loadLocalFolders(): Promise<void> {
  try {
    const got = (await lighthouse().system.machines.folders("local", {})) as unknown as string[];
    set({ localFolders: Array.isArray(got) ? got : null });
  } catch {
    // (the defaults shown)
  }
}

// ---- (step 34) the starts asked on Lighthouses: what each runs said first, then started -- only on the user's click

/** A start asked: a new server on `machine` (its home `folder`), the server found stopped at `path`, or this machine a
 * client of the server found at `path` (in `folder`). */
export interface StartAsk {
  what:
    | "server"
    | "found"
    | "client"
    | "prepare-move"
    | "prepare-client"
    | "switch-move"
    | "abort-move"
    | "stage-replicas"
    | "client-connect"
    | "client-direct"
    | "client-copy"
    | "client-copy-direct"
    | "client-add-groups"
    | "client-upgrade"
    | "client-disconnect"
    | "client-unlist";
  machine: string;
  path?: string;
  folder?: string;
  port?: number;
  client?:
    | { id: string; server: string; name: string; reach: string; replace: boolean }
    | { groups: string[]; id?: string; name?: string; replace?: boolean };
}
/** What it would run, for the confirmation (machines.starting): the machine, the folder, the port, the exact command. */
export interface Planned {
  what: string;
  machine: string;
  folder: string;
  port: number | null;
  command: string;
}

const startOptions = (a: StartAsk) => ({
  ...(a.path ? { path: a.path } : {}),
  ...(a.folder ? { folder: a.folder } : {}),
  ...(a.port ? { port: a.port } : {}),
  ...(a.client ? { client: a.client } : {}),
});

/** What starting it would run, running nothing; refused: said, and null. */
export async function plan(a: StartAsk): Promise<Planned | null> {
  try {
    const got = (await lighthouse().system.machines.starting(a.what, a.machine, startOptions(a))) as unknown as Planned;
    set({ error: "" });
    return got;
  } catch (e) {
    set({ error: `Can't start it: ${said(e)}` });
    return null;
  }
}

export interface ServerMoveStatus {
  available: boolean;
  ready: boolean;
  can_resume?: boolean;
  can_cancel?: boolean;
  can_stage?: boolean;
  can_prepare?: boolean;
  copy_progress?: { ready: number; total: number; transferring?: Record<string, number> };
  why: string;
  standbys: { name: string; machine: string; folder: string; client?: boolean }[];
}

export async function serverMoveStatus(name: string): Promise<ServerMoveStatus> {
  return (await lighthouse().system.machines.starting(
    "move-status",
    LOCAL,
    name ? { path: name } : {},
  )) as unknown as ServerMoveStatus;
}

let started = false;
/** It started, as planned and confirmed (machines.start): its job followed; once done, the folders looked at again. */
export async function begin(a: StartAsk): Promise<void> {
  try {
    await lighthouse().system.machines.start(a.what, a.machine, startOptions(a));
    set({ error: "" });
    started = true;
  } catch (e) {
    set({ error: `Couldn't start it: ${said(e)}` });
  }
  await load();
}

/** (load's) A start done since it was asked: the folders looked through again, to show what it made. */
function startsDone(jobs: Job[]): void {
  if (started && !jobs.some((j) => j.state === "running")) {
    started = false;
    set({ found: null });
    void look(true);
  }
}

/** A Lighthouse page this machine serves opened (layout.open_lighthouse): the one `folder` serves, in the desktop app or the
 * browser (`url` in a browser's new tab). Refused: said. */
export async function openLighthouse(folder: string, where: "desktop" | "browser", url: string | null): Promise<void> {
  try {
    const got = (await lighthouse().system.layout.openLighthouse(folder, where, url ? { url } : {})) as unknown as {
      opened?: boolean;
      why?: string;
    };
    set({ error: got.opened ? "" : `Couldn't open it: ${got.why || "refused"}` });
  } catch (e) {
    set({ error: `Couldn't open it: ${said(e)}` });
  }
}
