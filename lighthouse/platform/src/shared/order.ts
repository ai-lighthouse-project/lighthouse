// Things put in order, so that what the platform lists comes out the same each time: strings as JavaScript compares
// them, keys item by item.

/** Two strings' order (UTF-16 units, as JavaScript's `<`). */
export function compare(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

/** Two keys' order, item by item: strings by `compare`, numbers and booleans by value, none (null, undefined) first. */
export function compareKeys(a: readonly unknown[], b: readonly unknown[]): number {
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const x = a[i];
    const y = b[i];
    if (x === y) continue;
    if (x === null || x === undefined) return -1;
    if (y === null || y === undefined) return 1;
    const d = typeof x === "string" && typeof y === "string" ? compare(x, y) : Number(x) - Number(y);
    if (d) return d;
  }
  return a.length - b.length;
}

/** The items sorted by each one's key (stable: items with the same key keep their order). */
export function sortedBy<T>(items: Iterable<T>, key: (item: T) => unknown[] | string | number): T[] {
  const withKeys = [...items].map((item) => {
    const k = key(item);
    return { item, k: Array.isArray(k) ? k : [k] };
  });
  withKeys.sort((p, q) => compareKeys(p.k, q.k));
  return withKeys.map((p) => p.item);
}

/** The strings sorted. */
export function sortedStrings(items: Iterable<string>): string[] {
  return [...items].sort(compare);
}
