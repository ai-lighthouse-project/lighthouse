// An app's backend on another machine (DESIGN.md, step 23, 6 and 7): a process of that machine's supervisor, reached
// through its link -- the platform its client there, as on the home -- in the app's folder there, where the installer
// put it (installer/on_machine.ts: <its Lighthouse folder there>/apps/<name>, Lighthouse's SDK beside it in .lighthouse/sdk),
// on that machine's Python 3 and an environment of its own: nothing of the home's (its paths, its variables) goes
// with it. Its log is there too (<its folder>/log); the platform's own lines about it, the home's (apps/<name>/log.<machine>).
// An app not placed there -- its folder not there, or no manifest in it -- is refused before its backend is started
// (`placedThere`), saying it must be placed first: started, it would end before saying hello.
import { randomBytes } from "node:crypto";
import path from "node:path";
import { AppError } from "../../interfaces/dispatch.ts";
import { appFolderOn, SDK_THERE, type MachinesOffered } from "../../interfaces/machines.ts";
import { folderThere } from "../../shared/folders_there.ts";
import type { SupervisorCalls } from "../../interfaces/services.ts";
import type { Serve } from "./connection.ts";
import { Log, PYTHONS } from "./process.ts";
import { SupervisedProcess } from "./supervised.ts";

/** The app's backend on machine `machine` (module doc). */
export function machineBackend(
  o: { name: string; command: readonly string[]; serve: Serve; calls: string[]; log: string; client: boolean },
  at: { machine: string; there: string; supervisor: SupervisorCalls },
): SupervisedProcess {
  const folder = appFolderOn(at.there, o.name);
  const command = o.command.map((c, i) => (i === 0 && PYTHONS.includes(c) ? "python3" : c));
  return new SupervisedProcess({
    name: o.name,
    folder,
    command,
    serve: o.serve,
    calls: o.calls,
    log: new Log(`${o.log}.${at.machine}`, Infinity),
    logThere: path.posix.join(folder, "log"),
    env: {
      LIGHTHOUSE_APP: o.name,
      PYTHONUNBUFFERED: "1",
      PYTHONPATH: path.posix.join(folder, SDK_THERE),
      PATH: "/usr/local/bin:/usr/bin:/bin",
    },
    supervisor: at.supervisor,
    client: o.client,
  });
}

/** seconds the look for an app's folder on a machine may take */
export const PLACED_WAIT = 30;

/** (step 27.3) App `name`'s data folder on the machine whose Lighthouse folder there is `there`: <its folder there>/data,
 * the machine's own (placeOn never copies one there). */
export const dataFolderOn = (there: string, name: string): string => `${appFolderOn(there, name)}/data`;

/** (step 27.3) The data folders of an app's backends on other machines, for each there: <its folder there>/data, made
 * there the first time it is asked. AppError "gone": the machine not reachable now. */
export class DataThere {
  private readonly machines: () => MachinesOffered | null;
  private readonly made = new Set<string>();

  private readonly appFolder?: (
    app: string,
    machine: string,
    folder: string,
  ) => Promise<{ folder: string; made: boolean }> | null;

  constructor(machines: () => MachinesOffered | null, appFolder?: DataThere["appFolder"]) {
    this.machines = machines;
    this.appFolder = appFolder;
  }

  /** (32.4c) Folder `folder` resolved and made on machine `machine` (shared/folders_there.ts's `folderThere`). */
  async folder(machine: string, folder: string, app?: string): Promise<{ folder: string; made: boolean }> {
    const known = app ? await this.appFolder?.(app, machine, folder) : null;
    return known ?? folderThere(this.machines(), machine, folder);
  }

  async of(name: string, machine: string): Promise<string> {
    const machines = this.machines();
    const seen = machines?.list().find((m) => m.name === machine);
    const sup = machines?.supervisor(machine) ?? null;
    if (!seen?.there || !sup) throw new AppError(`${name}: machine ${machine} can't be reached now`, 503, "gone");
    const folder = dataFolderOn(seen.there, name);
    if (!this.made.has(`${machine}\n${folder}`)) {
      await madeThere(sup, folder);
      this.made.add(`${machine}\n${folder}`);
    }
    return folder;
  }
}

/** (step 27.3) Folder `folder` made on the machine of `sup` where it is not there yet (`mkdir -p`), by a job of its own
 * there. Not made, or not in time: an error, as the machine's. */
export async function madeThere(sup: SupervisorCalls, folder: string): Promise<void> {
  const job = `made-${randomBytes(6).toString("hex")}`;
  await sup.start({
    name: job,
    argv: ["/bin/sh", "-c", 'mkdir -p "$1"', "lighthouse-made", folder],
    env: { PATH: "/usr/local/bin:/usr/bin:/bin" },
    cwd: "/",
    output: "ring",
    restart: "never",
  });
  try {
    const code = await sup.wait(job, PLACED_WAIT);
    if (code !== 0)
      throw new Error(
        code === null ? `making ${folder} did not end in ${PLACED_WAIT} s` : `${folder} could not be made`,
      );
  } finally {
    await sup.stop(job).catch(() => undefined);
    await sup.collect(job).catch(() => null);
  }
}

/** Whether app `name` is placed on the machine of `sup`, whose Lighthouse folder there is `there`: its manifest in its
 * folder there (installer/on_machine.ts's `placeOn` puts it there), looked for by a job of its own there. Not in time,
 * or the job not started: an error, as the machine's. */
export async function placedThere(sup: SupervisorCalls, there: string, name: string): Promise<boolean> {
  const job = `placed-${randomBytes(6).toString("hex")}`;
  await sup.start({
    name: job,
    argv: ["/bin/sh", "-c", 'test -f "$1/app.toml"', "lighthouse-placed", appFolderOn(there, name)],
    env: { PATH: "/usr/local/bin:/usr/bin:/bin" },
    cwd: "/",
    output: "ring",
    restart: "never",
  });
  try {
    const code = await sup.wait(job, PLACED_WAIT);
    if (code === null) throw new Error(`the look for ${name}'s folder there did not end in ${PLACED_WAIT} s`);
    return code === 0;
  } finally {
    await sup.stop(job).catch(() => undefined);
    await sup.collect(job).catch(() => null);
  }
}
