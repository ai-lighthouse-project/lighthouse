// Python's ways, where the interface's words or rules depend on them: the manifest's reader, its links and its
// schedules are lighthouse_interface's, word for word (manifest.ts, links.ts, schedules.ts) -- a value as `repr` writes it
// and its type by name, truth, `str.strip`, a regular expression's `$`, `\d` and `\s`, `int`, a length in code points
// and an order of them; urllib.parse's quoting and its query; posixpath's joining. Values as TOML and JSON give them.
//
//   pyRepr(v, numbers)        repr(v)
//   pyType(v, numbers)        type(v).__name__
//   pyTruthy(v)               bool(v)
//   pyStrip(s)                s.strip()
//   pyRe(source)              re.compile(source), as Python reads the few things the interface's patterns use
//   pyInt(s)                  int(s), of digits (any script's)
//   unquote(s), quote(s), parseQs(q)    urllib.parse's
//   join, normpath, dirname, isAbs, commonpath   posixpath's

/** How a value's numbers are told apart, as Python's int and float are: "bigint", each integer a bigint and each number
 * a float (smol-toml's `integersAsBigInt: true`: as tomllib reads TOML); "number", a number integral an int (as JSON's,
 * but for one written 1.0, which JavaScript cannot tell). */
export type Numbers = "bigint" | "number";

const isDate = (v: unknown): v is Date => v instanceof Date;
/** A TOML date or time (smol-toml's TomlDate): which of Python's it is. */
function dateKind(v: Date): "date" | "time" | "datetime" {
  const d = v as Date & { isDate?: () => boolean; isTime?: () => boolean };
  if (typeof d.isDate === "function" && d.isDate()) return "date";
  if (typeof d.isTime === "function" && d.isTime()) return "time";
  return "datetime";
}
const isInt = (v: number | bigint, numbers: Numbers): boolean =>
  typeof v === "bigint" || (numbers === "number" && Number.isInteger(v));

/** type(v).__name__ */
export function pyType(v: unknown, numbers: Numbers = "number"): string {
  if (v === null || v === undefined) return "NoneType";
  if (typeof v === "boolean") return "bool";
  if (typeof v === "bigint" || typeof v === "number") return isInt(v, numbers) ? "int" : "float";
  if (typeof v === "string") return "str";
  if (Array.isArray(v)) return "list";
  if (isDate(v)) return dateKind(v);
  return "dict";
}

/** bool(v) */
export function pyTruthy(v: unknown): boolean {
  if (v === null || v === undefined) return false;
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v !== 0; // (nan is true)
  if (typeof v === "bigint") return v !== 0n;
  if (typeof v === "string") return v !== "";
  if (Array.isArray(v)) return v.length > 0;
  if (isDate(v)) return true;
  if (typeof v === "object") return Object.keys(v).length > 0;
  return true;
}

/** repr(x) of a float: the shortest digits that read back as it, in fixed notation from 1e-4 to below 1e16. */
function floatRepr(x: number): string {
  if (Number.isNaN(x)) return "nan";
  if (!Number.isFinite(x)) return x > 0 ? "inf" : "-inf";
  if (x === 0) return Object.is(x, -0) ? "-0.0" : "0.0";
  const [mantissa, exp] = x.toExponential().split("e");
  const sign = x < 0 ? "-" : "",
    digits = mantissa.replace("-", "").replace(".", ""),
    e = Number(exp),
    point = e + 1;
  if (point > 16 || point < -3)
    return `${sign}${digits[0]}${digits.length > 1 ? `.${digits.slice(1)}` : ""}e${e < 0 ? "-" : "+"}${String(Math.abs(e)).padStart(2, "0")}`;
  if (point <= 0) return `${sign}0.${"0".repeat(-point)}${digits}`;
  if (point >= digits.length) return `${sign}${digits}${"0".repeat(point - digits.length)}.0`;
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

const UNPRINTABLE = /[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Cn}\p{Zl}\p{Zp}\p{Zs}]/u;
const hex = (n: number, width: number): string => n.toString(16).padStart(width, "0");

/** repr(s) of a str: in single quotes, or double where it holds a single and no double; escaped as Python escapes. */
export function strRepr(s: string): string {
  const quote = s.includes("'") && !s.includes('"') ? '"' : "'";
  let out = quote;
  for (const ch of s) {
    const c = ch.codePointAt(0)!;
    if (ch === quote || ch === "\\") out += `\\${ch}`;
    else if (ch === "\t") out += "\\t";
    else if (ch === "\n") out += "\\n";
    else if (ch === "\r") out += "\\r";
    else if (c < 0x20 || c === 0x7f) out += `\\x${hex(c, 2)}`;
    else if (c < 0x7f) out += ch;
    else if (!UNPRINTABLE.test(ch)) out += ch;
    else if (c <= 0xff) out += `\\x${hex(c, 2)}`;
    else if (c <= 0xffff) out += `\\u${hex(c, 4)}`;
    else out += `\\U${hex(c, 8)}`;
  }
  return out + quote;
}

const n = (s: string): string => String(Number(s));
/** repr of a TOML date, time or date-time as tomllib gives it (datetime.date, .time, .datetime; an offset its tzinfo). */
function dateRepr(v: Date): string {
  const kind = dateKind(v),
    iso = v.toISOString();
  if (kind === "date") {
    const [y, mo, d] = iso.split("-");
    return `datetime.date(${n(y)}, ${n(mo)}, ${n(d)})`;
  }
  if (kind === "time") {
    const [, h, m, s, ms] = /^(\d+):(\d+):(\d+)(?:\.(\d+))?/.exec(iso) || [];
    const micro = Number(ms || "0") * 1000;
    const rest = micro ? `, ${n(s)}, ${micro}` : Number(s) ? `, ${n(s)}` : "";
    return `datetime.time(${n(h)}, ${n(m)}${rest})`;
  }
  const got = /^(\d+)-(\d+)-(\d+)T(\d+):(\d+):(\d+)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)?$/i.exec(iso);
  if (!got) return `datetime.datetime(${iso})`;
  const [, y, mo, d, h, m, s, ms, offset] = got;
  const micro = Number(ms || "0") * 1000;
  const parts = [y, mo, d, h, m, s].map(n);
  if (!micro && !Number(s)) parts.pop();
  if (micro) parts.push(String(micro));
  let tz = "";
  if (offset) {
    const sign = offset[0] === "-" ? -1 : 1,
      seconds = /^z$/i.test(offset) ? 0 : sign * (Number(offset.slice(1, 3)) * 3600 + Number(offset.slice(4, 6)) * 60);
    tz = seconds ? `, tzinfo=datetime.timezone(${timedelta(seconds)})` : ", tzinfo=datetime.timezone.utc";
  }
  return `datetime.datetime(${parts.join(", ")}${tz})`;
}
/** repr of a timedelta of whole seconds: days and seconds, the seconds in [0, 86400). */
function timedelta(seconds: number): string {
  const days = Math.floor(seconds / 86400),
    rest = seconds - days * 86400;
  const args = [...(days ? [`days=${days}`] : []), ...(rest ? [`seconds=${rest}`] : [])];
  return `datetime.timedelta(${args.join(", ") || "0"})`;
}

/** repr(v) */
export function pyRepr(v: unknown, numbers: Numbers = "number"): string {
  if (v === null || v === undefined) return "None";
  if (typeof v === "boolean") return v ? "True" : "False";
  if (typeof v === "bigint") return v.toString();
  if (typeof v === "number") return isInt(v, numbers) ? BigInt(v).toString() : floatRepr(v);
  if (typeof v === "string") return strRepr(v);
  if (Array.isArray(v)) return `[${v.map((x) => pyRepr(x, numbers)).join(", ")}]`;
  if (isDate(v)) return dateRepr(v);
  if (typeof v === "object")
    return `{${Object.entries(v)
      .map(([k, x]) => `${strRepr(k)}: ${pyRepr(x, numbers)}`)
      .join(", ")}}`;
  return String(v);
}

/** What str.isspace() takes, and so `\s` and str.strip(): a character class's inside. */
export const PY_SPACE =
  "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const STRIP = new RegExp(`^[${PY_SPACE}]+|[${PY_SPACE}]+$`, "gu");
/** s.strip() */
export const pyStrip = (s: string): string => s.replace(STRIP, "");

/** len(s): its code points. */
export const cpLength = (s: string): number => [...s].length;
/** Strings in Python's order: by code point. */
export function cpCompare(a: string, b: string): number {
  const x = [...a],
    y = [...b];
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i].codePointAt(0)! - y[i].codePointAt(0)!;
    if (d) return d;
  }
  return x.length - y.length;
}

/** A regular expression as Python's `re` reads it, for what the interface's patterns use: `$` (but in a class) the end
 * or before a newline that ends the text, `\d` a decimal digit of any script, `\s` Python's whitespace. Unicode mode. */
export function pyRe(source: string, flags = ""): RegExp {
  let out = "",
    inClass = false,
    classStart = 0;
  for (let i = 0; i < source.length; i++) {
    const c = source[i];
    if (c === "\\") {
      const e = source[++i];
      if (e === "d") out += "\\p{Nd}";
      else if (e === "s") out += inClass ? PY_SPACE : `[${PY_SPACE}]`;
      else out += `\\${e ?? ""}`;
      continue;
    }
    if (!inClass && c === "[") [inClass, classStart] = [true, i];
    else if (inClass && c === "]" && i > classStart + 1 && !(i === classStart + 2 && source[i - 1] === "^"))
      inClass = false;
    else if (!inClass && c === "$") {
      out += "(?=\\n?$)";
      continue;
    }
    out += c;
  }
  return new RegExp(out, `u${flags}`);
}

const ND = /\p{Nd}/u;
/** A decimal digit's value: its place in its script's run of ten (every run of them starts at 0). */
function digitValue(ch: string): number {
  const c = ch.codePointAt(0)!;
  let before = 0;
  while (ND.test(String.fromCodePoint(c - before - 1))) before += 1;
  return before % 10;
}
/** int(s) of digits, any script's, with spaces around them as int() takes them (a sign, none). */
export function pyInt(s: string): number {
  return [...pyStrip(s)].reduce((sum, ch) => sum * 10 + digitValue(ch), 0);
}

// ---------------------------------------------------------------- urllib.parse

const HEX = /^[0-9A-Fa-f]{2}$/;
const utf8 = (bytes: number[]): string => new TextDecoder().decode(new Uint8Array(bytes));
/** urllib.parse.unquote(s): each %XX its byte, the bytes read as UTF-8 (one not of it: U+FFFD); a % that starts no
 * %XX kept; what is not ASCII kept as it is. */
export function unquote(s: string): string {
  if (!s.includes("%")) return s;
  return s.replace(/[^\u0080-￿]+/g, (run) => {
    const bits = run.split("%"),
      bytes: number[] = [];
    const ascii = (t: string): void => {
      for (const ch of t) bytes.push(ch.charCodeAt(0));
    };
    ascii(bits[0]);
    for (const item of bits.slice(1)) {
      if (HEX.test(item.slice(0, 2))) {
        bytes.push(parseInt(item.slice(0, 2), 16));
        ascii(item.slice(2));
      } else ascii(`%${item}`);
    }
    return utf8(bytes);
  });
}

/** urllib.parse.quote(s, safe=""): every byte of its UTF-8 %XX but letters, digits and _.-~ */
export const quote = (s: string): string =>
  encodeURIComponent(s).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);

/** urllib.parse.parse_qs(q): each name's values, in order, "+" a space; a pair with no "=", or an empty value, left
 * out. */
export function parseQs(q: string): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const pair of q ? q.split("&") : []) {
    const at = pair.indexOf("=");
    if (!pair || at < 0 || at === pair.length - 1) continue;
    const name = unquote(pair.slice(0, at).replace(/\+/g, " ")),
      value = unquote(pair.slice(at + 1).replace(/\+/g, " "));
    (Object.hasOwn(out, name) ? out[name] : (out[name] = [])).push(value);
  }
  return out;
}

// ---------------------------------------------------------------- posixpath

/** os.path.isabs */
export const isAbs = (p: string): boolean => p.startsWith("/");
/** os.path.join */
export function join(a: string, ...rest: string[]): string {
  let path = a;
  for (const b of rest) path = b.startsWith("/") ? b : !path || path.endsWith("/") ? path + b : `${path}/${b}`;
  return path;
}
/** os.path.dirname */
export function dirname(p: string): string {
  const head = p.slice(0, p.lastIndexOf("/") + 1);
  return head && head !== "/".repeat(head.length) ? head.replace(/\/+$/, "") : head;
}
/** os.path.normpath */
export function normpath(p: string): string {
  if (!p) return ".";
  const slashes = p.startsWith("//") && !p.startsWith("///") ? 2 : p.startsWith("/") ? 1 : 0;
  const comps: string[] = [];
  for (const c of p.split("/")) {
    if (c === "" || c === ".") continue;
    if (c !== ".." || (!slashes && !comps.length) || (comps.length && comps[comps.length - 1] === "..")) comps.push(c);
    else if (comps.length) comps.pop();
  }
  return "/".repeat(slashes) + comps.join("/") || ".";
}
/** os.path.commonpath of absolute paths (or of relative ones) */
export function commonpath(paths: readonly string[]): string {
  const split = paths.map((p) => p.split("/").filter((c) => c && c !== "."));
  const common: string[] = [];
  for (let i = 0; split.every((s) => i < s.length && s[i] === split[0][i]); i++) common.push(split[0][i]);
  return (isAbs(paths[0] ?? "") ? "/" : "") + common.join("/");
}
