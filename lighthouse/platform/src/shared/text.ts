// Text as the platform keeps and says it: a name on one line and cut to a length, a text's lines, a value given as
// text, and a value as a message names it.

/** Its runs of whitespace made one space, its ends trimmed. */
export function oneLine(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

/** Its first `n` characters, by code points (a character outside the BMP is never cut in half). */
export function cut(text: string, n: number): string {
  const points = Array.from(text);
  return points.length <= n ? text : points.slice(0, n).join("");
}

/** Its lines, each without its end (\n, \r\n or \r); an empty last one left out. */
export function linesOf(text: string): string[] {
  if (!text) return [];
  const out = text.split(/\r\n|\r|\n/);
  if (out[out.length - 1] === "") out.pop();
  return out;
}

/** A value given as text: "" for none (null, undefined, false, ""); a string as it is; any other value as JSON. */
export function textOf(value: unknown): string {
  if (value === null || value === undefined || value === false || value === "") return "";
  return asText(value);
}

/** A value as a message says it: a string as it is, any other value as JSON. */
export function asText(value: unknown): string {
  return typeof value === "string" ? value : quoted(value);
}

/** A value quoted, as a refusal names what it was given: its JSON. */
export function quoted(value: unknown): string {
  return JSON.stringify(value ?? null) ?? String(value);
}
