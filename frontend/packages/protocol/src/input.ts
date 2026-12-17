// (1.13) A call's arguments checked against a tool's input_schema, where no app checks them: a tool with no response
// (its manifest's `respond` false), which the platform answers itself (lighthouse/platform/src/agents/tools.ts). The part of
// JSON Schema tools' schemas use -- `type` (one, or a list), `enum`, `const`, `required`, `properties`,
// `additionalProperties` false, `items`, `minLength`/`maxLength` (in code points), `pattern` (a Unicode regular
// expression, found anywhere in the string), `minimum`/`maximum` -- each checked as JSON Schema says; any other keyword
// is passed over, never refused.
//
//     inputRefusal(schema, value)   why `value` is not what `schema` says, in a few words naming where (`text: ...`);
//                                   null: it is
type Dict = Record<string, unknown>;

const isDict = (v: unknown): v is Dict => typeof v === "object" && v !== null && !Array.isArray(v);

const OF_TYPE: Readonly<Record<string, (v: unknown) => boolean>> = {
  object: isDict,
  array: Array.isArray,
  string: (v) => typeof v === "string",
  number: (v) => typeof v === "number" && Number.isFinite(v),
  integer: (v) => typeof v === "number" && Number.isInteger(v),
  boolean: (v) => typeof v === "boolean",
  null: (v) => v === null,
};

/** JSON's name of a value's type, as a schema's `type` names it. */
function typeOf(v: unknown): string {
  if (v === null) return "null";
  if (Array.isArray(v)) return "array";
  if (typeof v === "number") return Number.isInteger(v) ? "integer" : "number";
  return typeof v === "object" ? "object" : typeof v;
}

/** Whether two JSON values are the same value (`enum`, `const`). */
function same(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => same(x, b[i]));
  if (isDict(a) && isDict(b)) {
    const ka = Object.keys(a);
    return ka.length === Object.keys(b).length && ka.every((k) => k in b && same(a[k], b[k]));
  }
  return false;
}

const shown = (v: unknown): string => (v === undefined ? "nothing" : JSON.stringify(v));

/** Why `value` is not what `schema` says (module doc), at `at` (a property's path; "" the arguments themselves); null:
 * it is. */
export function inputRefusal(schema: unknown, value: unknown, at = ""): string | null {
  if (!isDict(schema)) return null;
  const where = at ? `${at}: ` : "";
  if (schema.type !== undefined) {
    const kinds = (Array.isArray(schema.type) ? schema.type : [schema.type]).map(String);
    if (!kinds.some((k) => OF_TYPE[k]?.(value) ?? true)) return `${where}${kinds.join(" or ")}, not ${typeOf(value)}`;
  }
  if (Array.isArray(schema.enum) && !schema.enum.some((e) => same(e, value)))
    return `${where}one of ${schema.enum.map(shown).join(", ")}, not ${shown(value)}`;
  if ("const" in schema && !same(schema.const, value)) return `${where}${shown(schema.const)}, not ${shown(value)}`;
  if (typeof value === "string") {
    const length = [...value].length;
    if (typeof schema.minLength === "number" && length < schema.minLength)
      return `${where}${schema.minLength} characters at least, not ${length}`;
    if (typeof schema.maxLength === "number" && length > schema.maxLength)
      return `${where}${schema.maxLength} characters at most, not ${length}`;
    if (typeof schema.pattern === "string") {
      let re: RegExp | null;
      try {
        re = new RegExp(schema.pattern, "u");
      } catch {
        re = null; // (a pattern JavaScript can't read: not the caller's to fix)
      }
      if (re !== null && !re.test(value))
        return `${where}${shown(value)} is not of the form /${schema.pattern}/${value.trim() ? "" : " (empty)"}`;
    }
  }
  if (typeof value === "number") {
    if (typeof schema.minimum === "number" && value < schema.minimum) return `${where}${schema.minimum} at least`;
    if (typeof schema.maximum === "number" && value > schema.maximum) return `${where}${schema.maximum} at most`;
  }
  if (Array.isArray(value) && isDict(schema.items))
    for (const [i, item] of value.entries()) {
      const no = inputRefusal(schema.items, item, `${at}[${i}]`);
      if (no !== null) return no;
    }
  if (isDict(value)) {
    const props = isDict(schema.properties) ? schema.properties : {};
    const named = (k: string) => (at ? `${at}.${k}` : k);
    if (Array.isArray(schema.required))
      for (const k of schema.required.map(String)) if (value[k] === undefined) return `${named(k)}: required`;
    for (const [k, v] of Object.entries(value)) {
      if (v === undefined) continue;
      if (k in props) {
        const no = inputRefusal(props[k], v, named(k));
        if (no !== null) return no;
      } else if (schema.additionalProperties === false)
        return `${named(k)}: not one it takes (${Object.keys(props).join(", ") || "none"})`;
    }
  }
  return null;
}
