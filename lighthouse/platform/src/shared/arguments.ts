// A call's arguments, read: a whole number, whether a value is set. A value given wrongly is the caller's mistake
// (ArgumentError, named ValueError as every caller's mistake here is: a route's 400, a call's "invalid").
import { asText, quoted } from "./text.ts";

export class ArgumentError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValueError";
  }
}

/** A whole number: a number cut to its integer, a boolean 1 or 0, a string of digits read; ArgumentError else. */
export function whole(value: unknown): number {
  if (typeof value === "number" && Number.isFinite(value)) return Math.trunc(value);
  if (typeof value === "boolean") return value ? 1 : 0;
  if (typeof value === "string" && /^\s*[+-]?\d+\s*$/.test(value)) return Number(value.trim());
  throw new ArgumentError(`not a whole number: ${quoted(value)}`);
}

/** `whole(value)`, or null where it is none. */
export function wholeOrNull(value: unknown): number | null {
  try {
    return whole(value);
  } catch {
    return null;
  }
}

/** Whether a value is set: not null, undefined, false, 0, "", an empty list or an empty object. */
export function truthy(value: unknown): boolean {
  if (value === null || value === undefined || value === false || value === 0 || value === "") return false;
  if (Array.isArray(value)) return value.length > 0;
  if (typeof value === "object") return Object.keys(value as object).length > 0;
  return true;
}

type Row = Record<string, unknown>;

/** The argument `name` as text where it is set, else null. */
export function optional(a: Row, name: string): string | null {
  return truthy(a[name]) ? asText(a[name]) : null;
}

/** The argument `name` as a whole number; `dflt` where it is not given (null or left out). */
export function numberOr(a: Row, name: string, dflt: number): number {
  return a[name] === null || a[name] === undefined ? dflt : whole(a[name]);
}

/** The argument `name` as a whole number; null where it is not given. */
export function wholeOrNone(a: Row, name: string): number | null {
  return a[name] === null || a[name] === undefined ? null : whole(a[name]);
}

/** The argument `name` as a whole number; `dflt` where it is not set. */
export function wholeOr(a: Row, name: string, dflt: number): number {
  return whole(truthy(a[name]) ? a[name] : dflt);
}

/** The argument `name` as text; null where it is not set. */
export function textOrNone(a: Row, name: string): string | null {
  const got = truthy(a[name]) ? asText(a[name]) : "";
  return got || null;
}

/** A number: a number as it is, a boolean 1 or 0, a string read as a number; ArgumentError else. */
export function decimal(value: unknown): number {
  if (typeof value === "boolean") return value ? 1 : 0;
  if (typeof value === "number") return value;
  if (typeof value === "string" && value.trim() !== "" && !Number.isNaN(Number(value))) return Number(value);
  throw new ArgumentError(`not a number: ${quoted(value)}`);
}

/** Bytes: bytes as they are, a list of numbers 0-255 each a byte; ArgumentError else. */
export function bytesOf(value: unknown): Buffer {
  if (value instanceof Uint8Array) return Buffer.from(value);
  if (Array.isArray(value) && value.every((x) => Number.isInteger(x) && (x as number) >= 0 && (x as number) < 256))
    return Buffer.from(value as number[]);
  throw new ArgumentError(`not bytes: ${quoted(value)}`);
}

/** A list: a copy of one; ArgumentError for anything else. */
export function listOf(value: unknown): unknown[] {
  if (Array.isArray(value)) return [...value];
  throw new ArgumentError(`not a list: ${quoted(value)}`);
}

/** An object: a copy of one; ArgumentError for anything else. */
export function objectOf(value: unknown): Row {
  if (value && typeof value === "object" && !Array.isArray(value) && !(value instanceof Uint8Array))
    return { ...(value as Row) };
  throw new ArgumentError(`not an object: ${quoted(value)}`);
}
