// Each app's panel on a port of its own (application_layer/server/app_ports.py, its rules): its origin is
// http://127.0.0.1:<port> -- another port, another origin, so its page can't read the platform's or call its /api --
// and the platform listens there too, answering only that app's panel files and its backend's routes (origins.ts,
// which knows a request's app by the port it came in on).
//
// A port is chosen once per home, the first time the app is found, and kept in <home>/app_ports.json ({name: port}):
// the panel's origin, and so what the browser keeps for it (its localStorage, its IndexedDB), is the same after a
// restart. The system chooses it (a free port of its own range), unless the one kept is taken as the platform starts
// (another program has it now): then another is chosen, and kept instead. An app uninstalled keeps its line, for when
// it is installed again. This module alone reads and writes the file (connections/http/ owns it).
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileJson } from "../../shared/home_folder.ts";

/** where every app's port is: this machine only, as the origin names it */
export const HOST = "127.0.0.1";

export class Ports {
  readonly file: string;
  /** each app's port, as this platform has it now */
  readonly ports = new Map<string, number>();
  /** its apps, by the port each is listened on */
  readonly names = new Map<number, string>();
  /** the server listening on each app's port (a move closes it) */
  private readonly servers = new Map<number, net.Server>();

  constructor(file: string) {
    this.file = file;
  }

  /** {name: port} as the home keeps them. */
  kept(): Record<string, number> {
    try {
      const got = JSON.parse(fs.readFileSync(this.file, "utf8")) as unknown;
      if (!got || typeof got !== "object" || Array.isArray(got)) return {};
      return Object.fromEntries(
        Object.entries(got as Record<string, unknown>).filter(
          (e): e is [string, number] => Number.isInteger(e[1]) && (e[1] as number) > 0 && (e[1] as number) < 65536,
        ),
      );
    } catch {
      return {};
    }
  }

  /** App `name`'s port kept as `port`, written sorted and indented as Python's json.dump(indent=1, sort_keys=True). */
  keep(name: string, port: number): void {
    const got = this.kept();
    if (got[name] === port) return;
    got[name] = port;
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const tmp = `${this.file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, fileJson(got, true));
    fs.renameSync(tmp, this.file);
  }

  /** The app's panel's origin, where it has a port (listened on, or kept); null: none yet. */
  origin(name: string): string | null {
    const port = this.ports.get(name) ?? this.kept()[name];
    return port ? `http://${HOST}:${port}` : null;
  }

  /** The app whose port `port` is, of those listened on. */
  nameAt(port: number): string | null {
    return this.names.get(port) ?? null;
  }

  /** A server listening on the port of each app of `names` that has none yet: the one kept, unless it is taken
   * (another chosen then, and kept) -> the names newly listened on. `serve(server)` makes a server of the platform's
   * listen. */
  async listen(names: Iterable<string>, serve: () => net.Server): Promise<string[]> {
    const added: string[] = [];
    for (const name of names) {
      if (this.ports.has(name) && this.names.get(this.ports.get(name) as number) === name) continue;
      const want = this.ports.get(name) ?? this.kept()[name];
      let port = 0;
      if (want) {
        const server = serve();
        try {
          port = await listenOn(server, want);
          this.servers.set(port, server);
        } catch (err) {
          process.stderr.write(
            `platform: ${name}'s port ${want} is taken (${(err as Error).message}): another chosen\n`,
          );
        }
      }
      if (!port) {
        const server = serve();
        port = await listenOn(server, 0);
        this.servers.set(port, server);
      }
      if (port !== want) this.keep(name, port);
      this.ports.set(name, port);
      this.names.set(port, name);
      added.push(name);
    }
    return added;
  }

  /** the moves asked for, one after another (`move`) */
  private moving: Promise<unknown> = Promise.resolve();

  /** (relay.py) The app listened on at `port` moved to another port, one the system chooses that is none of `avoid`
   * (the ports taken where its page is), and kept: what listened at `port` closed, its HTTP connections with it (the
   * sockets upgraded there the front ends: lifecycle.ts's Upgraded) --
   * its panel's origin is another from now on (and so what the browser keeps for it). -> its new port; null: `port`
   * is no app's -- one asked for while another moved that app, made after it: by then `port` is its no longer, so
   * the second asks nothing (never a second port listened on for one app). Its new port not kept (the file not
   * written): its listener closed, the app where it was, the failure thrown. */
  move(port: number, serve: () => net.Server, avoid: Iterable<number> = []): Promise<number | null> {
    const run = () => this.moveNow(port, serve, [...avoid]);
    const done = this.moving.then(run, run);
    this.moving = done.catch(() => undefined);
    return done;
  }

  private async moveNow(port: number, serve: () => net.Server, avoid: number[]): Promise<number | null> {
    const name = this.names.get(port);
    if (name === undefined) return null;
    const skip = new Set([port, ...avoid]);
    let server = serve();
    let now = await listenOn(server, 0);
    for (let tries = 0; skip.has(now) && tries < MOVE_TRIES; tries++) {
      server.close();
      server = serve();
      now = await listenOn(server, 0);
    }
    if (skip.has(now)) {
      server.close();
      throw new Error(`no port for ${name} but ones taken where its page is`);
    }
    try {
      this.keep(name, now);
    } catch (err) {
      server.close();
      throw err;
    }
    this.servers.set(now, server);
    this.ports.set(name, now);
    this.names.delete(port);
    this.names.set(now, name);
    const old = this.servers.get(port);
    this.servers.delete(port);
    if (old) {
      old.close();
      (old as { closeAllConnections?: () => void }).closeAllConnections?.();
    }
    return now;
  }
}

/** how many ports the system chooses for a move before one is none of those avoided */
const MOVE_TRIES = 20;

/** `server` listening at HOST:`port` (0: one the system chooses) -> its port. */
export function listenOn(server: net.Server, port: number, host = HOST): Promise<number> {
  return new Promise((resolve, reject) => {
    const failed = (err: Error) => {
      server.close();
      reject(err);
    };
    server.once("error", failed);
    server.listen({ host, port, backlog: 2048, exclusive: true }, () => {
      server.removeListener("error", failed);
      resolve((server.address() as net.AddressInfo).port);
    });
  });
}
