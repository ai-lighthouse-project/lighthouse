// The windows onto Lighthouse homes on other machines (DESIGN.md, "Step 27", 2) that this home has open: each a platform
// of this home's run as a window (machines.connect), in <home>/windows/<machine>/, its address in run/address.json
// there and its desktop token in run/desktop-token -- laid out as a home's, so the app's link to it reads its token as
// it reads a home's (browsers.ts's appToken). A page asking to open one of those addresses (Settings' Connect) gets a
// window of the app's own onto it, with its own Browser pages. Plain Node, no Electron, so it is tested on its own
// (test/servers.test.ts).
//
// (Step 32.1) And this machine's CLIENTS of Lighthouse servers (galaxia/core/machines/client.py): each a folder of its own
// in ~/.galaxia-clients (GALAXIA_CLIENTS), marked by its client.json, its window onto its server in
// windows/<server>/ -- laid out as a home's window, so it is opened as one (`clientWindows`).
//
// (Step 42, the home split: galaxia/core/home.py's module doc) A home may be an INSTANCE, its data (galaxia.db,
// log.db) in a server's folder its data.json names: a home all the same, its page its own. That server's folder,
// marked by its role.json, holds the data alone and serves no page: no Lighthouse to open.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { ownFolder } from "./platform.ts";

export interface ServerWindow {
  /** the machine whose Lighthouse it shows */
  machine: string;
  /** its folder: its token is there, as a home's is */
  folder: string;
  /** its origin: http://127.0.0.1:<port> */
  origin: string;
}

/** (step 32.1) Where this machine's clients live: GALAXIA_CLIENTS (LIGHTHOUSE_CLIENTS), else ~/.galaxia-clients where
 * that is a folder of its own (from before the rename to Lighthouse), else ~/.lighthouse-clients. */
export function clientsRoot(env: NodeJS.ProcessEnv): string {
  const user = env.HOME || os.homedir(); // (the environment's home, as homeOf's)
  const given =
    env.GALAXIA_CLIENTS || env.LIGHTHOUSE_CLIENTS || ownFolder(".galaxia-clients", ".lighthouse-clients", user);
  return path.resolve(given.startsWith("~") ? path.join(user, given.slice(1)) : given);
}

function addressIn(folder: string): string | null {
  try {
    const said = JSON.parse(readFileSync(path.join(folder, "run", "address.json"), "utf8")) as { url?: unknown };
    return typeof said.url === "string" ? new URL(said.url).origin : null;
  } catch {
    return null; // (none open there)
  }
}

/** (step 32.1) Each client in `root`, running or not: its folder and its server's name (its client.json's). */
export function clientFolders(root: string): { folder: string; server: string }[] {
  let names: string[];
  try {
    names = readdirSync(root).sort();
  } catch {
    return [];
  }
  const out: { folder: string; server: string }[] = [];
  for (const name of names) {
    let server: unknown;
    try {
      server = (JSON.parse(readFileSync(path.join(root, name, "client.json"), "utf8")) as { server?: unknown }).server;
    } catch {
      continue; // (not a client's folder)
    }
    if (typeof server === "string" && server) out.push({ folder: path.join(root, name), server });
  }
  return out;
}

/** (step 32.1) Each client in `root` whose window onto its server is open: its window, by its server's name. */
export function clientWindows(root: string): ServerWindow[] {
  const out: ServerWindow[] = [];
  for (const c of clientFolders(root)) {
    const folder = path.join(c.folder, "windows", c.server);
    const origin = addressIn(folder);
    if (origin) out.push({ machine: c.server, folder, origin });
  }
  return out;
}

/** The window of `home` whose origin `url` is, if one is open (its address said in its folder) -> it; else, (step
 * 32.1) a client's in `clients` whose it is; else null. */
export function serverWindowAt(home: string, url: string, clients?: string): ServerWindow | null {
  let origin: string;
  try {
    origin = new URL(url).origin;
  } catch {
    return null;
  }
  if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(origin)) return null;
  const root = path.join(home, "windows");
  let names: string[];
  try {
    names = readdirSync(root);
  } catch {
    names = [];
  }
  for (const machine of names) {
    const folder = path.join(root, machine);
    if (addressIn(folder) === origin) return { machine, folder, origin };
  }
  return (clients ? clientWindows(clients) : []).find((c) => c.origin === origin) ?? null;
}

/** A Lighthouse page this machine serves: an origin on 127.0.0.1 or localhost. */
const HERE = /^http:\/\/(127\.0\.0\.1|localhost):\d+$/;

/** (step 42) What marks a home's folder: its data (galaxia.db, log.db) or, an instance's, the data.json naming the
 * server's folder its data is in (galaxia/platform/src/shared/home_folder.ts's DATA_FILE). */
const HOME_MARKS = ["galaxia.db", "log.db", "data.json"];

/** (step 42) Whether `folder` is a server's: its role.json says so (home_folder.ts's `isServer`). */
function isServer(folder: string): boolean {
  try {
    return (
      (JSON.parse(readFileSync(path.join(folder, "role.json"), "utf8")) as { role?: unknown } | null)?.role === "server"
    );
  } catch {
    return false;
  }
}

/** (step 34) The Lighthouse page folder `folder` serves on this machine, as a window onto it: a client's (its client.json:
 * its window's address, windows/<server>/run/address.json) or a home's (galaxia.db or log.db beside its own
 * run/address.json; step 42, an instance's: its data.json in their place) -- the address read from the folder itself,
 * never handed in -> it; null: the folder holds no Lighthouse (a server's folder among them: its data alone, no page), it
 * serves no page now, or its page is not this machine's (an address not 127.0.0.1 or localhost). */
export function galaxiaAt(folder: string): ServerWindow | null {
  const real = path.resolve(folder);
  let server: unknown = null;
  try {
    server = (JSON.parse(readFileSync(path.join(real, "client.json"), "utf8")) as { server?: unknown }).server;
  } catch {
    server = null; // (not a client's folder)
  }
  if (typeof server === "string" && server) {
    const window = path.join(real, "windows", server);
    const origin = addressIn(window);
    return origin && HERE.test(origin) ? { machine: server, folder: window, origin } : null;
  }
  if (isServer(real) || !HOME_MARKS.some((f) => existsSync(path.join(real, f)))) return null;
  const origin = addressIn(real);
  return origin && HERE.test(origin) ? { machine: real, folder: real, origin } : null;
}
