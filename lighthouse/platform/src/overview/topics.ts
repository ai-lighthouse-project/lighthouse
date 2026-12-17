// The home as a stream that follows some of its fields alone sends it (home.watch's `topics`): the home with those
// fields, and the changes to them -- made from the changes every stream shares (versions.ts: each read's diff, made
// once), not from a diff of their own (the Python server's application_layer/server/sync/topics.py, rule by rule).
//
//     homeOf(home, topics)         the home's fields `topics` alone, and `now`
//     changesOf(changes, topics)   of the changes, those to the records under those fields, and of the home's own fields
//                                  those -- what makes one such home the next
//
// Each record of the home is held under one of its fields (records.ts: a group under `gatherers`, an agent under its
// group, so under `gatherers` too), so a change belongs to the field its record's path starts at; the home's own record
// is every field's, its `set` and `unset` cut to those followed (a `put` of it whole, to those). The time it was read
// at, `now`, is always followed: a change of it alone is quiet (patch.ts's `quiet`), as for any stream.
import type { Change } from "./patch.ts";
import { HOME, isFields, PATHS, type Fields } from "./records.ts";

/** The home's field a record of `kind` is held under; null for the home's own record (or no such kind). */
export function topic(kind: unknown): string | null {
  const path = typeof kind === "string" ? PATHS.get(kind) : undefined;
  return path && path.length ? path[0][0] : null;
}

/** The home's fields `topics` alone, and `now`, in its order. */
export function homeOf(home: Fields, topics: readonly string[]): Fields {
  const keep = new Set([...topics, "now"]);
  return Object.fromEntries(Object.entries(home).filter(([f]) => keep.has(f)));
}

/** The changes that make one home of the fields `topics` (`homeOf`) the next: those to the records held under them,
 * and the home's own change cut to them. */
export function changesOf(changes: readonly Change[], topics: readonly string[]): Change[] {
  const keep = new Set([...topics, "now"]);
  const out: Change[] = [];
  for (const c of changes) {
    if (c.kind !== HOME.name) {
      const t = topic(c.kind);
      if (t !== null && keep.has(t)) out.push(c);
      continue;
    }
    if (Object.hasOwn(c, "put")) {
      out.push({ ...c, put: isFields(c.put) ? homeOf(c.put, topics) : c.put });
      continue;
    }
    const cut: Change = { kind: c.kind, id: c.id };
    const given = Object.fromEntries(Object.entries(c.set ?? {}).filter(([f]) => keep.has(f)));
    const gone = (c.unset ?? []).filter((f) => keep.has(f));
    if (Object.keys(given).length) cut.set = given;
    if (gone.length) cut.unset = gone;
    if (cut.set || cut.unset) out.push(cut);
  }
  return out;
}
