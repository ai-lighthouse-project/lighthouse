// A WINDOW ONTO A MAIN (DESIGN.md, "Step 27", 2), as this home opens one: machines.connect {name} -> {machine, url,
// folder} -- the Lighthouse home started on machine `name` (the machines service's `servers`: 27.1) running, its window
// started as a process of this home's supervisor, `platform.mjs --window <folder>` (connections/http/window.ts), in
// <home>/windows/<name>/ with what it is told there (window.json: the main's page port on that machine, the machine's
// supervisor socket on this home) -- restarted by the supervisor if it dies, given a supervisor token of its own that
// may connect, so its connections to the main go through the machine's link as that client. Its address is read back
// from its folder (run/address.json). One already open onto the same main is answered as it is.
// machines.disconnect {name}: its process stopped.
//
// No process is started here: the supervisor starts it (DESIGN.md, "Step 15b", step 5).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { AppError } from "../interfaces/dispatch.ts";
import type { SupervisorCalls } from "../interfaces/services.ts";
import { Home, writeJson } from "../shared/home_folder.ts";

export const WINDOWS = "windows";
/** seconds a window has to say its address once started */
export const START_WAIT = 30;
/** the supervisor's name of the window onto machine `machine` */
export const jobOf = (machine: string): string => `window-${machine}`;

type Row = Record<string, unknown>;

export interface WindowsParts {
  /** the home's own supervisor (null: the platform runs under none) */
  home: SupervisorCalls | null;
  /** the home's folder */
  folder: string;
  /** why machine `name` can't be reached now (null: it can) */
  unreachable(name: string): string | null;
  /** the Lighthouse homes started on machines, as the machines service says them (`servers`) */
  servers(): Promise<Row[]>;
  /** what runs the platform: node and its bundle (the platform's own, by default) */
  command?: string[];
  /** ms between two looks for a started window's address */
  tick?: number;
}

/** What a window is told (connections/http/window.ts's WindowSpec). */
interface Spec {
  machine: string;
  port: number;
  socket: string;
}

const folderOf = (p: WindowsParts, name: string): string => path.join(p.folder, WINDOWS, name);
const addressOf = (folder: string): string => path.join(folder, "run", "address.json");

function readJson(file: string): Row | null {
  try {
    const got = JSON.parse(fs.readFileSync(file, "utf8")) as unknown;
    return got && typeof got === "object" ? (got as Row) : null;
  } catch {
    return null;
  }
}

/** The window onto machine `name`'s Lighthouse, open -> {machine, url, folder} (module doc). AppError: no supervisor
 * here, the machine unreachable, no home started there or not running, or the window not up in time. */
export async function connect(
  p: WindowsParts,
  name: string,
): Promise<{ machine: string; url: string; folder: string }> {
  const sup = p.home;
  if (!sup) throw new AppError("Lighthouse here runs under no supervisor, so it can start no window", 503);
  const why = p.unreachable(name);
  if (why !== null) throw new AppError(why, 503);
  const server = (await p.servers()).find((s) => s.machine === name);
  if (!server)
    throw new AppError(`Lighthouse has started no home on ${name}: start one first (Settings, Machines)`, 404);
  if (server.state !== "running")
    throw new AppError(`Lighthouse's home on ${name} is ${String(server.state)}: start it again first`, 409);
  const folder = folderOf(p, name);
  fs.mkdirSync(folder, { recursive: true, mode: 0o700 });
  const spec: Spec = { machine: name, port: Number(server.port), socket: new Home(p.folder).machineSocket(name) };
  const job = jobOf(name);
  const running = (await sup.list()).find((x) => x.name === job);
  const kept = readJson(path.join(folder, "window.json"));
  const had = readJson(addressOf(folder));
  const same = !!kept && kept.port === spec.port && kept.socket === spec.socket;
  if (running?.state === "running" && same && had && typeof had.url === "string")
    return { machine: name, url: had.url, folder };
  writeJson(path.join(folder, "window.json"), spec);
  fs.rmSync(addressOf(folder), { force: true });
  if (running) await ended(sup, job);
  const command = p.command ?? [process.execPath, process.argv[1]];
  await sup.start({
    name: job,
    argv: [...command, "--window", folder],
    env: { PATH: process.env.PATH || "/usr/local/bin:/usr/bin:/bin", HOME: os.homedir() },
    cwd: folder,
    output: "log",
    log: path.join(folder, "window.log"),
    restart: "always",
    client: true,
    connect: true,
    labels: { kind: "window", machine: name },
  });
  const deadline = Date.now() + START_WAIT * 1000;
  while (Date.now() < deadline) {
    const got = readJson(addressOf(folder));
    if (got && typeof got.url === "string") return { machine: name, url: got.url, folder };
    await new Promise((ok) => setTimeout(ok, p.tick ?? 100));
  }
  let said = "";
  try {
    said = fs.readFileSync(path.join(folder, "window.log"), "utf8").trim().split("\n").slice(-3).join(" ");
  } catch {
    // (none)
  }
  throw new AppError(`the window onto ${name} did not start in ${START_WAIT} s${said ? `: ${said}` : ""}`, 503);
}

/** Process `job` stopped, waited for until it has exited (its ports let go of, so the next takes them again), and
 * forgotten. */
async function ended(sup: SupervisorCalls, job: string): Promise<void> {
  await sup.stop(job, 5).catch(() => undefined);
  await sup.wait(job, 10).catch(() => null);
  await sup.collect(job).catch(() => null);
}

/** The window onto machine `name` closed: its process stopped. -> whether one was open. */
export async function disconnect(p: WindowsParts, name: string): Promise<boolean> {
  const sup = p.home;
  if (!sup) return false;
  const job = jobOf(name);
  const running = (await sup.list()).find((x) => x.name === job);
  if (!running) return false;
  await ended(sup, job);
  fs.rmSync(addressOf(folderOf(p, name)), { force: true });
  return true;
}

/** The windows open, as their folders say: {machine, url}. */
export function windowsOpen(folder: string): { machine: string; url: string }[] {
  const out: { machine: string; url: string }[] = [];
  let names: string[];
  try {
    names = fs.readdirSync(path.join(folder, WINDOWS));
  } catch {
    return out;
  }
  for (const name of names.sort()) {
    const got = readJson(addressOf(path.join(folder, WINDOWS, name)));
    if (got && typeof got.url === "string") out.push({ machine: name, url: got.url });
  }
  return out;
}
