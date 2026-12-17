// A contribution's `when` (protocol 1.4; the interface's README, "Contributions"): a small expression of the facts of
// the point a menu is drawn at -- lighthouse_interface's contributions.py, in TypeScript, for whoever draws a point (the
// compositor now; the Sidebar and Chat once they are apps). The interface's vectors pin both (when.test.ts); what its
// errors say is the Python's, word for word (a value in them as Python's repr writes it): a manifest's refusal names it.
//
//   parseWhen(text)        a `when`, parsed: throws an Error saying where it is wrong
//   holds(when, facts)     whether it holds, given the point's facts (a fact not given: none)
//   factsOf(when)          the facts it names
//
//   when   := either ("||" either)*
//   either := one ("&&" one)*
//   one    := "!" one | "(" when ")" | fact [op value]
//   op     := "==" | "!=" | "<" | "<=" | ">" | ">="
//   value  := 'text' | "text" | a number | true | false
import { pyRepr, strRepr } from "./py.ts";

export type Value = string | number | boolean;
export type When =
  | { kind: "true" }
  | { kind: "fact"; name: string }
  | { kind: "cmp"; op: string; name: string; value: Value }
  | { kind: "not"; of: When }
  | { kind: "and" | "or"; of: When[] };

/** The longest a `when` may be. */
export const WHEN_MAX = 400;
const OPS = ["==", "!=", "<=", ">=", "<", ">"];
const TOKEN =
  /\s*(?:(\|\||&&|==|!=|<=|>=|<|>|!|\(|\))|('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")|(-?\d+(?:\.\d+)?)|([a-z][a-z0-9_]*))/y;

// (`float`: a number written with a ".", Python's float, as an error says it: 1.0)
type Token = { kind: "op" | "value" | "fact" | "end"; v: Value | null; at: number; float?: boolean };
/** A token's value, as Python's repr says it in an error. */
const said = (t: Token): string => pyRepr(t.v, t.float ? "bigint" : "number");

function tokens(text: string): Token[] {
  const out: Token[] = [];
  let at = 0;
  while (at < text.length) {
    if (!text.slice(at).trim()) break;
    TOKEN.lastIndex = at;
    const m = TOKEN.exec(text);
    if (!m || TOKEN.lastIndex === at)
      throw new Error(`at ${at + 1}: ${strRepr(text.slice(at, at + 12))} is not part of a \`when\``);
    const [whole, op, quoted, number, word] = m;
    const start = at + whole.length - (op ?? quoted ?? number ?? word ?? "").length;
    if (op) out.push({ kind: "op", v: op, at: start });
    else if (quoted) out.push({ kind: "value", v: quoted.slice(1, -1).replace(/\\(.)/g, "$1"), at: start });
    else if (number) out.push({ kind: "value", v: Number(number), at: start, float: number.includes(".") });
    else if (word === "true" || word === "false") out.push({ kind: "value", v: word === "true", at: start });
    else out.push({ kind: "fact", v: word ?? "", at: start });
    at = TOKEN.lastIndex;
  }
  return out;
}

/** `text` as a `when`: throws saying where it is wrong. "" (or only spaces) holds always. */
export function parseWhen(text: string): When {
  if (typeof text !== "string") throw new Error("a `when` is text");
  if (text.length > WHEN_MAX) throw new Error(`a \`when\` is ${WHEN_MAX} characters at most`);
  if (!text.trim()) return { kind: "true" };
  const toks = tokens(text);
  let i = 0;
  const peek = (): Token => toks[i] ?? { kind: "end", v: null, at: text.length };
  const fail = (why: string): never => {
    throw new Error(`at ${peek().at + 1}: ${why}`);
  };
  const take = (kind: Token["kind"], v?: Value): boolean => {
    const t = peek();
    if (t.kind === kind && (v === undefined || t.v === v)) {
      i += 1;
      return true;
    }
    return false;
  };
  const either = (): When => {
    const parts = [both()];
    while (take("op", "||")) parts.push(both());
    return parts.length === 1 ? parts[0]! : { kind: "or", of: parts };
  };
  const both = (): When => {
    const parts = [one()];
    while (take("op", "&&")) parts.push(one());
    return parts.length === 1 ? parts[0]! : { kind: "and", of: parts };
  };
  const one = (): When => {
    if (take("op", "!")) return { kind: "not", of: one() };
    if (take("op", "(")) {
      const inner = either();
      if (!take("op", ")")) fail('a ")" to close the "("');
      return inner;
    }
    const t = peek();
    if (t.kind !== "fact") return fail(`a fact's name, "!" or "("${t.kind === "end" ? "" : `, not ${said(t)}`}`);
    i += 1;
    const o = peek();
    if (o.kind === "op" && OPS.includes(String(o.v))) {
      i += 1;
      const v = peek();
      if (v.kind !== "value") return fail(`a value after ${String(o.v)}: 'text', a number, true or false`);
      i += 1;
      return { kind: "cmp", op: String(o.v), name: String(t.v), value: v.v as Value };
    }
    return { kind: "fact", name: String(t.v) };
  };
  const got = either();
  if (peek().kind !== "end") fail(`${said(peek())} after a whole \`when\`: "&&" or "||" between its parts`);
  return got;
}

/** The facts a parsed `when` names, each once, in order. */
export function factsOf(w: When): string[] {
  const out: string[] = [];
  const walk = (x: When): void => {
    if (x.kind === "fact" || x.kind === "cmp") {
      if (!out.includes(x.name)) out.push(x.name);
    } else if (x.kind === "not") walk(x.of);
    else if (x.kind === "and" || x.kind === "or") x.of.forEach(walk);
  };
  walk(w);
  return out;
}

const truthy = (v: unknown): boolean =>
  v === undefined || v === null
    ? false
    : typeof v === "boolean"
      ? v
      : typeof v === "number"
        ? v !== 0
        : typeof v === "string"
          ? v !== ""
          : !!v;
const isNumber = (v: unknown): v is number => typeof v === "number";
const equal = (a: unknown, b: unknown): boolean =>
  typeof a === "boolean" || typeof b === "boolean" ? typeof a === typeof b && a === b : a === b;

/** Whether `when` (text, or parsed) holds, given the point's `facts`. A `when` that is none holds not. */
export function holds(when: string | When, facts: Readonly<Record<string, unknown>>): boolean {
  let x: When;
  try {
    x = typeof when === "string" ? parseWhen(when) : when;
  } catch {
    return false;
  }
  switch (x.kind) {
    case "true":
      return true;
    case "fact":
      return truthy(facts[x.name]);
    case "not":
      return !holds(x.of, facts);
    case "and":
      return x.of.every((y) => holds(y, facts));
    case "or":
      return x.of.some((y) => holds(y, facts));
    case "cmp": {
      const given = Object.prototype.hasOwnProperty.call(facts, x.name) && facts[x.name] !== undefined;
      const got = facts[x.name];
      if (x.op === "==") return given && equal(got, x.value);
      if (x.op === "!=") return !given || !equal(got, x.value);
      if (!isNumber(got) || !isNumber(x.value)) return false;
      return x.op === "<"
        ? got < x.value
        : x.op === "<="
          ? got <= x.value
          : x.op === ">"
            ? got > x.value
            : got >= x.value;
    }
  }
}
