// An app as the host holds it (apps.ts's): its manifest, and its backends once started -- the home's, and (step 23)
// one on each other machine an instance of it runs on -- each started the first time it is needed: a process of the
// supervisor the platform runs under (backends/supervised.ts's `backendProcess`), refused where it runs under none
// (DESIGN.md, "Step 15b", step 5: the platform starts no process itself; NO_SUPERVISOR); on another machine, that
// machine's supervisor's (backends/on_machine.ts), refused while it is unreachable, saying so -- and (step 27.3) placed
// there first where it is not yet, once (Starts' `place`: the installer's, an app the home installed, on a machine it
// lists; two opens at once share one placing), as an agent's executor is (agents/starts.ts). (Step 28) An app that
// connected is started by no one here: its backend is its connection (backends/dialed.ts), whichever it has now.
//
// Its installed code (`code`: the installer's, as it was found) is what its home backend is labelled with as it starts,
// and what one found running is checked against (backends/supervised.ts's INSTALLED). Its app gone or found changed
// (apps.ts's `find`), what it runs is stopped (`stopsOf`): each backend it holds, and -- where it holds none of the
// home's, its app gone or its code another -- the process a platform before this one left running, by its name.
import path from "node:path";
import type { Manifest } from "@lighthouse/protocol";
import type { HostedApp, Instance } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { LOCAL, notClient, type MachinesOffered } from "../interfaces/machines.ts";
import { NO_SUPERVISOR, type SupervisorCalls } from "../interfaces/services.ts";
import { Backend, type Served } from "./backends/backend.ts";
import type { Serve } from "./backends/connection.ts";
import { panelRefusal } from "../shared/panels_there.ts";
import { machineBackend, placedThere } from "./backends/on_machine.ts";
import { environment, type BackendProcess } from "./backends/process.ts";
import { backendProcess, stopLeft } from "./backends/supervised.ts";
import type { Lighthouse } from "./lighthouses.ts";
import { runsThere } from "./tools_there.ts";

/** An app the host found: its manifest, and its backends once started. */
export class Hosted implements HostedApp {
  readonly manifest: Manifest;
  /** its installed code, as found (the installer's: its commit, or its files' hash); null: none recorded */
  readonly code: string | null;
  app: Backend | null = null;
  starting: Promise<Backend> | null = null;
  failed: string | null = null;
  /** its home backend being stopped with none started in its place yet (`stopHome`): a start waits for it */
  stopping: Promise<void> | null = null;
  /** (step 23) its backends on other machines, by machine */
  readonly on = new Map<string, Backend>();
  /** (step 27.3) it being placed on a machine now, by machine: one placing that every open there waits on */
  readonly placing = new Map<string, Promise<unknown>>();

  constructor(manifest: Manifest, code: string | null = null) {
    this.manifest = manifest;
    this.code = code;
  }

  /** whether it is the app found now: the same manifest, the same installed code */
  same(manifest: Manifest, code: string | null): boolean {
    return code === this.code && JSON.stringify(manifest) === JSON.stringify(this.manifest);
  }

  /** each backend of its running: the home's, and those on other machines */
  backends(): Backend[] {
    return [...(this.app ? [this.app] : []), ...this.on.values()];
  }
}

/** What app `h` runs, stopped -- its app gone (`gone`), or found changed, its installed code now `code` (module doc) --
 * each stop, its failure its own. `sup`: the home's supervisor (none: no process left running to stop). */
export function stopsOf(h: Hosted, gone: boolean, code: string | null, sup: SupervisorCalls | null): Promise<void>[] {
  const out = h.backends().map((b) => b.stop().catch(() => {}));
  if (h.starting)
    out.push(h.starting.then((b) => b.stop()).catch(() => {})); // (stopped once it is up)
  else if (!h.app && sup !== null && (gone || code !== h.code)) out.push(stopLeft(sup, h.manifest.name));
  return out;
}

/** App `h`'s home backend stopped, the app kept: started afresh the next time it is needed, once this one has ended
 * (its process has the app's one name: backends/supervised.ts's `processOf`). */
export function stopHome(h: Hosted): Promise<void> {
  const b = h.app;
  if (!b) return h.stopping ?? Promise.resolve();
  h.app = null;
  const done = b
    .stop()
    .catch(() => {})
    .finally(() => {
      if (h.stopping === done) h.stopping = null;
    });
  h.stopping = done;
  return done;
}

/** What starting an app's backend needs of the host. */
export interface Starts {
  /** what the app's backend asks, served -- (step 27.3) one on machine `machine` (none: the home's) */
  serve(name: string, machine?: string): Serve;
  /** the calls the platform serves the app's backend */
  calls(name: string): string[];
  /** a file its answer names, checked */
  served(name: string): Served;
  appsFolder: string;
  sdk: string | null;
  supervisor: SupervisorCalls | null;
  machines: MachinesOffered | null;
  /** told each time a backend of the home's comes up for the app (the desktop app's link handed it: native_pages.ts) */
  started?: (name: string, b: Backend) => void;
  /** (step 28) app `name`'s process if it is one that connected (connected.ts) -- whichever connection it has, none
   * while it is not running -- else null: its backend is that, never a process started */
  dialed?: (name: string) => BackendProcess | null;
  /** (step 27.3) app `name` placed on machine `machine` (the installer's `place`: its folder copied there, the SDK
   * beside it) -- an app the home installed, on a machine it lists; none: an app not there is refused, as before */
  place?: (name: string, machine: string) => Promise<unknown>;
  /** (step 43, I5b) the Lighthouse instance that owns open app instance `id`, where another: its backend runs there
   * alone, none started here (tools_there.ts's `runsThere`) */
  elsewhere?: (id: string) => Lighthouse | null;
}

/** App `h`'s backend, started the first time it is needed -- for instance `on`, the one on the machine it runs on.
 * AppError: none, or it failed to start; another machine's unreachable now, or the platform under no supervisor
 * ("gone", saying so). */
/** (step 25.3) An instance closed whose backend could not be had (`err`): one on another machine, unreachable or listed
 * no more ("gone"), is closed all the same -- what ran for it there is that machine's -- said; else `err` thrown. */
export function closedElsewhere(instance: Instance, err: unknown, say: (line: string) => void): void {
  if (!(err instanceof AppError && err.kind === "gone" && instance.machine && instance.machine !== LOCAL)) throw err;
  say(`platform: ${instance.app} on ${instance.machine} not told ${instance.id} closed: ${err.message}`);
}

export function backendOf(h: Hosted, s: Starts, on: Pick<Instance, "machine"> | null = null): Promise<Backend> {
  const there = on && "id" in on ? (s.elsewhere?.(String(on.id)) ?? null) : null;
  if (there) return Promise.reject(runsThere(h.manifest.label, there));
  const dialed = s.dialed?.(h.manifest.name) ?? null;
  if (dialed) return Promise.resolve((h.app ??= new Backend(h.manifest.name, dialed, s.served(h.manifest.name))));
  if (on?.machine && on.machine !== LOCAL) return backendOn(h, s, on.machine);
  const m = h.manifest;
  const name = m.name;
  if (h.stopping) return h.stopping.then(() => backendOf(h, s, on));
  if (h.app) return Promise.resolve(h.app);
  if (h.failed) return Promise.reject(new AppError(`${name}'s backend failed to start: ${h.failed}`, 502));
  if (h.starting) return h.starting;
  if (!m.backend.command.length) {
    if (!m.backend.python) return Promise.reject(new AppError(`${name}: has no backend`, 404));
    h.failed =
      `its backend is in the platform's own process ([backend] python = ${JSON.stringify(m.backend.python)}), ` +
      "which this platform no longer runs: give it a process of its own ([backend] command)";
    return Promise.reject(new AppError(`${name}'s backend failed to start: ${h.failed}`, 502));
  }
  if (s.supervisor === null)
    return Promise.reject(new AppError(`${name}'s backend can't be started: ${NO_SUPERVISOR}`, 503, "gone"));
  const proc = backendProcess(
    {
      name,
      folder: m.folder as string,
      command: m.backend.command,
      serve: s.serve(name),
      calls: s.calls(name),
      env: environment(name, m.folder as string, s.sdk),
      log: path.join(s.appsFolder, name, "log"),
      client: !!m.capabilities.processes,
      installed: () => h.code,
    },
    s.supervisor,
  );
  proc.label = m.label;
  const b = new Backend(name, proc, s.served(name));
  h.starting = b.start().then(
    () => {
      h.starting = null;
      h.app = b;
      try {
        s.started?.(name, b);
      } catch {
        // (told or not, it is up)
      }
      return b;
    },
    (err) => {
      h.starting = null;
      void b.stop(); // (its process stopped: started afresh on the next need)
      throw err;
    },
  );
  return h.starting;
}

/** (step 27.3) App `h` placed on machine `machine` by `place`, where it is not yet: one placing at a time there, which
 * opens at once wait on together. AppError 409: placing failed, saying why -- not tried again until the next open. */
async function placeOnce(h: Hosted, place: NonNullable<Starts["place"]>, machine: string): Promise<void> {
  let going = h.placing.get(machine);
  if (!going) {
    going = place(h.manifest.name, machine).finally(() => h.placing.delete(machine));
    h.placing.set(machine, going);
  }
  try {
    await going;
  } catch (err) {
    const why = err instanceof Error ? err.message : String(err);
    throw new AppError(`${h.manifest.label} could not be placed on machine ${machine}: ${why}`, 409);
  }
}

/** (step 23) App `h`'s backend on machine `machine`, started the first time it is needed there. AppError "gone": the
 * machine unreachable now -- saying so -- or not one this home reaches; started again on the next need once it is
 * back, its process there attached again. Not placed there (on_machine.ts's `placedThere`): placed first, where the
 * host can place (placeOnce); else AppError 409. (32.4a) An app with a panel on a machine it can't run on (a
 * backend-only client, or a client with no window: shared/panels_there.ts's `panelRefusal`): AppError 403, saying why. */
async function backendOn(h: Hosted, s: Starts, machine: string): Promise<Backend> {
  const m = h.manifest;
  const name = m.name;
  const machines = s.machines;
  const why =
    machines === null ? `machine ${machine}: this platform reaches no machines` : machines.unreachable(machine);
  if (why !== null) throw new AppError(`${m.label}: ${why}`, 503, "gone");
  const had = h.on.get(machine);
  if (had) return had;
  const seen = (machines as MachinesOffered).list().find((x) => x.name === machine);
  if (seen?.used === false) throw new AppError(`${m.label}: ${notClient(machine)}`, 403); // (step 34: what runs runs on)
  const sup = (machines as MachinesOffered).supervisor(machine);
  if (!seen?.there || sup === null)
    throw new AppError(`${m.label}: machine ${machine} has said no folder yet`, 503, "gone");
  let placed: boolean;
  let refused: string | null;
  try {
    refused = await panelRefusal(m, machine, { client: seen.client === true, there: seen.there, sup });
    placed = refused === null && (await placedThere(sup, seen.there, name));
  } catch (err) {
    throw new AppError(`${m.label}: machine ${machine}: ${(err as Error)?.message ?? String(err)}`, 503, "gone");
  }
  if (refused !== null) throw new AppError(refused, 403); // (32.4a: an app with a panel, on a backend-only client)
  if (!placed && s.place) await placeOnce(h, s.place, machine);
  else if (!placed)
    throw new AppError(`${m.label} is not on machine ${machine} yet: place it there first (apps.place)`, 409);
  if (h.on.get(machine)) return h.on.get(machine) as Backend; // (started there meanwhile)
  const proc = machineBackend(
    {
      name,
      command: m.backend.command,
      serve: s.serve(name, machine),
      calls: s.calls(name),
      log: path.join(s.appsFolder, name, "log"),
      client: !!m.capabilities.processes,
    },
    { machine, there: seen.there, supervisor: sup },
  );
  proc.label = m.label;
  const b = new Backend(name, proc, s.served(name));
  h.on.set(machine, b);
  try {
    await b.start();
  } catch (err) {
    h.on.delete(machine);
    void b.stop();
    throw err;
  }
  return b;
}
