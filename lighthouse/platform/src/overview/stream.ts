// The page's one stream of the home and the actors it shows, GET /api/stream (the hub wakes it: hub.ts; the Python
// server's application_layer/server/api/stream.py, rule by rule).
//
// Server-sent events, until the page goes: `home` (the shared read: home.ts) and, with `gatherer` and `channel`,
// `agent` (AgentAPI's `detail`: the Details view's) at once -- each sent as soon as it is read -- then again each time
// they change. What Chat shows of an actor's conversation is not here: Chat's backend makes it (apps/chat).
//
// Woken by the hub, which the agent layer's changes ring -- its notifications or its fallback check, as AgentAPI's
// `rings` brings them -- what the harness's own record of a session says (the user writing to it as it works, a
// question answered in its terminal, Esc) among them -- and every KEEPALIVE seconds a comment, or `home` if the time
// alone changed it (Running/Idle). `also` (JSON [[G2, C2], ...]): the page's other actors, its other panes, each sent
// the same way as `actor` {gatherer, channel, agent}: one stream for all a page shows, as a browser keeps few open.
// `agent` false (`agent=0`): no `agent`, nor an actor's -- the page follows each agent's detail through its `lighthouse`
// (agents.view: the Details view's), not read twice: the home alone, no `actor` (the page's own).
//
// The home is sent whole once, `home` with `v`, its read's version (the hub's), then as `home-patch` {v, base,
// changes}: the changes to it from the read sent before, `base` that one's `v` (versions.ts's `since`, made once for
// every stream at that base). A page that can't make the new home from the one it has reopens the stream, which sends
// it whole again.
import type { Handler, Req, Res } from "../interfaces/http.ts";
import { dumps, notFound } from "../shared/http_answers.ts";
import type { Overview } from "./overview.ts";
import { MAX_ALSO, notReadNow, errorName } from "./overview.ts";
import { quiet } from "./patch.ts";
import type { Version } from "./versions.ts";

type Row = Record<string, unknown>;

/** A comment: the stream still there, nothing to tell. */
export const KEEPALIVE_EVENT = Buffer.from(": keepalive\n\n");

/** One server-sent event, as the page reads it (JSON as Python's json.dumps writes it). */
export function event(name: string, value: unknown): Buffer {
  return Buffer.from(`event: ${name}\ndata: ${dumps(value)}\n\n`, "utf8");
}

/** A stream's `also`: [[gatherer, channel], ...] as JSON, each a pair of strings, its group named; what is not one is
 * left out; MAX_ALSO at most. */
export function pairs(raw: string | undefined): [string, string][] {
  let got: unknown;
  try {
    got = raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
  if (!Array.isArray(got)) return [];
  return got
    .filter(
      (p): p is [string, string] =>
        Array.isArray(p) && p.length === 2 && p.every((x) => typeof x === "string") && !!p[0],
    )
    .map(([g, c]): [string, string] => [g, c])
    .slice(0, MAX_ALSO);
}

/** What a stream compares to send only a change: the value, less the time it was read at (agent_pane.py's
 * `signature`: JSON with its keys sorted). */
export function signature(value: unknown): string {
  if (value && typeof value === "object" && !Array.isArray(value))
    value = Object.fromEntries(Object.entries(value).filter(([k]) => k !== "now"));
  return sorted(value);
}

function sorted(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(sorted).join(",")}]`;
  if (v && typeof v === "object")
    return `{${Object.keys(v)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${sorted((v as Row)[k])}`)
      .join(",")}}`;
  return JSON.stringify(v ?? null);
}

/** A query's yes or no as the Python server's route took it (pydantic's bool: 1/0, true/false, yes/no, on/off, t/f,
 * y/n, in any case); undefined for any other word (the route then not found, as FastAPI's validation answered). */
export function yesNo(raw: string | undefined, otherwise: boolean): boolean | undefined {
  if (raw === undefined) return otherwise;
  const w = raw.toLowerCase();
  if (["1", "true", "t", "yes", "y", "on"].includes(w)) return true;
  if (["0", "false", "f", "no", "n", "off"].includes(w)) return false;
  return undefined;
}

/** What the agent layer recorded of an agent's calls and reads (AgentAPI's `detail`: the Details view's), or {error}
 * (agent_pane.py's `detail_of`: the pane shows it; its stream stays up). */
export async function detailOf(home: Overview, group: string, channel: string): Promise<unknown> {
  try {
    return await home.parts.agents.call("detail", { agent: channel, group });
  } catch (err) {
    return { error: `${errorName(err)}: ${(err as Error)?.message ?? err}` };
  }
}

/** GET /api/stream (module doc). */
export function streamRoute(home: Overview): Handler {
  return (req: Req): Res => {
    const q = req.query;
    const details = yesNo(q.agent, true);
    if (details === undefined) return notFound();
    const gatherer = q.gatherer ?? null;
    const channel = q.channel ?? null;
    const others = pairs(q.also);
    const watch = home.hub.watch(gatherer, channel, others);
    const sent = new Map<string, string>();
    let gone = false;
    let homeSent: Version | null = null; // the home's read the page has: its patches are from it

    /** The home's read, or null while the platform's database stays locked past its wait (or the agent layer refuses
     * for now): the page keeps the one it has, and the stream reads it again at its next wake, or KEEPALIVE on. */
    const homeOf = async (woken: boolean): Promise<Version | null> => {
      try {
        return await home.versioned(woken);
      } catch (err) {
        if (!notReadNow(err)) throw err;
        home.parts.say(`platform: the home not read now (${(err as Error)?.message ?? err}); kept as the page has it`);
        return null;
      }
    };

    /** The home's event, read: whole first (`home`, with its `v`), then the changes from the read sent last
     * (`home-patch`); null if it was not read now, or nothing changed but the time it was read at. */
    const homeEvent = async (woken: boolean): Promise<Buffer | null> => {
      const read = await homeOf(woken);
      if (read === null || read === homeSent) return null;
      if (homeSent === null) {
        homeSent = read;
        return event("home", { ...read.home, v: read.v });
      }
      const changes = read.since(homeSent);
      if (quiet(changes)) return null;
      const base = homeSent;
      homeSent = read;
      return event("home-patch", { v: read.v, base: base.v, changes });
    };

    /** The event to send for a value read: null if it is what was sent last. */
    const changed = (name: string, kept: string, value: unknown): Buffer | null => {
      const sig = signature(value);
      if (sent.get(kept) === sig) return null;
      sent.set(kept, sig);
      return event(name, value);
    };

    type Read = [string, string | null, () => Promise<unknown>];

    /** What to send next, once woken (or KEEPALIVE passed): [woken, [event, what it is kept as, how it is read]] -- the
     * actor's agent first, the other actors, and the home last: each sent as soon as it is read, so the agent of an
     * actor just picked, or of a pane just opened beside it, waits for no read of the whole home (every actor of every
     * group: the longest read here). The home's is read as its event, kept as nothing here. */
    const nextEvents = async (): Promise<[boolean, Read[]]> => {
      const woken = await watch.wait(home.timing.keepalive * 1000);
      if (gone) return [woken, []]; // the page went: nothing more to read for it
      if (woken && (sent.size || homeSent)) await sleep(home.timing.coalesce * 1000); // the stream's first: no wait
      const [homeChanged, agent, which] = watch.take();
      const out: Read[] = [];
      if (details && agent && gatherer && channel !== null)
        out.push(["agent", "agent", () => detailOf(home, gatherer, channel)]);
      for (const i of [...which].sort((a, b) => a - b)) {
        const [g, c] = others[i];
        if (!details) continue; // (nothing of it asked for: the home alone)
        out.push([
          "actor",
          JSON.stringify(["actor", g, c]),
          async () => ({ gatherer: g, channel: c, agent: await detailOf(home, g, c) }),
        ]);
      }
      if (homeChanged || !woken) out.push(["home", null, () => homeEvent(woken)]); // unwoken: the time may have changed it
      return [woken, out];
    };

    async function* events(): AsyncGenerator<Uint8Array> {
      while (!gone) {
        const [woken, out] = await nextEvents();
        let told = false;
        for (const [name, kept, read] of out) {
          if (gone) break;
          const value = await read();
          const chunk = kept === null ? (value as Buffer | null) : changed(name, kept, value);
          if (chunk !== null) {
            told = true;
            yield chunk;
          }
        }
        if (!told && !woken && !gone) yield KEEPALIVE_EVENT;
      }
    }

    /** The stream let go: the hub rings it no more, and its wait ends now. */
    const close = () => {
      gone = true;
      home.hub.drop(watch);
      watch.wake();
    };
    return {
      status: 200,
      headers: {
        "content-type": "text/event-stream",
        "cache-control": "no-store",
        connection: "keep-alive",
        "x-accel-buffering": "no",
      },
      body: Buffer.alloc(0),
      stream: { pieces: events(), close },
    };
  };
}

const sleep = (ms: number) => new Promise<void>((ok) => setTimeout(ok, ms));
