// The home's patches (application_layer/server/sync), as a follower of the home makes them -- the system tier's
// home.watch ({v, base, changes}: the page, the shell's apps): `applyHomePatch(home, changes)` makes the home of a
// patch's version from the home of its base, as the server's `apply` does (lighthouse/platform/src/overview/patch.ts) --
// tested on the same cases (fixtures/home-patches.json, written by tests/test_sync_patch.py: home-patch.test.ts). What
// no change reached is kept as it was, the same objects; neither `home` nor `changes` is changed.
//
// The home is records, each known by its kind and id -- the keys on the way to it from the home: a group by its name,
// an agent by its group's name and its channel. A change is one record's: `set` and `unset` (some of its own fields,
// new or changed, and gone), `put` (the record whole, all it holds in it) or `delete`. A field that holds records is
// set to their keys, in order: the records it holds are those, one new put, one changed changed on its own.

/** A record's key where it is held: a string, or a whole number (a folder's id). */
type Key = string | number;
type Fields = Record<string, unknown>;

/** One record's change (sync/patch.py's): the record by its kind and the keys on the way to it from the home (`id`);
 * some of its fields set and some gone, or it put whole, or deleted. */
export interface HomeChange {
  kind: string;
  id: Key[];
  set?: Fields;
  unset?: string[];
  put?: unknown;
  delete?: boolean;
}

/** Records of one kind (records.py's `Kind`): how each is keyed where it is held -- `key`, the field of each item of a
 * list; null, a map's keys -- and the fields of each that hold records again. */
interface Kind {
  name: string;
  key: string | null;
  holds: Record<string, Kind>;
}

const kind = (name: string, key: string | null = null, holds: Record<string, Kind> = {}): Kind => ({
  name,
  key,
  holds,
});

/** The home's records (records.py's `HOME`): the same kinds, held in the same fields, keyed the same. */
export const HOME: Kind = kind("home", null, {
  gatherers: kind("group", "name", {
    agents: kind("agent", "channel"),
    apps: kind("app", null, { notices: kind("notice", "id") }),
  }),
  saved: kind("saved"),
  nodes: kind("node", "id"),
  items: kind("item"),
  seen: kind("seen"),
  harness_info: kind("harness"),
  app_groups: kind("app_group"),
  instances: kind("instance"),
  app_requests: kind("app_request", "id"),
});

/** The kinds as the server lists them (records.py's `table`): each one's name, key, and where it is held. */
export function kindsTable(): { kind: string; key: string | null; parent: string | null; field: string | null }[] {
  const out: ReturnType<typeof kindsTable> = [];
  const walk = (k: Kind, parent: string | null, field: string | null) => {
    out.push({ kind: k.name, key: k.key, parent, field });
    for (const [name, inner] of Object.entries(k.holds)) walk(inner, k.name, name);
  };
  walk(HOME, null, null);
  return out;
}

/** Each kind's way from the home: [field, kind] at each step, as many as its records' ids have keys. */
const PATHS = new Map<string, [string, Kind][]>();
(function paths(k: Kind, path: [string, Kind][]) {
  PATHS.set(k.name, path);
  for (const [field, inner] of Object.entries(k.holds)) paths(inner, [...path, [field, inner]]);
})(HOME, []);

/** Changes that don't fit the home they are applied to: made from another home, or not made by the server's `diff`. */
export class PatchError extends Error {
  name = "PatchError";
}

const isFields = (v: unknown): v is Fields => v !== null && typeof v === "object" && !Array.isArray(v);
const isKey = (k: unknown): k is Key => typeof k === "string" || Number.isInteger(k);
const has = (o: object, k: string) => Object.hasOwn(o, k);

/** The records a field holds, by key in their order; null when what it holds can't be keyed (records.py's `keyed`). */
function keyed(k: Kind, held: unknown): Map<Key, unknown> | null {
  if (k.key === null) return isFields(held) ? new Map(Object.entries(held)) : null;
  if (!Array.isArray(held)) return null;
  const out = new Map<Key, unknown>();
  for (const item of held) {
    if (!isFields(item) || !has(item, k.key)) return null;
    const key = item[k.key];
    if (!isKey(key) || out.has(key)) return null;
    out.set(key, item);
  }
  return out;
}

/** A record the changes reach: its own change, if it has one, and the records under it they reach, by field and key. */
class Node {
  change: HomeChange | null = null;
  under = new Map<string, Map<Key, Node>>();
  get deleted(): boolean {
    return this.change !== null && this.change.delete === true;
  }
  get put(): boolean {
    return this.change !== null && has(this.change, "put");
  }
}

/** The changes, each at its record's place under the home's. */
function placed(changes: unknown): Node {
  if (!Array.isArray(changes)) throw new PatchError("changes are a list");
  const top = new Node();
  for (const change of changes as unknown[]) {
    if (!isFields(change)) throw new PatchError(`a change is an object: ${JSON.stringify(change)}`);
    const path = typeof change.kind === "string" ? PATHS.get(change.kind) : undefined;
    if (!path) throw new PatchError(`no kind ${JSON.stringify(change.kind)}`);
    const id = change.id;
    if (!Array.isArray(id) || id.length !== path.length || !id.every(isKey))
      throw new PatchError(`${change.kind}: no id ${JSON.stringify(id)}`);
    let node = top;
    path.forEach(([field], i) => {
      const there = node.under.get(field) ?? new Map<Key, Node>();
      node.under.set(field, there);
      node = there.get(id[i]) ?? there.set(id[i], new Node()).get(id[i])!;
    });
    if (node.change !== null) throw new PatchError(`${change.kind} ${JSON.stringify(id)} changed twice`);
    const what = ["set", "unset", "put", "delete"].filter((w) => has(change, w));
    if (!what.length || ((what.includes("put") || what.includes("delete")) && what.length > 1))
      throw new PatchError(`${change.kind} ${JSON.stringify(id)}: set and unset, put, or delete`);
    if (
      (has(change, "delete") && change.delete !== true) ||
      (has(change, "set") && !isFields(change.set)) ||
      (has(change, "unset") && !Array.isArray(change.unset))
    )
      throw new PatchError(`${change.kind} ${JSON.stringify(id)}: not a change`);
    node.change = change as unknown as HomeChange;
  }
  return top;
}

/** `home` with `changes` made: the home of the patch's version, made from the home of its base. A PatchError for
 * changes that don't fit it. */
export function applyHomePatch<T>(home: T, changes: readonly HomeChange[]): T {
  const top = placed(changes);
  if (top.deleted) throw new PatchError("the home deleted");
  return rebuilt(HOME, home, top) as T;
}

/** The record `value` with the changes at `node` and under it made. */
function rebuilt(k: Kind, value: unknown, node: Node): unknown {
  if (node.put) {
    if (node.under.size) throw new PatchError(`${k.name}: put whole, and changed under`);
    return node.change!.put;
  }
  if (node.change === null && !node.under.size) return value;
  if (!isFields(value)) throw new PatchError(`${k.name}: no record of parts to change`);
  const setting: Fields = (node.change?.set as Fields | undefined) ?? {};
  const unsetting = new Set((node.change?.unset ?? []).map(String));
  // its fields in their order, those gone left out, those set in their place -- one new last (a Map keeps its keys'
  // order as an object does, and takes any name, "__proto__" too)
  const out = new Map(Object.entries(value).filter(([f]) => !unsetting.has(f)));
  for (const [f, v] of Object.entries(setting)) out.set(f, v);
  for (const [field, inner] of Object.entries(k.holds)) {
    const under = node.under.get(field) ?? new Map<Key, Node>();
    const isSet = has(setting, field);
    if (!isSet && !under.size) continue;
    const kept = [...under.values()].some((sub) => !sub.deleted);
    if (unsetting.has(field) || (isSet && setting[field] === null)) {
      // gone, or none: what it held too
      if ((isSet && unsetting.has(field)) || kept) throw new PatchError(`${k.name}'s ${field}: gone, and changed`);
      continue;
    }
    const held = value[field];
    const olds = held === undefined || held === null ? new Map<Key, unknown>() : keyed(inner, held);
    if (olds === null) throw new PatchError(`${k.name}'s ${field}: not records`);
    let keys: Key[];
    if (isSet) {
      const given = setting[field];
      if (!Array.isArray(given) || !given.every(isKey) || new Set(given).size !== given.length)
        throw new PatchError(`${k.name}'s ${field}: not keys ${JSON.stringify(given)}`);
      keys = given;
    } else {
      if (held === undefined || held === null) {
        if (kept) throw new PatchError(`${k.name}'s ${field}: none to change`);
        continue;
      }
      keys = [...olds.keys()].filter((key) => !under.get(key)?.deleted);
    }
    const listed = new Set(keys);
    for (const [key, sub] of under)
      if (listed.has(key) === sub.deleted)
        throw new PatchError(`${inner.name} ${JSON.stringify(key)}: ${sub.deleted ? "deleted, and kept" : "not kept"}`);
    const items = keys.map((key): [Key, unknown] => {
      const sub = under.get(key);
      if (olds.has(key)) return [key, sub ? rebuilt(inner, olds.get(key), sub) : olds.get(key)];
      if (sub?.put) return [key, rebuilt(inner, undefined, sub)];
      throw new PatchError(`${inner.name} ${JSON.stringify(key)}: none such`);
    });
    out.set(field, inner.key === null ? Object.fromEntries(items) : items.map(([, item]) => item));
  }
  return Object.fromEntries(out);
}
