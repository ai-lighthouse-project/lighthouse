// Patches between two versions of the home: the records that changed (records.ts), each once (the Python server's
// application_layer/server/sync/patch.py, rule by rule).
//
//     diff(old, new)        the changes that make `old` `new`
//     quiet(changes)        whether they change nothing but the time the home was read at (`now`)
//
// (Its `apply` -- `home` with changes made: `new` exactly, its lists in their order, and a record's fields in theirs
// but where their order alone changed -- is the followers' alone: @lighthouse/protocol's `applyHomePatch`, which the page
// and the shell's apps run, held to the same cases. The platform never applies a patch.)
//
// A change names its record by its kind and id, and is one of
//
//     {kind, id, set: {field: value}, unset: [field]}    some of its own fields, each new or changed (`set`), or gone
//                                                        (`unset`): either may be left out
//     {kind, id, put: value}                             the record whole, all it holds in it: one new, one whose own
//                                                        fields `set` would leave in another order (a field new among
//                                                        the others), or one that is no record of parts (records.ts)
//     {kind, id, delete: true}                           gone, all it holds with it
//
// A field that holds records is set to their keys (records.ts: the record's own fields), so the records it holds and
// their order are its own: one new is put, one gone deleted, one changed has its own change.
//
// Both homes are as JSON has them (their keys strings, their lists lists): what the page has. Two values are the same
// when they are equal as JSON values (`same`): objects by their keys whatever their order, lists in order, the rest by
// value and type.
import { HOME, type Fields, type Key, type Kind, parts } from "./records.ts";

export type { Key };

/** One record's change (module doc). */
export interface Change {
  kind: string;
  id: Key[];
  set?: Fields;
  unset?: string[];
  put?: unknown;
  delete?: true;
}

/** The changes that make the home `old` `new` (module doc): none, for the same. */
export function diff(old: unknown, now: unknown): Change[] {
  const out: Change[] = [];
  compare(HOME, [], old, now, out);
  return out;
}

function compare(kind: Kind, id: Key[], old: unknown, now: unknown, out: Change[]): void {
  if (same(old, now)) return;
  const was = parts(kind, old);
  const is = parts(kind, now);
  if (was === null || is === null || !sameOrder(was[0], is[0])) {
    out.push({ kind: kind.name, id, put: now });
    return;
  }
  const [oldOwn, oldHeld] = was;
  const [newOwn, newHeld] = is;
  const change: Change = { kind: kind.name, id };
  const changed: Fields = {};
  let anyChanged = false;
  for (const [f, v] of Object.entries(newOwn))
    if (!Object.hasOwn(oldOwn, f) || !same(oldOwn[f], v)) {
      changed[f] = v;
      anyChanged = true;
    }
  const gone = Object.keys(oldOwn).filter((f) => !Object.hasOwn(newOwn, f));
  if (anyChanged) change.set = changed;
  if (gone.length) change.unset = gone;
  if (anyChanged || gone.length) out.push(change);
  for (const [field, inner] of Object.entries(kind.holds)) {
    const olds = oldHeld.get(field) ?? new Map<Key, unknown>();
    const news = newHeld.get(field) ?? new Map<Key, unknown>();
    for (const [key, value] of news) {
      if (olds.has(key)) compare(inner, [...id, key], olds.get(key), value, out);
      else out.push({ kind: inner.name, id: [...id, key], put: value });
    }
    for (const key of olds.keys()) if (!news.has(key)) out.push({ kind: inner.name, id: [...id, key], delete: true });
  }
}

/** Whether `apply` gives the record's fields in their new order: those it keeps in the order they had, those new
 * after them. */
function sameOrder(oldOwn: Fields, newOwn: Fields): boolean {
  const order = [
    ...Object.keys(oldOwn).filter((f) => Object.hasOwn(newOwn, f)),
    ...Object.keys(newOwn).filter((f) => !Object.hasOwn(oldOwn, f)),
  ];
  const now = Object.keys(newOwn);
  return order.length === now.length && order.every((f, i) => f === now[i]);
}

/** Whether the changes change nothing but `now`, the time the home was read at: no change for a page to be sent. */
export function quiet(changes: readonly Change[]): boolean {
  return changes.every((c) => {
    if (c.kind !== "home") return false;
    const keys = Object.keys(c);
    if (keys.length !== 3 || !keys.includes("kind") || !keys.includes("id") || !keys.includes("set")) return false;
    return Object.keys(c.set ?? {}).every((f) => f === "now");
  });
}

/** Whether two JSON values are equal (module doc). */
export function same(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a === null || b === null || typeof a !== "object" || typeof b !== "object") return false;
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) if (!same(a[i], b[i])) return false;
    return true;
  }
  const ka = Object.keys(a);
  if (ka.length !== Object.keys(b).length) return false;
  for (const k of ka) if (!Object.hasOwn(b, k) || !same((a as Fields)[k], (b as Fields)[k])) return false;
  return true;
}
