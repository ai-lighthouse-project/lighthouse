// A home's data folder (shared/home_folder.ts's `dataFolder`; DESIGN.md, step 42: the home split): a home with no
// data.json whole, as before; an instance's data in the folder its data.json names -- and what the platform finds
// through it: lighthouse.db, the log, the log and database services' sockets (db_client.ts's `socketFor`), each the path
// Python's lighthouse/core/home.py gives for the same home (its own: tests/test_data_folder.py).
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { socketFor } from "../src/connections/services/db_client.ts";
import { DATA_FILE, dataFolder, Home, isInstance, isServer, ROLE_FILE, socketPath } from "../src/shared/home_folder.ts";
import { python } from "./db_service.ts";

const ROOT = path.resolve(import.meta.dirname, "..", "..", "..");
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "gx-data-"));
after(() => fs.rmSync(TMP, { recursive: true, force: true }));

let made = 0;
/** A new home, and its server's folder where `lighthouse server split` puts it by default (<home>-server). */
function fresh(): { home: string; server: string } {
  const home = path.join(TMP, `h${++made}`);
  fs.mkdirSync(home);
  return { home, server: `${home}-server` };
}

let stamp = 1000;
/** data.json written with `text`, its mtime another than the last one's: read again, as a change is. */
function said(home: string, text: string): string {
  const file = path.join(home, DATA_FILE);
  fs.writeFileSync(file, text);
  stamp += 1;
  fs.utimesSync(file, stamp, stamp);
  return file;
}
const point = (home: string, folder: unknown) => said(home, JSON.stringify({ folder }));

describe("dataFolder: where a home's data is", () => {
  it("a whole home keeps everything where it was", () => {
    const { home } = fresh();
    const h = new Home(home);
    assert.equal(dataFolder(home), home);
    assert.equal(isInstance(home), false);
    assert.equal(h.data, home);
    assert.equal(h.database, path.join(home, "lighthouse.db"));
    assert.equal(h.logDatabase, path.join(home, "log.db"));
    assert.equal(h.logSocket, socketPath(home, "log.sock"));
    assert.equal(socketFor(h.database, undefined, {}), socketPath(home, "db.sock"));
    assert.equal(socketFor(path.join(home, "agents", "context.db"), undefined, {}), socketPath(home, "db.sock"));
    assert.equal(socketFor(h.database, home, {}), socketPath(home, "db.sock"));
  });

  it("an instance finds its data in its server's folder; what it keeps of its own stays in it", () => {
    const { home, server } = fresh();
    fs.mkdirSync(server);
    point(home, server);
    const h = new Home(home);
    assert.equal(isInstance(home), true);
    assert.equal(dataFolder(home), server);
    assert.equal(h.database, path.join(server, "lighthouse.db"));
    assert.equal(h.logDatabase, path.join(server, "log.db"));
    assert.equal(h.logSocket, socketPath(server, "log.sock"));
    // the database service's socket, by the store's file (lighthouse.db, in the server's folder) or by the home
    assert.equal(socketFor(h.database, undefined, {}), socketPath(server, "db.sock"));
    assert.equal(socketFor(h.database, home, {}), socketPath(server, "db.sock"));
    assert.equal(socketFor(path.join(home, "agents", "agents.db"), undefined, {}), socketPath(server, "db.sock"));
    assert.equal(socketFor(h.database, undefined, { LIGHTHOUSE_DB_SOCKET: "/x/db.sock" }), "/x/db.sock");
    // the instance's own: its settings, its page's address, its logs and apps, the services it runs
    assert.equal(h.settingsFile, path.join(home, "app_settings.json"));
    assert.equal(h.addressFile, path.join(home, "run", "address.json"));
    assert.equal(h.tokenFile, path.join(home, "run", "desktop-token"));
    assert.equal(h.logsFolder, path.join(home, "logs"));
    assert.equal(h.appsFolder, path.join(home, "apps"));
    assert.equal(h.agentSocket, socketPath(home, "lighthouse.sock"));
    assert.equal(h.machinesSocket, socketPath(home, "machines.sock"));
    // the server's own folder is whole to itself
    assert.equal(dataFolder(server), server);
    assert.equal(isInstance(server), false);
  });

  it("a relative folder is the home's, ~ the user's, its spaces trimmed", () => {
    const { home, server } = fresh();
    point(home, `../${path.basename(server)}`);
    assert.equal(dataFolder(home), server);
    point(home, `  ${server}/  `);
    assert.equal(dataFolder(home), server);
    point(home, "~/lighthouse-data");
    assert.equal(dataFolder(home), path.join(os.homedir(), "lighthouse-data"));
    point(home, "~");
    assert.equal(dataFolder(home), os.homedir());
  });

  it("a change to data.json is seen", () => {
    const { home, server } = fresh();
    point(home, server);
    assert.equal(dataFolder(home), server);
    const other = path.join(TMP, "elsewhere");
    point(home, other);
    assert.equal(dataFolder(home), other);
    assert.equal(new Home(home).database, path.join(other, "lighthouse.db"));
    fs.rmSync(path.join(home, DATA_FILE));
    assert.equal(dataFolder(home), home, "removed: the home whole again");
    assert.equal(isInstance(home), false);
  });

  it("a data.json that can't be read, or names no folder, is an Error naming it -- never the home", () => {
    const { home, server } = fresh();
    point(home, server);
    assert.equal(dataFolder(home), server); // (read well before: a broken one after it is not the folder kept)
    for (const text of [
      "{not json",
      JSON.stringify({ folder: "" }),
      JSON.stringify({ folder: "  " }),
      '["x"]',
      "null",
      JSON.stringify({ folder: 3 }),
      JSON.stringify({ place: server }),
    ]) {
      const file = said(home, text);
      assert.throws(
        () => dataFolder(home),
        (e: Error) => e.message.includes(file) && /it should say where this home's data is/.test(e.message),
        text,
      );
      assert.throws(
        () => new Home(home).database,
        (e: Error) => e.message.includes(file),
      );
      assert.throws(
        () => socketFor("lighthouse.db", home, {}),
        (e: Error) => e.message.includes(file),
      );
    }
    const dir = fresh().home;
    fs.mkdirSync(path.join(dir, DATA_FILE)); // (a folder by its name)
    assert.throws(
      () => dataFolder(dir),
      (e: Error) => e.message.includes(path.join(dir, DATA_FILE)),
    );
  });

  it("a server's folder is marked by its role.json", () => {
    const { server } = fresh();
    fs.mkdirSync(server);
    assert.equal(isServer(server), false);
    const role = path.join(server, ROLE_FILE);
    fs.writeFileSync(role, JSON.stringify({ role: "server" }));
    assert.equal(isServer(server), true);
    fs.writeFileSync(role, JSON.stringify({ role: "instance" }));
    assert.equal(isServer(server), false);
    fs.writeFileSync(role, "{not json");
    assert.equal(isServer(server), false);
    assert.equal(isServer(path.join(TMP, "none")), false);
  });
});

describe("the platform's start on a split home's folders", () => {
  const MAIN = path.join(ROOT, "lighthouse", "platform", "src", "main.ts");
  const start = (home: string) => {
    const env: NodeJS.ProcessEnv = {};
    for (const [k, v] of Object.entries(process.env))
      if (!k.startsWith("LIGHTHOUSE_") && !k.startsWith("AG_")) env[k] = v;
    return spawnSync(
      process.execPath,
      ["--experimental-strip-types", "--no-warnings", MAIN, "--home", home, "--routes"],
      {
        env,
        encoding: "utf8",
        timeout: 60_000,
      },
    );
  };

  it("refuses a server's folder: it serves no page", () => {
    const { server } = fresh();
    fs.mkdirSync(server);
    fs.writeFileSync(path.join(server, ROLE_FILE), JSON.stringify({ role: "server" }));
    const ran = start(server);
    assert.equal(ran.status, 1, ran.stderr);
    assert.match(ran.stderr, /is a server's folder \(its role\.json\): it holds a home's data and serves no page/);
    assert.deepEqual(fs.readdirSync(server), [ROLE_FILE], "nothing made there");
  });

  it("says a data.json it can't read plainly, and starts nothing", () => {
    const { home } = fresh();
    const file = said(home, "{not json");
    const ran = start(home);
    assert.equal(ran.status, 1, ran.stderr);
    assert.ok(ran.stderr.includes(file), ran.stderr);
    assert.doesNotMatch(ran.stderr, /\n\s+at /, "no stack");
    assert.deepEqual(fs.readdirSync(home), [DATA_FILE], "nothing made in the instance");
  });
});

/** What Python's lighthouse/core/home.py (and the database client's `socket_for`) give for `home`: its data folder, its
 * log's file, the log and database services' sockets -- null where no Python here runs Lighthouse. */
function pythonSays(home: string): Record<string, string> | null {
  const env: NodeJS.ProcessEnv = {};
  for (const [k, v] of Object.entries(process.env))
    if (!k.startsWith("LIGHTHOUSE_") && !k.startsWith("AG_") && k !== "PYTHONPATH") env[k] = v;
  const code =
    "import json, os, sys\n" +
    "from lighthouse.core import home as homes\n" +
    "from lighthouse.core.db import client\n" +
    "h = sys.argv[1]\n" +
    "print(json.dumps({'data': homes.data(h), 'log_db': homes.log_db(h), 'log_socket': homes.log_socket(h),\n" +
    "                  'db_socket': homes.db_socket(h),\n" +
    "                  'socket_for': client.socket_for(os.path.join(homes.data(h), 'lighthouse.db'), env={})}))\n";
  const ran = spawnSync(python, ["-P", "-c", code, home], {
    cwd: ROOT,
    env: { ...env, PYTHONPATH: ROOT },
    encoding: "utf8",
    timeout: 30_000,
  });
  if (ran.status !== 0) return null;
  return JSON.parse(ran.stdout) as Record<string, string>;
}

const PYTHON_RUNS =
  spawnSync(python, ["-P", "-c", "import lighthouse.core.home, lighthouse.core.db.client"], {
    cwd: ROOT,
    env: { ...process.env, PYTHONPATH: ROOT },
    stdio: "ignore",
    timeout: 30_000,
  }).status === 0;

describe(
  "dataFolder: the paths Python's lighthouse/core/home.py gives",
  { skip: PYTHON_RUNS ? false : `no Lighthouse Python (${python})` },
  () => {
    const same = (home: string) => {
      const py = pythonSays(home);
      assert.ok(py, `${python} answered`);
      const h = new Home(home);
      assert.deepEqual(
        {
          data: h.data,
          log_db: h.logDatabase,
          log_socket: h.logSocket,
          db_socket: socketFor(h.database, home, {}),
          socket_for: socketFor(h.database, undefined, {}),
        },
        py,
      );
      return py;
    };

    it("a whole home", () => {
      const { home } = fresh();
      assert.equal(same(home).data, home);
    });

    it("an instance, its server's folder absolute or relative", () => {
      const { home, server } = fresh();
      fs.mkdirSync(server);
      point(home, server);
      assert.equal(same(home).db_socket, socketPath(server, "db.sock"));
      point(home, `../${path.basename(server)}`);
      assert.equal(same(home).data, server);
    });

    it("a server's folder too long for its sockets: the temporary folder's files, as a home's", () => {
      const { home } = fresh();
      const deep = path.join(TMP, ...Array(5).fill("d".repeat(30)));
      fs.mkdirSync(deep, { recursive: true });
      point(home, deep);
      const py = same(home);
      assert.ok(Buffer.byteLength(path.join(fs.realpathSync(deep), "run", "db.sock")) >= 104);
      assert.notEqual(py.db_socket, path.join(deep, "run", "db.sock"));
      assert.ok(Buffer.byteLength(py.db_socket) < 104);
    });
  },
);
