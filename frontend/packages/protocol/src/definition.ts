// The definition's calls and handlers, as lighthouse_interface's definition gives them once
// (lighthouse/sdk/lighthouse_interface/definition.py): each call a panel makes and each handler it registers,
// by name, and every call of both tiers with its parameters' types (TYPED), generated into definition.gen.ts
// (frontend/packages/kit/scripts/gen-kit.mjs). And their names as JavaScript has them.

/** A call: where it is made ("both" sides, or the "panel" alone), its parameters in order ("?" ends an optional one),
 * the manifest's capability it needs, if any, and whether a stream of items answers it. */
export interface CallDef {
  where: "both" | "panel";
  params: readonly string[];
  capability: string | null;
  stream: boolean;
}

/** A handler a panel registers: what registers it (`part.member`), the parameter it is registered for (a tool's name,
 * an intent's kind), if any, its parameters in order, and whether its call is answered (a tool's result). */
export interface HandlerDef {
  as: string;
  key: string | null;
  params: readonly string[];
  answers: boolean;
}

/** A call as the capability check reads it (capabilities.ts): where it is made ("both", the "backend" alone, the
 * "panel" alone), its parameters in order, each its JSON type ("?" ends an optional one: "string", "integer", "number",
 * "boolean", "object", "array", "bytes", "any"), what it answers, the capability it needs, if any, and whether a stream
 * of items answers it. */
export interface TypedCall {
  where: "both" | "backend" | "panel";
  params: Readonly<Record<string, string>>;
  returns: string;
  capability: string | null;
  stream: boolean;
}

export { CALLS, HANDLERS, PROTOCOL, SYSTEM, TYPED } from "./definition.gen.ts";

/** A definition's name as JavaScript has it: camelCase where the definition has snake_case (`native_place` ->
 * `nativePlace`, `on_open` -> `onOpen`). */
export const camel = (s: string): string => s.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());

/** A call's name as the definition has it, from either form: "ui.nativePlace" -> "ui.native_place". */
export const definitionName = (name: string): string =>
  String(name || "").replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);

/** A protocol's major version ("1.3" -> "1"): within one, only additions. */
export const major = (protocol: unknown): string => String(protocol || "").split(".")[0];

/** Whether two sides speaking these versions understand each other: the same major. */
export const compatible = (a: unknown, b: unknown): boolean => major(a) === major(b);
