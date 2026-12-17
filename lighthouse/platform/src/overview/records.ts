// The home as records, each known by what it is: what a patch of the home names (patch.ts; the Python server's
// application_layer/server/sync/records.py, rule by rule).
//
// A record is a part of the home reached from it through fields that hold records: a list, each item keyed by a field
// of its own, or a map, each value keyed by its key there. Its *kind* says which field (`HOME`); its *id* is the keys
// on the way to it, so ["demo"] is the group demo and ["demo", "5f0c..."] its agent 5f0c.... The home itself is the one
// record of kind "home", id [].
//
//     home         the home's own fields: `now`, `hiding`, `titles`, `gatherer_folders`, ...
//       group      a group (`gatherers`), by its name
//         agent    an agent of the group (`agents`), by its channel
//         app      an app instance's open notifications (`apps`), by the instance
//           notice one of them (`notices`), by its id
//       folders    a group's folders and what is filed in them (`folders`), by the group
//         folder   one of them (`folders`), by its id
//       tasks      a group's tasks and what is in each (`tasks`), by the group
//         task     one of them (`tasks`), by its id
//       saved      a group's actors saved (`saved`), by the group: {channel: when}
//       seen       when the reader last looked at a group's actors (`seen`), by the group: {channel: last}
//       harness    what the page shows of a harness (`harness_info`), by its name
//       app_group  the group an open app is in (`app_groups`), by the instance: the group's name
//       instance   an open app instance (`instances`), by its id: its app, group, title, the user's name for it, its
//                  agents attached
//       app_request an agent's asking to install an app (`app_requests`), by its id
//
// A record's *own* fields are its fields, those that hold records given as the records' keys, in order: a group's own
// `agents` is its agents' channels. A field that holds records may hold null instead (`seen` before any look was kept).
//
// What can't be keyed so -- a list with an item that is not an object, has no key or one another item has too, a key
// that is neither a string nor a whole number -- is no record of parts: the record holding it changes only whole
// (patch.ts).
//
// The kinds are the contract's, the page's copy and the platform's one table: @lighthouse/protocol's `HOME`
// (frontend/packages/protocol/src/home-patch.ts, held to the Python server's by tests/test_sync_patch.py's fixtures).
import { HOME as KINDS } from "@lighthouse/protocol";

/** Records of one kind: their name, how each is keyed where they are held -- `key`, the field of each item of a list;
 * null, a map's keys -- and the fields of each that hold records again (`holds`). */
export interface Kind {
  name: string;
  key: string | null;
  holds: Record<string, Kind>;
}

export const HOME: Kind = KINDS;

/** A record's key where it is held: a string, or a whole number (a folder's id). */
export type Key = string | number;
export type Fields = Record<string, unknown>;

/** Each kind's way from the home: [field, kind] at each step, as many as its records' ids have keys. */
export const PATHS: ReadonlyMap<string, readonly [string, Kind][]> = (() => {
  const found = new Map<string, [string, Kind][]>();
  const walk = (kind: Kind, path: [string, Kind][]) => {
    if (found.has(kind.name)) throw new Error(`two kinds named ${kind.name}: a change names its kind`);
    found.set(kind.name, path);
    for (const [field, inner] of Object.entries(kind.holds)) walk(inner, [...path, [field, inner]]);
  };
  walk(HOME, []);
  return found;
})();

export const isFields = (v: unknown): v is Fields => v !== null && typeof v === "object" && !Array.isArray(v);

/** Whether a value can key a record: a string or a whole number (JSON's, so no true or false). */
export const isKey = (key: unknown): key is Key => typeof key === "string" || Number.isInteger(key);

/** The records a field holds, {key: record} in their order; null when what it holds can't be keyed (module doc). A
 * map's keys are strings; a list's, its items' own (a number stays a number: 1 and "1" are two keys, as in Python). */
export function keyed(kind: Kind, held: unknown): Map<Key, unknown> | null {
  if (kind.key === null) return isFields(held) ? new Map(Object.entries(held)) : null;
  if (!Array.isArray(held)) return null;
  const out = new Map<Key, unknown>();
  for (const item of held) {
    if (!isFields(item) || !Object.hasOwn(item, kind.key)) return null;
    const key = item[kind.key];
    if (!isKey(key) || out.has(key)) return null;
    out.set(key, item);
  }
  return out;
}

/** A record's own fields (module doc) and the records each of its fields holds, {field: {key: record}}; null for a
 * value that is no record of parts: not an object, or holding what can't be keyed. */
export function parts(kind: Kind, value: unknown): [Fields, Map<string, Map<Key, unknown>>] | null {
  if (!isFields(value)) return null;
  const own: Fields = {};
  const held = new Map<string, Map<Key, unknown>>();
  for (const [field, got] of Object.entries(value)) {
    const inner = Object.hasOwn(kind.holds, field) ? kind.holds[field] : undefined;
    if (inner === undefined || got === null || got === undefined) {
      own[field] = got;
      continue;
    }
    const records = keyed(inner, got);
    if (records === null) return null;
    own[field] = [...records.keys()];
    held.set(field, records);
  }
  return [own, held];
}
