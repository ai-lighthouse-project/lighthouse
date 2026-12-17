// An app's events (application_layer/server/app_host.py's `insert`, `read`, `_read`; app_events.py): its event types as
// the host declares them to the log before their events -- plain data, made of what the manifest says -- and the host's
// records of each app declared the same way; what an app may put in (`checkedInsert`) and how what it reads is said.
//
//   HOST_TYPES            the host's records of each app (HOST_RECORDS), each with the host's properties
//   hostType(name)        one of HOST_TYPES, by its name
//   eventType(e)          one of an app's [[events]] as the host declares it: the host's properties first
//   checkedInsert(...)    an app's `events` (the log's insert shape) after the host's checks: each of a type it may
//                         insert (its own, declared; or a context type, in the shape the agent layer's policies read,
//                         with readable `text`); its own properties none of the host's, and declared on its type; the
//                         host's properties (`app`, `instance`) set here, which the app cannot set itself; an event's
//                         `id` made the app's own ("<app>:<instance>:<id>": one app's ids never another's); a
//                         context_stream's stream named for the instance it is from ("Browser · work (<id>)"); a context
//                         event put in with no channel naming its group (`group`), for the policy to show only to that
//                         group's agents (the home's one database); (1.6) an executor's `file_touched`, in its
//                         caller's channel alone, its id kept as it gives it -- the shape every `file_touched` record
//                         has (apps/executor/executor/records.py's), so a call is recorded once whoever records it
import {
  checkedEvent,
  CONTEXT_TYPES,
  eventOf,
  HOST_PROPERTIES,
  HOST_PROPERTY_NAMES,
  HOST_RECORDS,
  mayInsert,
  checkedOf,
  EXECUTOR_TYPES,
  type EventDef,
  type Manifest,
} from "@lighthouse/protocol";
import type { EventType, Instance } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";

const hostProperties = () =>
  HOST_PROPERTIES.map(([name, required, identifies]) => ({ name, required, identifies }) as EventType["properties"][0]);

export const HOST_TYPES: readonly EventType[] = HOST_RECORDS.map((name) => ({ name, properties: hostProperties() }));

/** The host's record `name` (one of HOST_RECORDS) as the host declares it. Error: not one. */
export function hostType(name: string): EventType {
  const t = HOST_TYPES.find((x) => x.name === name);
  if (!t) throw new Error(name);
  return t;
}

/** One of an app's [[events]] as the host declares it: the host's properties before its own. A record: no policy
 * groups it, so it never reaches a context. */
export function eventType(e: EventDef): EventType {
  return {
    name: e.name,
    properties: [
      ...hostProperties(),
      ...e.properties.map((p) => ({ name: p.name, required: p.required, identifies: p.identifies })),
    ],
  };
}

/** The stream an app's message to its agents is told in, named for the instance it is from -- "Browser · work
 * (<id>)" -- so an agent that may use several of the app's tells them apart, and names it in a call (`instance`). */
export function streamOf(stream: string, instance: Pick<Instance, "id" | "name">): string {
  return instance.name ? `${stream} · ${instance.name} (${instance.id})` : `${stream} (${instance.id})`;
}

const isContext = (t: string) => (CONTEXT_TYPES as readonly string[]).includes(t);
/** (1.6) A type the agent layer declares that an executor puts in: not the app's own, not declared here. */
const isExecutors = (m: Manifest, t: string) => m.executor && (EXECUTOR_TYPES as readonly string[]).includes(t);

/** Python's str(e)[:120] of something not an event, near enough: its JSON. */
const shown = (e: unknown) => {
  try {
    return String(JSON.stringify(e)).slice(0, 120);
  } catch {
    return String(e).slice(0, 120);
  }
};

/** The events app `m` puts in for `instance` (module doc) -> [events, the types to declare first]. AppError: refused.
 * `merged`: whether every group's log is the home's one database (asked once, where an event needs it). */
export async function checkedInsert(
  m: Manifest,
  instance: Instance,
  events: unknown,
  channel: string | null,
  merged: () => Promise<boolean>,
  now: () => number,
): Promise<[Record<string, unknown>[], EventType[]]> {
  if (!Array.isArray(events) || !events.length) throw new AppError("events: a list of {type, payload, ...}");
  const out: Record<string, unknown>[] = [];
  const declared = new Map<string, EventType>();
  let isMerged: boolean | null = null;
  const name = m.name;
  for (let e of events as unknown[]) {
    if (
      !e ||
      typeof e !== "object" ||
      Array.isArray(e) ||
      typeof (e as Record<string, unknown>).type !== "string" ||
      !("payload" in (e as object))
    )
      throw new AppError(`not an event: ${shown(e)}`);
    const t = (e as Record<string, unknown>).type as string;
    if (!mayInsert(checkedOf(m), t))
      throw new AppError(
        `${t}: not an event type ${name} may insert (its own, declared, or ${CONTEXT_TYPES.join(" or ")})`,
        403,
      );
    if (isContext(t)) {
      const given = (e as Record<string, unknown>).payload as Record<string, unknown> | null;
      const stamped = given && typeof given === "object" && typeof given.timestamp === "number";
      try {
        e = checkedEvent(e);
      } catch (err) {
        throw new AppError((err as Error).message);
      }
      if (!stamped) (e as { payload: Record<string, unknown> }).payload.timestamp = now(); // (the platform's one clock)
    }
    const ev = e as Record<string, unknown>;
    const own = ev.properties ?? {};
    if (
      !own ||
      typeof own !== "object" ||
      Array.isArray(own) ||
      Object.keys(own).some((k) => HOST_PROPERTY_NAMES.includes(k))
    )
      throw new AppError(`${t}: properties are an object, without the host's (${HOST_PROPERTY_NAMES.join(", ")})`);
    if (isExecutors(m, t) && channel === null)
      throw new AppError(`${t}: an executor's, put in the channel of the agent whose call it served`);
    if (!isContext(t) && !isExecutors(m, t)) {
      const def = eventOf(m, t) as EventDef;
      const known = new Set(def.properties.map((p) => p.name));
      const extra = Object.keys(own).filter((k) => !known.has(k));
      if (extra.length) throw new AppError(`${t}: declares no property ${extra.join(", ")}`);
      declared.set(t, eventType(def));
    }
    let payload = ev.payload;
    const p = payload as Record<string, unknown>;
    if (
      t === "context_stream" &&
      p &&
      typeof p === "object" &&
      !Array.isArray(p) &&
      typeof p.stream === "string" &&
      !p.stream.includes(instance.id)
    )
      payload = { ...p, stream: streamOf(p.stream, instance) };
    if (channel === null && isContext(t) && payload && typeof payload === "object" && !Array.isArray(payload)) {
      if (isMerged === null) isMerged = await merged();
      if (isMerged) payload = { ...(payload as object), group: instance.gatherer };
    }
    const made: Record<string, unknown> = {
      type: t,
      payload,
      ...(typeof ev.text === "string" ? { text: ev.text } : {}),
      properties: { ...(own as object), app: name, instance: instance.id },
    };
    if (ev.id) made.id = isExecutors(m, t) ? String(ev.id) : `${name}:${instance.id}:${String(ev.id)}`;
    out.push(made);
  }
  return [out, [...declared.values()]];
}

/** `read`'s events (AgentAPI's `app_events`), each as the app reads it (app_host.py's `_read`): its own types, the
 * host's records and the context types, those the instance's properties name; any other, those in its agents'
 * channels (`attached`) -- oldest first, at most `limit`. (1.25) Each names its agent `agent` (AppEvent's: its
 * properties' `channel`, as stored); null, one of no agent's. */
export async function readEvents(
  appEvents: (args: Record<string, unknown>) => Promise<Record<string, unknown>[]>,
  instance: Pick<Instance, "id" | "app" | "gatherer">,
  types: string[],
  after: number,
  channel: string | null,
  attached: string[],
  limit: number,
): Promise<Record<string, unknown>[]> {
  const own = types.filter(
    (t) => t.startsWith(instance.app + ".") || (HOST_RECORDS as readonly string[]).includes(t) || isContext(t),
  );
  const theirs = types.filter((t) => !own.includes(t));
  const got: Record<string, unknown>[] = [];
  if (own.length)
    got.push(
      ...(await appEvents({
        group: instance.gatherer,
        types: own,
        after,
        agent: channel,
        limit,
        properties: { app: instance.app, instance: instance.id },
      })),
    );
  if (theirs.length && attached.length)
    got.push(
      ...(await appEvents({ group: instance.gatherer, types: theirs, after, agent: channel, agents: attached, limit })),
    );
  got.sort((a, b) => Number(a.row) - Number(b.row));
  return got.slice(0, limit).map((e) => ({
    row_id: e.row,
    type: e.type,
    payload: e.payload,
    text: e.text ?? null,
    at: e.at ?? null,
    agent: typeof e.agent === "string" && e.agent ? e.agent : null,
    properties: e.properties,
  }));
}
