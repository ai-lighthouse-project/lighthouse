// An app's backend, written with the `lighthouse` object: a plain program that connects, registers its handlers on the
// object, and runs -- over its stdin and stdout, as the platform starts it (its manifest's command: `node <its built
// file>`). As lighthouse_app's app.py is a Python one's.
//
//   const lighthouse = await connect();      the hello; every later connect() gives the same object
//   setup(lighthouse);                       its handlers registered (a test gives FakeLighthouse's object to the same)
//   await lighthouse.run();                  served until the platform closes the connection; then its cleanup
//
// A process the platform starts is marked (LIGHTHOUSE_APP): importing @lighthouse/app there takes the protocol's stdin and
// stdout at once (stdio.ts), so what is printed lands in its log; its children inherit neither the pipes nor the mark,
// and their connect() rejects (kind "not_started": no app of their own) -- unless one is another app, its own manifest
// another's (a program run from the Terminal's shell). (Step 28) Any other process connects to the
// Lighthouse it finds (dial.ts), saying who it is, and runs: connected again each time it is lost, its handlers kept;
// meanwhile its calls fail "gone" and `lighthouse.connected` says so. Its [[schedules]] run on its own clock (clock.ts).
import { compatible, type Message } from "@lighthouse/protocol";
import type { Readable, Writable } from "node:stream";
import { PROTOCOL } from "./calls.gen.ts";
import { LighthouseError, Invalid, Refused } from "./errors.ts";
import { makeLighthouse, makeHere } from "./object.ts";
import { Pipe } from "./pipe.ts";
import { Session } from "./session.ts";
import { heldClock, NAME_ENV, startedName, takeStdio } from "./stdio.ts";
import type { Lighthouse } from "./types.ts";
import { Clock, clockFile, schedulesOf } from "./clock.ts";
import {
  address,
  AGAIN,
  CHILD_ENV,
  closedPipe,
  GROUP_ENV,
  manifestData,
  manifestFolder,
  openSocket,
  PLACE_ENV,
} from "./dial.ts";

export const VERSION = "0.1.0";
/** What its hello says it is. */
export const LIBRARY = `@lighthouse/app ${VERSION}`;

/** Why a side speaking `mine` can't work with one speaking `theirs`, in the words both sides say; null: they can. */
export function refusal(mine: string, theirs: unknown, who: string, me: string): string | null {
  if (theirs && compatible(mine, theirs)) return null;
  return (
    `${who} speaks Lighthouse's app protocol ${String(theirs || "(none)")} and ${me} speaks ${mine}: a different major ` +
    `version, so they refuse each other. Update whichever is older (the platform, or the app's @lighthouse/app).`
  );
}

/** A Session over `input` and `output`, app `name`'s: the hellos (the app's first), then the object made. Refused: the
 * platform refused it, or speaks another major; Gone: it ended before its hello. */
export async function connectOver(input: Readable, output: Writable, name: string): Promise<Session> {
  const pipe = new Pipe(input, output, `${name}'s connection to Lighthouse`);
  // `reattach`: it takes the platform attaching it again mid-session (session.ts), said again as its answer to one
  const mine = { protocol: PROTOCOL, app: name, library: LIBRARY, reattach: true };
  pipe.send({ hello: mine });
  const first: Message | null = await pipe.first();
  if (!first) throw new LighthouseError(`${name}: Lighthouse ended before saying hello (${pipe.why})`, "gone");
  const hello = first.hello as Record<string, unknown> | undefined;
  if (!hello || typeof hello !== "object") {
    pipe.close("its first message was not a hello");
    throw new Invalid(`${name}: Lighthouse's first message was not a hello: ${JSON.stringify(first).slice(0, 200)}`);
  }
  const said = (hello.refused as string) || refusal(PROTOCOL, hello.protocol, "Lighthouse", name);
  if (said) {
    pipe.close(said);
    throw new Refused(String(said));
  }
  const session = new Session(name, pipe, hello, mine, (theirs) =>
    refusal(PROTOCOL, theirs.protocol, "Lighthouse", name),
  );
  session.makeHere = (i) => makeHere(session, i);
  session.lighthouse = makeLighthouse(session);
  return session;
}

let connected: Promise<Lighthouse> | null = null;

/** (step 28) Where an app Lighthouse did not start connects, and what it says of itself: as lighthouse_app's connect(). */
export interface ConnectOptions {
  /** Lighthouse's address (none: LIGHTHOUSE_URL, else the home's run/address.json) */
  url?: string;
  /** its manifest: the data, an app.toml or its folder (none: LIGHTHOUSE_MANIFEST, else ./app.toml) */
  manifest?: string | Record<string, unknown>;
  /** its instance's group (none: LIGHTHOUSE_GROUP, else [start] group, else "default") */
  group?: string;
  /** its instance's folder, an app opened per folder */
  folder?: string;
  /** the folder of the list its window is filed in as it first opens (none: LIGHTHOUSE_PLACE) */
  place?: string;
  /** (1.8) it has a window of its own: true, or {bundle, url} */
  window?: boolean | { bundle?: string; url?: string };
  /** (1.8) how Lighthouse starts it while it isn't running: true, as this process was started; or {command, cwd, env} */
  launch?: boolean | { command: string[]; cwd?: string; env?: Record<string, string> };
}

/** This process's `lighthouse` object: the first call says hello to the platform; every later one gives the same object.
 * Its handlers are served once the program says `lighthouse.run()`. A process the platform started says hello over its
 * stdin and stdout -- the platform refusing it (another major): said on stderr, and the process ends (exit status 3);
 * its input ending before its hello: exit status 1. (Step 28) Any other connects to the Lighthouse it finds (the module's
 * doc; `options`). Rejected (kind "not_started"): a process an app started (LIGHTHOUSE_APP_PARENT). */
export function connect(options: ConnectOptions = {}): Promise<Lighthouse> {
  connected ||= (async () => {
    const name = startedName();
    if (!name && process.env[CHILD_ENV]) return dialed({ ...options, manifest: ownManifest(options.manifest) });
    if (!name) return dialed(options);
    const { input, output } = takeStdio();
    heldClock();
    try {
      return (await connectOver(input, output, name)).lighthouse;
    } catch (e) {
      console.error(`${name}: ${(e as Error).message}`);
      process.exit(e instanceof Refused ? 3 : 1);
    }
  })();
  return connected;
}

/** (step 28) A child of an app's process: its manifest's data, where it is an app of its own -- not its parent's, nor
 * none (a helper the app runs, which would connect as the app); else LighthouseError "not_started". Another app's program
 * run from one (typed in the Terminal's shell, an agent's command through the Executor) is its own, and connects. */
function ownManifest(given: ConnectOptions["manifest"]): Record<string, unknown> {
  const parent = String(process.env[CHILD_ENV]);
  let data: Record<string, unknown> = {};
  try {
    data = manifestData(given);
  } catch {
    // (none: refused below)
  }
  if (!data.name || String(data.name) === parent)
    throw new LighthouseError(
      `not started by Lighthouse: a process ${parent} started is no app of its own (test an app with ` +
        "@lighthouse/app/testing's FakeLighthouse)",
      "not_started",
    );
  return data;
}

/** (step 28) The `lighthouse` object of an app Lighthouse did not start (connect's): its manifest read, connected to the
 * Lighthouse it finds -- or not yet: it runs without one -- and connected again each time it is lost. */
async function dialed(o: ConnectOptions): Promise<Lighthouse> {
  const data = manifestData(o.manifest);
  const name = String(data.name || "");
  if (!name) throw new Invalid("its manifest names no app (`name`)");
  process.env[CHILD_ENV] = name; // (its children: no app of their own)
  const say = (text: string) => console.error(`${name}: ${text}`);
  const what = `${name}'s connection to Lighthouse`;
  const group = o.group || process.env[GROUP_ENV] || "";
  const place = o.place || process.env[PLACE_ENV] || "";
  const window = o.window ? { pid: process.pid, ...(typeof o.window === "object" ? o.window : {}) } : null;
  const launch =
    o.launch === true
      ? {
          command: [process.execPath, ...process.execArgv, ...process.argv.slice(1)],
          cwd: process.cwd(),
          env: Object.fromEntries(
            ["NODE_PATH", "PATH"].filter((k) => process.env[k]).map((k) => [k, String(process.env[k])]),
          ),
        }
      : o.launch || null;
  const check = (theirs: Record<string, unknown>) => refusal(PROTOCOL, theirs.protocol, "Lighthouse", name);
  const session = new Session(name, closedPipe("not connected", what), { label: data.label }, {}, check);
  session.redials = true;
  session.panel = [manifestFolder(o.manifest), data];
  session.makeHere = (i) => makeHere(session, i);
  session.lighthouse = makeLighthouse(session);
  try {
    session.clock = new Clock(
      schedulesOf(data),
      (schedule, due) => {
        const fn = session.handlers.scheduled.get(schedule);
        if (!fn) throw new Error(`no handler for its schedule ${JSON.stringify(schedule)} (lighthouse.schedules.on)`);
        return (fn as (due: number) => unknown)(due);
      },
      clockFile(name),
    );
  } catch (e) {
    say(`its schedules not run: ${(e as Error).message}`);
  }
  let stopped = false;
  void session.stopped.then(() => (stopped = true));
  const once = async (): Promise<boolean> => {
    const where = address(o.url);
    if (!where) {
      say(
        "no Lighthouse found (no run/address.json in $LIGHTHOUSE_HOME or ~/.lighthouse, no LIGHTHOUSE_URL): running without it",
      );
      return false;
    }
    let pipe;
    try {
      pipe = await openSocket(where, what);
    } catch (e) {
      say(`Lighthouse at ${where} not reached (${(e as Error).message}): running without it, trying again`);
      return false;
    }
    const mine: Record<string, unknown> = {
      protocol: PROTOCOL,
      app: name,
      library: LIBRARY,
      manifest: data,
      pid: process.pid,
    };
    for (const [k, v] of Object.entries({
      group,
      folder: o.folder,
      place,
      instance: session.lastInstance,
      window,
      launch,
    }))
      if (v) mine[k] = v;
    pipe.send({ hello: mine });
    const first = await pipe.first();
    const hello = first?.hello as Record<string, unknown> | undefined;
    if (!hello || typeof hello !== "object") {
      pipe.close("no hello");
      return false;
    }
    const said = (hello.refused as string) || check(hello);
    if (said) {
      pipe.close(said);
      say(`Lighthouse at ${where}: ${said}`);
      if (hello.refused) session.stop(); // (it refuses this app: trying again changes nothing)
      return false;
    }
    session.rejoin(pipe, hello);
    say(`connected to Lighthouse (${where})`);
    for (const e of session.each) void e.start((d) => session.at(d).instance); // (each instance open now followed)
    return true;
  };
  await once();
  void (async () => {
    let wait = AGAIN[0];
    while (!stopped) {
      if (session.up()) {
        await Promise.race([session.pipe.closed, session.stopped]);
        if (stopped) return;
        wait = AGAIN[0];
        say("connection to Lighthouse lost: connecting again");
      }
      // (held: the process runs on between its connections, as it does while one is open -- until close())
      let timer: NodeJS.Timeout | undefined;
      await Promise.race([new Promise((ok) => (timer = setTimeout(ok, wait))), session.stopped]);
      clearTimeout(timer);
      if (stopped) return;
      if (!(await once())) wait = Math.min(wait * 2, AGAIN[1]);
    }
  })();
  return session.lighthouse;
}

// In a process the platform started, the protocol's pipes are taken as the SDK is first imported (the module's doc).
if (process.env[NAME_ENV]) {
  takeStdio();
  heldClock();
}
