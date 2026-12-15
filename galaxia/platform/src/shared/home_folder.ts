// Lighthouse's home, and what the platform keeps in it (application_layer/server/galaxia_home.py, its layout and rules):
// GALAXIA_HOME, else ~/.galaxia, or the one --home names. What the platform keeps there:
//
//     galaxia.db            the reader's records of groups and agents (store.ts) -- in the home's data folder
//                           (`dataFolder`): the home itself, but for an instance (below)
//     app_settings.json     what the reader chose for each app on the Apps page
//     app_schedules.json    the apps' schedules: when each last ran, what waits
//     app_ports.json        each app's panel's port (connections/http/ports.ts)
//     uploads/*             images pasted or dropped into a message box
//     logs/                 the processes' logs
//     test_schedules.json   the apps' schedules as a test looks at them
//     apps/                 the apps installed (installer/finding.ts), each <name>/ with its data folder (data/)
//     first_run.json        the home's first run
//     run/address.json      where the platform serving the home listens: {url, pid, host, cwd} -- what `lighthouse stop`,
//                           `restart` and `status` find it by, and `galaxia actors`, ... outside an agent (written as
//                           it starts, removed as it stops)
//     run/desktop-token     the desktop app's link's secret (connections/http/desktop.ts)
//     machine.json          what the home's own machine is called: {name} -- written by `lighthouse machines serve` for a
//                           home it starts on another machine, the name that machine is listed by there (step 27);
//                           none: "This Mac" on a Mac, else its host's name (machines/machines.ts's ownLabel)
//
// A HOME SPLIT (DESIGN.md, step 42; galaxia/core/home.py's module doc): a server's folder holds the data -- log.db,
// galaxia.db, agents/agents.db, agents/context.db, in the same places as a whole home's -- and runs the log service
// (with the database service), its run/ holding their sockets; it is marked by role.json ({"role": "server"}) and has
// no page (main.ts refuses to serve one). The instance beside it is the home -- everything above but galaxia.db, the
// platform's page among it -- with data.json ({"folder": the server's folder}: `lighthouse server split` writes it, never
// the platform) naming that folder. A home with no data.json is whole: its data in itself, as before the split.
// galaxia.db, the log's file and the log and database services' sockets are found through `dataFolder(home)`, the
// rule of galaxia/core/home.py's `data`:
//
//     dataFolder(home)      the folder the home's data is in: data.json's folder (absolute, or relative to the home, ~
//                           expanded; read again once the file changes), else the home itself -- an Error, naming the
//                           file, where data.json can't be read or names no folder: never the home in its place, which
//                           would make new, empty databases in the instance
//     isInstance(home)      whether the home's data is in another folder (data.json)
//     isServer(folder)      whether the folder is a server's (role.json)
//     whyNotServed(home)    why the platform serves no page for the folder, said at its start (main.ts): a server's
//                           folder, or an instance whose data.json can't be read; null: served
//
// What the platform needs of the agent layer's side of the home comes through AgentAPI (connections/services/), never
// from its files.
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const DATABASE = "galaxia.db";
export const SETTINGS = "app_settings.json";
export const SCHEDULES = "app_schedules.json";
export const PORTS = "app_ports.json";
export const TOKEN = "desktop-token";
export const UPLOADS = "uploads";
export const ADDRESS = "address.json";
export const LOGS = "logs";
export const TEST_SCHEDULES = "test_schedules.json";
export const APPS = "apps";
export const MACHINE = "machine.json";
export const LOG_DB = "log.db";
/** (the split) an instance's: {"folder": its server's folder} (galaxia/core/home.py's DATA_FILE) */
export const DATA_FILE = "data.json";
/** (the split) a server folder's: {"role": "server"} (galaxia/core/home.py's ROLE_FILE) */
export const ROLE_FILE = "role.json";
export const SERVER_ROLE = "server";

/** The user's own Lighthouse folders in their home, by their names before the rename to Lighthouse -> now (core/home.py's
 * RENAMED). */
export const RENAMED: Record<string, string> = {
  ".galaxia": ".lighthouse",
  ".galaxia-server": ".lighthouse-server",
  ".galaxia-clients": ".lighthouse-clients",
};

/** core/home.py's `own_folder`: the user's own folder `before` names (".galaxia", ...) in `user`'s home, by that name
 * where a folder of it is there, of its own (not a link: the user's from before the rename, kept where it is until they
 * move it), else by its name now (RENAMED). */
export function ownFolder(before: string, user: string = os.homedir()): string {
  const old = path.join(user, before);
  try {
    const stat = fs.lstatSync(old);
    if (stat.isDirectory()) return old;
  } catch {
    // none there: its name now
  }
  return path.join(user, RENAMED[before] ?? before);
}

/** The home's folder: `given` (--home), else GALAXIA_HOME, else `ownFolder(".galaxia")` -- absolute, as the agent layer's
 * `where` has it. Under tests (GX_TESTING=1: galaxia/core/home.py's UNDER TESTS), one of the user's own Lighthouse folders, or a
 * folder in one, is refused, said with its path (`refusedHome`), before anything there is opened. */
export function homeFolder(given?: string, env: NodeJS.ProcessEnv = process.env): string {
  const user = env.HOME || os.homedir(); // (the environment's: os.homedir() reads this process's)
  const said = given || env.GALAXIA_HOME || ownFolder(".galaxia", user);
  const folder = path.resolve(said.startsWith("~") ? path.join(user, said.slice(1)) : said);
  const why = refusedHome(folder, env);
  if (why) throw new Error(why);
  return folder;
}

/** The user's own Lighthouse folders, in their home (core/home.py's OWN_FOLDERS). */
export const OWN_FOLDERS = [...Object.keys(RENAMED), ...Object.values(RENAMED)];

/** Why `folder` is refused as a home -- under tests (GX_TESTING=1), one of the user's own Lighthouse folders (under $HOME or
 * the account's own home), or in one, unless the test means it (GX_TESTING_DEFAULT_HOME=1) -- or null: it isn't. */
export function refusedHome(folder: string, env: NodeJS.ProcessEnv = process.env): string | null {
  if (env.GX_TESTING !== "1" || env.GX_TESTING_DEFAULT_HOME === "1") return null;
  const real = (p: string): string => {
    try {
      return fs.realpathSync(p);
    } catch {
      return path.resolve(p);
    }
  };
  const tops = new Set([env.HOME || os.homedir(), os.userInfo().homedir]);
  const at = real(folder);
  for (const top of tops)
    for (const name of OWN_FOLDERS) {
      const own = real(path.join(top, name));
      if (at === own || at.startsWith(own + path.sep))
        return (
          `${folder} is the user's own Lighthouse folder, and this runs under tests (GX_TESTING=1): refused -- give it a ` +
          `home of the test's own (GALAXIA_HOME, --home), or set GX_TESTING_DEFAULT_HOME=1 where a test means the user's own`
        );
    }
  return null;
}

/** The home's files, by what they hold. */
export class Home {
  readonly folder: string;

  constructor(folder: string) {
    this.folder = folder;
  }

  /** The folder the home's data is in (`dataFolder`): the home itself, but for an instance. */
  get data(): string {
    return dataFolder(this.folder);
  }
  /** galaxia.db, in the data folder. */
  get database(): string {
    return path.join(this.data, DATABASE);
  }
  /** The log, every group's events: log.db, in the data folder (galaxia/core/home.py's `log_db`). */
  get logDatabase(): string {
    return path.join(this.data, LOG_DB);
  }
  get settingsFile(): string {
    return path.join(this.folder, SETTINGS);
  }
  get schedulesFile(): string {
    return path.join(this.folder, SCHEDULES);
  }
  get portsFile(): string {
    return path.join(this.folder, PORTS);
  }
  get tokenFile(): string {
    return path.join(this.folder, "run", TOKEN);
  }
  get addressFile(): string {
    return path.join(this.folder, "run", ADDRESS);
  }
  get logsFolder(): string {
    return path.join(this.folder, LOGS);
  }
  get testSchedulesFile(): string {
    return path.join(this.folder, TEST_SCHEDULES);
  }
  get appsFolder(): string {
    return path.join(this.folder, APPS);
  }
  get machineFile(): string {
    return path.join(this.folder, MACHINE);
  }
  /** The agent service's socket (galaxia/core/home.py's `agents_socket`). */
  get agentSocket(): string {
    return socketPath(this.folder, "galaxia.sock");
  }
  /** The log service's socket, in the data folder's run/ (galaxia/core/home.py's `log_socket`). */
  get logSocket(): string {
    return socketPath(this.data, "log.sock");
  }
  /** The machines service's socket (galaxia/core/home.py's `machines_socket`). */
  get machinesSocket(): string {
    return socketPath(this.folder, "machines.sock");
  }
  /** Machine `name`'s supervisor, as the home reaches it through its link: run/machines/<name>/supervisor.sock, or a
   * file in the temporary folder where that is too long for a socket (galaxia/core/home.py's `machine_socket`). */
  machineSocket(name: string): string {
    const sock = path.join(this.folder, "run", "machines", name, "supervisor.sock");
    let real: string;
    try {
      real = fs.realpathSync(this.folder);
    } catch {
      real = path.resolve(this.folder);
    }
    if (Buffer.byteLength(path.join(real, "run", "machines", name, "supervisor.sock")) >= SOCKET_MAX) {
      const key = createHash("sha256").update(Buffer.concat([Buffer.from(real), Buffer.from([0]), Buffer.from(name)]));
      return path.join(os.tmpdir(), `galaxia-${key.digest("hex").slice(0, 16)}-machine.sock`);
    }
    if (Buffer.byteLength(sock) >= SOCKET_MAX) return path.join(real, "run", "machines", name, "supervisor.sock");
    return sock;
  }

  /** `url` kept as where this platform listens (the address file), with this process, the address it was asked to
   * listen on (`host`: url names 127.0.0.1 for 0.0.0.0) and its working directory (where new actors start), for
   * `lighthouse restart` to start it again as it was: the file, or null where it could not be written. */
  writeAddress(url: string, host: string | null): string | null {
    const file = this.addressFile;
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      writeJson(file, { url, pid: process.pid, host, cwd: process.cwd() });
      return file;
    } catch {
      return null;
    }
  }

  /** The address file taken away, if it still names this platform (`url`, this process): not another's since. */
  forgetAddress(file: string, url: string): void {
    try {
      const kept = JSON.parse(fs.readFileSync(file, "utf8")) as {
        url?: unknown;
        pid?: unknown;
      };
      if (kept.url === url && kept.pid === process.pid) fs.rmSync(file);
    } catch {
      // (gone, or not its own)
    }
  }
}

/** home -> its data.json's mtime (ns) and size, and the folder it names: read again once either changes */
const dataSeen = new Map<string, { key: string; folder: string }>();

/** The folder `home`'s data is in (the module doc, A HOME SPLIT): the folder its data.json names -- absolute, or
 * relative to the home, "~" expanded -- else the home itself; galaxia/core/home.py's `data`, the same rule and words.
 * A data.json that can't be read, or names no folder, is an Error saying its path: never taken for a whole home, which
 * would open new, empty databases in the instance. */
export function dataFolder(home: string): string {
  const file = path.join(home, DATA_FILE);
  const unread = (why: string) => new Error(`${file} can't be read (${why}): it should say where this home's data is`);
  let st: fs.BigIntStats | undefined;
  try {
    st = fs.statSync(file, { bigint: true, throwIfNoEntry: false });
  } catch (err) {
    throw unread((err as Error).message); // (ENOTDIR, EACCES: an error all the same, never the home in its place)
  }
  if (!st) return home;
  const key = `${st.mtimeNs}:${st.size}`;
  const seen = dataSeen.get(home);
  if (seen?.key === key) return dataRefused(home, seen.folder);
  let said: unknown;
  try {
    said = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (err) {
    throw unread((err as Error).message);
  }
  if (!said || typeof said !== "object" || Array.isArray(said)) throw unread("not an object");
  const folder = (said as { folder?: unknown }).folder;
  if (typeof folder !== "string" || !folder.trim())
    throw new Error(`${file} names no folder: it should say where this home's data is`);
  const named = folder.trim();
  const expanded = named === "~" || named.startsWith("~/") ? path.join(os.homedir(), named.slice(1)) : named;
  const out = path.resolve(home, expanded);
  dataSeen.set(home, { key, folder: out });
  return dataRefused(home, out);
}

/** `folder`, where `home`'s data.json names it -- or, under tests, an Error where it is one of the user's own Lighthouse
 * folders and the home is not (core/home.py's `_data_refused`: a test's copy of the user's home never reaches the
 * user's server). */
function dataRefused(home: string, folder: string, env: NodeJS.ProcessEnv = process.env): string {
  if (refusedHome(folder, env) && !refusedHome(home, env))
    throw new Error(
      `${path.join(home, DATA_FILE)} names ${folder}, the user's own Lighthouse folder, and this runs under tests ` +
        `(GX_TESTING=1): refused -- a copy of the user's home is given a server of the test's own (its data.json ` +
        `rewritten), or GX_TESTING_DEFAULT_HOME=1 where a test means the user's own`,
    );
  return folder;
}

/** Whether `home`'s data is in another folder (the split): its data.json. */
export function isInstance(home: string): boolean {
  return fs.existsSync(path.join(home, DATA_FILE));
}

/** Whether `folder` is a server's (the split): its role.json says so. */
export function isServer(folder: string): boolean {
  try {
    const said = JSON.parse(fs.readFileSync(path.join(folder, ROLE_FILE), "utf8")) as { role?: unknown } | null;
    return !!said && typeof said === "object" && said.role === SERVER_ROLE;
  } catch {
    return false;
  }
}

/** Why the platform serves no page for `home` (main.ts, at its start, before anything is built on it): a server's
 * folder holds a home's data alone; an instance's data.json that can't be read is said plainly, not as a stack --
 * null: it is served. */
export function whyNotServed(home: string): string | null {
  if (isServer(home))
    return (
      `${home} is a server's folder (its ${ROLE_FILE}): it holds a home's data and serves no page -- ` +
      `start the home whose ${DATA_FILE} names it`
    );
  try {
    dataFolder(home);
    return null;
  } catch (err) {
    return (err as Error).message;
  }
}

/** JSON written whole or not at all (a file beside it, renamed), indented by one as Python's json.dump(indent=1). */
export function writeJson(file: string, value: unknown, sortKeys = false): void {
  const tmp = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, fileJson(value, sortKeys));
  fs.renameSync(tmp, file);
}

/** A home file's JSON: one space of indent, its objects' keys sorted where `sortKeys`. */
export function fileJson(value: unknown, sortKeys = false): string {
  const replacer = sortKeys
    ? (_k: string, v: unknown) =>
        v && typeof v === "object" && !Array.isArray(v)
          ? Object.fromEntries(
              Object.entries(v as Record<string, unknown>).sort(([x], [y]) => (x < y ? -1 : x > y ? 1 : 0)),
            )
          : v
    : undefined;
  return JSON.stringify(value, replacer, 1);
}

/** sun_path's size on macOS (Linux: 108), its NUL among them (galaxia/core/home.py's SOCKET_MAX). */
export const SOCKET_MAX = 104;

/** `name` (a socket's file name) in the home's run/, or -- where that path is too long for a socket -- a file in the
 * temporary folder named by a hash of the home's real path, galaxia-<hash>-<name less .sock>.sock: what every process
 * of the home finds (galaxia/core/home.py's `socket_path`, the same rule). */
export function socketPath(home: string, name: string): string {
  const sock = path.join(home, "run", name);
  let real: string;
  try {
    real = fs.realpathSync(home);
  } catch {
    real = path.resolve(home);
  }
  if (Buffer.byteLength(path.join(real, "run", name)) >= SOCKET_MAX) {
    const key = createHash("sha256").update(real).digest("hex").slice(0, 16);
    const stem = name.endsWith(".sock") ? name.slice(0, -5) : name;
    return path.join(os.tmpdir(), `galaxia-${key}-${stem}.sock`);
  }
  if (Buffer.byteLength(sock) >= SOCKET_MAX) return path.join(real, "run", name);
  return sock;
}
