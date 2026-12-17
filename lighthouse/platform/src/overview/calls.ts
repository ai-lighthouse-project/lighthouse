// The system tier's `home` calls (the definition's SYSTEM): the whole home read and followed, for Lighthouse's own apps --
// the Sidebar, Monitor, Groups, Notifications, the Launcher -- and the compositor, each answered by what answers the
// page's route (the Python server's application_layer/server/apps/home.py, rule by rule):
//
//     home.read       GET /api/home: the shared read (home.ts's `read`: one read for every stream a change woke), cut
//                     to `topics` (topics.ts's homeOf) -- every group's open apps read once first, where its
//                     `instances` are followed (`everyGroup`: as the page reads each group's, listing its apps)
//     home.watch      /api/stream's `home` and `home-patch`: woken by the hub as the page's stream is, the home whole
//                     first ({home, v}), then each read's changes from the one sent before ({v, base, changes}:
//                     versions.ts's `since`, made once for every stream at that base), cut to `topics` (changesOf)
//     apps.list       GET /api/apps: the apps found, each app's on_task as the user chose it, the group's tasks
//
// (home.seen, POST /api/seen, is the marks'.) Each is `fn(c, args)`; a stream's cancel is its call's signal. The agent
// layer's refusal of a call answers by its kind (calls.py's `serve`: not_found 404, refused 403, gone 410, invalid
// 400, else 502).
import { AppError, type Answer, type CallContext, Streamed } from "../interfaces/dispatch.ts";
import { textOf } from "../shared/text.ts";
import type { Change } from "./patch.ts";
import { quiet } from "./patch.ts";
import { changesOf, homeOf } from "./topics.ts";
import type { Overview } from "./overview.ts";
import { notReadNow, errorName } from "./overview.ts";
import type { Version } from "./versions.ts";

type Row = Record<string, unknown>;

/** The home's fields a call follows (`topics`): none named, all of them. As Python iterated what it was given: a
 * string's characters, an object's keys; anything else no list of names. */
export function topicsOf(a: Row): string[] | null {
  const got = a.topics;
  if (got === undefined || got === null) return null;
  let names: unknown[];
  if (typeof got === "string") names = Array.from(got);
  else if (Array.isArray(got)) names = got;
  else if (typeof got === "object") names = Object.keys(got);
  else {
    const kind = typeof got === "number" ? (Number.isInteger(got) ? "int" : "float") : "bool";
    throw new TypeError(`'${kind}' object is not iterable`);
  }
  if (!names.every((t) => typeof t === "string" && t)) throw new AppError("topics: the home's fields, by name", 400);
  return names as string[];
}

/** Every group's open apps read, once (relationships/' instances, each group once a process), for a call that follows
 * the home's `instances` -- the home lists those of the groups read so far, as the page's list of each group's apps
 * reads
 * them. Not read now (the agent layer's trouble): those read so far, as before. */
async function everyGroup(home: Overview, topics: string[] | null): Promise<void> {
  if (topics !== null && !topics.includes("instances")) return;
  let names: string[];
  try {
    names = (await home.parts.agents.call("group_names", {})) as string[];
  } catch (err) {
    home.parts.say(`platform: the groups' apps not read now (${(err as Error)?.message ?? err})`);
    return;
  }
  await home.parts.instances.loadGroups(names);
}

/** The home now (GET /api/home), its fields `topics` alone, and `now`. */
async function read(home: Overview, a: Row): Promise<Row> {
  const topics = topicsOf(a);
  await everyGroup(home, topics);
  const got = await home.read();
  return topics !== null ? homeOf(got, topics) : got;
}

/** The home as it changes (module doc): {home, v} first, then {v, base, changes} for each read that changes what is
 * followed -- each read once for every stream a change woke, and also as time alone changes it (Running, Idle), looked
 * at every KEEPALIVE; a read the platform's database keeps locked past its wait skipped, the next taken. */
function watch(home: Overview, c: CallContext, a: Row): Streamed {
  const topics = topicsOf(a);
  const held: { wake(): void }[] = []; // its watch on the hub, once the stream runs: woken to cancel
  const cancelled = () => c.signal.aborted;
  async function* items(): AsyncGenerator<Row> {
    const w = home.watch(null, null);
    held.push(w);
    let sent: Version | null = null; // the read last sent: the changes are from it
    try {
      await everyGroup(home, topics);
      while (!cancelled()) {
        const woken = await w.wait(home.timing.keepalive * 1000);
        if (cancelled()) return;
        if (woken && sent !== null) await sleep(home.timing.coalesce * 1000); // the rest of a burst
        const [changed] = w.take();
        if (!(changed || !woken)) continue;
        let got: Version | null;
        try {
          got = await home.versioned(woken);
        } catch (err) {
          if (!notReadNow(err)) throw err;
          home.parts.say(`platform: home.watch's home not read now (${(err as Error)?.message ?? err})`);
          got = null;
        }
        if (got === null || got === sent) continue;
        if (sent === null) {
          sent = got;
          yield { home: topics !== null ? homeOf(got.home, topics) : got.home, v: got.v };
          continue;
        }
        let changes: Change[] = got.since(sent);
        if (topics !== null) changes = changesOf(changes, topics);
        if (!quiet(changes)) {
          const base = sent;
          sent = got;
          yield { v: got.v, base: base.v, changes };
        }
      }
    } finally {
      home.drop(w);
    }
  }
  c.signal.addEventListener("abort", () => held.forEach((w) => w.wake()), { once: true });
  return new Streamed(items(), () => held.forEach((w) => w.wake()));
}

/** The apps found, those broken, and -- `group` named -- its open instances, the agents attached to each, the list's
 * tree (its tasks among it: `nodes`, `items`) and when it was read (GET /api/apps: apps/' list, each app's on_task as
 * the user chose it). */
async function appsList(home: Overview, a: Row): Promise<Row> {
  const group = textOf(a.group);
  const got = await home.parts.listed(group || null);
  if (!group) return got;
  const now = home.parts.now(); // (taken before the tree is read: no later than it is)
  return { ...got, ...home.parts.places.listTree(), now };
}

/** The calls overview/ answers, for the gate. */
export function answers(home: Overview): Record<string, Answer> {
  return {
    "home.read": refusals((_c, a) => read(home, a)),
    "home.watch": refusals((c, a) => watch(home, c, a)),
    "home.launch_options": refusals(async (c, a) => {
      if (!c.who.firstParty || c.who.name !== "launcher") throw new AppError("Launcher only", 403);
      return home.launchOptions(a.recent === true);
    }),
    "apps.list": refusals((_c, a) => appsList(home, a)),
  };
}

/** The agent layer's refusal of a call answered by its kind (calls.py's `serve`). */
const STATUS: Readonly<Record<string, number>> = { not_found: 404, refused: 403, gone: 410, invalid: 400 };

function agentRefusal(err: unknown): AppError | null {
  if (err instanceof AppError || !err || typeof err !== "object") return null;
  const kind = (err as { kind?: unknown }).kind;
  if (typeof kind !== "string" || errorName(err) === (err as Error).name) return null;
  return new AppError((err as Error).message, STATUS[kind] ?? 502);
}

function refusals(fn: Answer): Answer {
  return async (c, a) => {
    try {
      return await fn(c, a);
    } catch (err) {
      throw agentRefusal(err) ?? err;
    }
  };
}

const sleep = (ms: number) => new Promise<void>((ok) => setTimeout(ok, ms));
