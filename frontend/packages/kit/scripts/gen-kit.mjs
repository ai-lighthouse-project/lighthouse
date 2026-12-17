// What the panel kit and the protocol's core take from the `lighthouse` object's definition -- the interface's data,
// lighthouse/platform/protocols/definition.json, read here as it is (no Python run) -- so the
// panel's object has the backend's calls, with the same names, and the page answers each:
//
//   frontend/packages/protocol/src/definition.gen.ts   the calls a panel makes and the handlers it registers, and the
//                                               system tier's calls: what the kit binds (src/lighthouse.js), the page's
//                                               own client binds (the compositor's core/lighthouse/lighthouse.ts) and the page
//                                               answers (the compositor's features/apps/calls.ts); and every call of
//                                               both tiers with its parameters' types, as the capability check reads
//                                               them (the protocol's capabilities.ts)
//   frontend/packages/kit/lighthouse.d.ts          the panel's `lighthouse` object, as TypeScript declarations
//   frontend/packages/kit/lighthouse-system.d.ts   the system tier's calls (`lighthouse.system`), Lighthouse's own apps'
//                                               alone: declared apart, so no other app's types show them
//
//   pnpm gen:kit      write them
//   pnpm check:kit    each as it would be written compared with the one there: different, an error (CI's check)
//
// The JavaScript names are the definition's, camelCase where it has snake_case: `ui.native_place` is
// `lighthouse.ui.nativePlace`, `links.on_open` is `lighthouse.links.onOpen`. A call's required parameters are its arguments,
// in the definition's order; its optional ones, by name, an object after them.
import fs from "node:fs";
import path from "node:path";
import * as prettier from "prettier";

const ROOT = path.resolve(import.meta.dirname, "../../../..");
const KIT = path.resolve(import.meta.dirname, "..");
const DTS = path.join(KIT, "lighthouse.d.ts");
const SYSTEM_DTS = path.join(KIT, "lighthouse-system.d.ts");
const DEFINITION = path.join(ROOT, "frontend/packages/protocol/src/definition.gen.ts");
/** The interface's definition, as data: its format is definition.schema.json beside it. */
export const SOURCE = path.join(ROOT, "lighthouse/platform/protocols/definition.json");

/** How a panel registers each of its handlers (the definition's handlers whose `where` is "panel"): the part and name
 * it is registered by, and the parameter it is registered for (a tool's name, an intent's kind), if any. A panel handler
 * not here is an error: the kit would have no way to register it. */
export const REGISTER = {
  panel_tool: { as: "tools.handle", key: "tool" },
  intent: { as: "intents.on", key: "kind" },
  link: { as: "links.on_open", key: null },
  notice_opened: { as: "notices.on_open", key: null },
  settings_changed: { as: "settings.on_change", key: null },
  drop: { as: "ui.on_drop", key: null },
};

/** What the kit adds of its own (lighthouse.js's "THE KIT'S OWN"), declared beside the definition's: on the object, and
 * in a part. */
const OWN_TOP = [
  `/** Its backend's /api/<path> for this instance: its JSON answer (null for none). \`body\` is sent as JSON (POST, unless \`method\` says) -- a Blob, ArrayBuffer or typed array as it is, for a raw route; a non-2xx answer rejects with a LighthouseError: the backend's {"error": kind, "message"}. 1.2 */
request<T = unknown>(path: string, body?: unknown, options?: LighthouseRequestOptions): Promise<T>;`,
  `/** Its backend's Response.stream: each frame {head, data} as it comes, over the panel's own connection (where it carries it: requests.stream), else an HTTP request of its own. 1.2 */
stream(path: string, query?: Record<string, string | number | boolean>): LighthouseStream<LighthouseFrame>;`,
  `/** The URL of its backend's /api/<path> for this instance, as lighthouse.request asks it: for what the page loads by itself (an <img src>, a link to download, a video), which names no panel. 1.2 */
url(path: string, query?: Record<string, string | number | boolean | null | undefined>): string;`,
  `/** Whether this platform serves the call \`name\` here: named as this object has it ("agents.interrupt", "ui.nativePlace") or as the definition does ("ui.native_place"). 1.2 */
has(name: string): boolean;`,
  `/** In a popup's own page (lighthouse.ui.popup), what it is and the panel that opened it, at the other end of their port; null in a panel. 1.3 */
readonly popup: LighthousePopupSelf | null;`,
];
const OWN_PART = {
  agents: [
    `/** \`text\` in the context of the agent \`agent\`, or of each attached one: a context_stream from \`source\` (the app's label), at \`timestamp\` (now), its \`id\` one told again is stored once by. 1.2 */
tell(text: string, options?: { agent?: string; /** @deprecated the agent, as it was named before: use \`agent\` */ channel?: string; source?: string; author?: string; timestamp?: number; id?: string }): Promise<void>;`,
  ],
  events: [
    `/** fn(event) for each event of \`types\`, those after \`after\` first (0: every one), then each as it is stored -- subscribed again as the panel's connection opens again. 1.2 */
on(types: string[], fn: (event: LighthouseEvent) => void, options?: { agent?: string; /** @deprecated the agent, as it was named before: use \`agent\` */ channel?: string; after?: number }): LighthouseFollower;`,
  ],
  ui: [
    `/** A press the panel's own handlers drag (a bar, a row picked up), followed from \`ev\` -- its pointerdown, or a pointermove while it is held: its pointer kept on \`el\`, each move with the button held told to \`move\`, and \`end\` told once, however the press ends -- its release (\`up\`, the pointerup) or not (null: cancelled, the capture lost, the frame's window losing the keys, a move with no button held, or let go where the frame never hears it, over a native page of the desktop app). -> a way to end it now (end told null). 1.4 */
followPress(el: Element, ev: PointerEvent, on: { move?: (ev: PointerEvent) => void; end: (up: PointerEvent | null) => void }): () => void;`,
  ],
};

/** The definition's calls whose member the kit makes itself (lighthouse.js's "Popups"), declared so in place of what the
 * definition's types alone say. */
const OWN_CALLS = {
  "ui.popup": `/** One of the manifest's [panel] popups opened: the app's own page in a second frame, placed outside the panel above or below \`anchor\` (the panel's own coordinates; the whole panel, none given) where there is room, its width and height within the ranges given -- closed on Esc, on a press away from it and its anchor, or (close "hover") once the pointer has left both a moment. Its handle talks to it over a port of their own. 1.3 */
popup(name: string, options?: LighthousePopupOptions): Promise<LighthousePopup>;`,
};

export const camel = (s) => s.replace(/_([a-z])/g, (_, c) => c.toUpperCase());

/** The definition as data/definition.json has it: `system`, its system tier's calls ({calls}) instead. */
export function definition(system = false) {
  const def = JSON.parse(fs.readFileSync(SOURCE, "utf8"));
  if (system) return { calls: def.system };
  return { protocol: def.protocol, calls: def.calls, handlers: def.handlers };
}

/** A call's or handler's parameters, in the definition's order, each optional one ending in "?". */
const paramsOf = (given) => Object.keys(given);
/** A parameter's type by its name (without "?"), as `given` has it. */
const typeOf = (given, name) => given[name] ?? given[`${name}?`];
/** Its required parameters' names, in order. */
const requiredOf = (given) => Object.keys(given).filter((p) => !p.endsWith("?"));
/** Its optional parameters' names, in order, without "?". */
const optionalOf = (given) =>
  Object.keys(given)
    .filter((p) => p.endsWith("?"))
    .map((p) => p.slice(0, -1));

/** What the kit and the page take of the definition: the calls a panel makes (where "both" or "panel"), the handlers it
 * registers (where "panel"). */
export function panelSide(def) {
  const calls = {};
  for (const [name, c] of Object.entries(def.calls)) {
    if (c.where === "backend") continue;
    calls[name] = { where: c.where, params: paramsOf(c.params), capability: c.capability, stream: c.stream };
  }
  const handlers = {};
  for (const [name, h] of Object.entries(def.handlers)) {
    if (h.where !== "panel" && h.where !== "both") continue;
    const reg = REGISTER[name];
    if (!reg) throw new Error(`handler ${name}: the panel answers it, but gen-kit.mjs's REGISTER says nothing of how`);
    const params = paramsOf(h.params);
    if (reg.key && !params.includes(reg.key)) throw new Error(`handler ${name}: no parameter ${reg.key}`);
    handlers[name] = { as: reg.as, key: reg.key, params, answers: h.returns !== "null" && h.returns !== "any" };
  }
  return { protocol: def.protocol, calls, handlers };
}

// ---------------------------------------------------------------- the declarations

/** A definition's type (data/definition.schema.json's `type`) as TypeScript has it. */
const ts = (type) =>
  ({
    string: "string",
    integer: "number",
    number: "number",
    boolean: "boolean",
    object: "JSONObject",
    array: "unknown[]",
    bytes: "Uint8Array",
    null: "void",
  })[type] || "unknown";

/** A parameter's name in the SDKs where the definition (and the wire) names it otherwise: `agent` for `channel`
 * (@lighthouse/protocol's args.ts SDK_NAMES, which takes `channel` too). */
const SDK_NAMES = { channel: "agent" };
const sdk = (p) => SDK_NAMES[p] ?? p;
/** An option renamed: its name before too, marked deprecated (taken until the release that drops it). */
const was = (p) =>
  SDK_NAMES[p] ? `; /** @deprecated the agent, as it was named before: use \`${SDK_NAMES[p]}\` */ ${p}?: string` : "";

function signature(name, c) {
  const required = requiredOf(c.params);
  const optional = optionalOf(c.params);
  const args = required.map((p) => `${sdk(p)}: ${ts(typeOf(c.params, p))}`);
  const opts = optional.length
    ? `{ ${optional.map((p) => `${sdk(p)}?: ${ts(typeOf(c.params, p))}${was(p)}`).join("; ")} }`
    : null;
  const item = ts(c.returns) === "void" ? "unknown" : ts(c.returns);
  const what = camel(name.split(".")[1]);
  const doc = c.doc
    ? `/** ${c.doc}${c.capability ? ` (capability \`${c.capability}\`)` : ""} */\n`
    : c.capability
      ? `/** (capability \`${c.capability}\`) */\n`
      : "";
  if (!c.stream)
    return `${doc}${what}(${[...args, ...(opts ? [`options?: ${opts}`] : [])].join(", ")}): Promise<${ts(c.returns)}>;`;
  const each = `each?: (item: ${item}) => void`;
  const out = [
    `${doc}${what}(${[...args, ...(opts ? [`options?: ${opts}`] : []), each].join(", ")}): LighthouseStream<${item}>;`,
  ];
  if (opts) out.push(`${what}(${[...args, `each: (item: ${item}) => void`].join(", ")}): LighthouseStream<${item}>;`);
  return out.join("\n");
}

function registration(name, h, defined) {
  const given = h.params.map((p) => p.replace(/\?$/, "")).filter((p) => p !== h.key);
  const fnArgs = given
    .map((p) => `${sdk(p)}${h.params.includes(`${p}?`) ? "?" : ""}: ${ts(typeOf(defined.params, p))}`)
    .join(", ");
  const result = h.answers ? `${ts(defined.returns)} | string | Promise<${ts(defined.returns)} | string>` : "unknown";
  const what = camel(h.as.split(".")[1]);
  const doc = defined.doc
    ? `/** The panel's handler \`${name}\`: ${defined.doc} */\n`
    : `/** The panel's handler \`${name}\`. */\n`;
  const key = h.key ? `${h.key}: ${ts(typeOf(defined.params, h.key))}, ` : "";
  return `${doc}${what}(${key}fn: (${fnArgs}) => ${result}): void;`;
}

async function declarations(def, side) {
  const parts = {};
  for (const [name, c] of Object.entries(def.calls)) {
    if (!side.calls[name]) continue;
    const part = name.split(".")[0];
    (parts[part] ||= []).push(OWN_CALLS[name] || signature(name, c));
  }
  for (const [name, h] of Object.entries(side.handlers))
    (parts[h.as.split(".")[0]] ||= []).push(registration(name, h, def.handlers[name]));
  for (const [part, members] of Object.entries(OWN_PART)) (parts[part] ||= []).push(...members);
  const head = `// The panel's \`lighthouse\` object (frontend/packages/kit/src/lighthouse.js, served to every panel at /_lighthouse/lighthouse.js),
// generated from the interface's definition (lighthouse/platform/protocols/definition.json) by
// frontend/packages/kit/scripts/gen-kit.mjs: \`pnpm gen:kit\` writes it again, and \`pnpm check:kit\` fails when it is
// stale. Not edited by hand.
//
// The calls are the backend's \`lighthouse.at(instance)\`'s, with the same names -- camelCase where the definition has
// snake_case -- bound to the instance the panel shows; \`ui\` is the panel's alone. A call's required parameters are its
// arguments, in order; its optional ones an object after them, by name. A call answered by a stream returns a
// LighthouseStream: \`for await\` its items, or \`.on(fn)\` (a function as its last argument is the same), and \`.close()\`.
`;
  const body = `${head}
/** Protocol ${side.protocol}: within a major version only additions. */
export type LighthouseProtocol = ${JSON.stringify(side.protocol)};
export type JSONObject = Record<string, unknown>;

/** A call's answer that comes as a stream of items, until either side ends it. */
export interface LighthouseStream<T> extends AsyncIterable<T> {
  /** Each item, as it comes, given to \`fn\` too. */
  on(fn: (item: T) => void): LighthouseStream<T>;
  /** Ended from the panel's side. */
  close(): void;
  /** Settled once it has ended, either side ending it; with why the page ended it, if it failed. */
  readonly done: Promise<Error | null>;
}

/** The instance a panel shows, which its calls are bound to. */
export interface LighthouseInstance {
  app: string;
  label: string;
  group: string;
  id: string;
  title: string;
  folder: string | null;
}

/** A call's failure: its \`kind\` ("refused", "busy", "not_found", "invalid", "gone", or another), and, a request's, its HTTP status. */
export interface LighthouseError extends Error {
  kind: string;
  status?: number;
}

/** lighthouse.request's options: its method (POST with a body, else GET), its query, and whether it outlives the page (a last save as the panel goes). */
export interface LighthouseRequestOptions {
  method?: string;
  query?: Record<string, string | number | boolean | null | undefined>;
  keepalive?: boolean;
  headers?: Record<string, string>;
}

/** One frame of a backend's Response.stream: its head (JSON) and its data (bytes, or none). */
export interface LighthouseFrame {
  head: JSONObject;
  data: Uint8Array | null;
}

/** An event as the group's log has it (events.read, events.subscribe, events.on). */
export interface LighthouseEvent {
  row_id: number;
  type: string;
  payload: JSONObject;
  text?: string | null;
  at?: number;
  properties?: JSONObject;
  [more: string]: unknown;
}

/** What lighthouse.events.on returns: its place (the last row given), and close() to stop. */
export interface LighthouseFollower {
  readonly position: number;
  close(): void;
}

/** A rect in the panel's own coordinates (CSS pixels from its frame's top left). */
export interface LighthouseRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** lighthouse.ui.popup's options: what it hangs from (the whole panel, none given), the side it goes ("below" unless there is more room above, or "above"), its width and height (a number, or [least, most]: its height as tall as its page within them), and what closes it besides Esc and a press away ("hover": the pointer off it and its anchor a moment). */
export interface LighthousePopupOptions {
  anchor?: LighthouseRect;
  place?: "below" | "above";
  width?: number | [number, number];
  height?: number | [number, number];
  close?: "press" | "hover";
}

/** Where a popup is placed: the side of its anchor, its size. */
export interface LighthousePopupPlace {
  side: "above" | "below";
  w: number;
  h: number;
}

/** A popup the panel opened (lighthouse.ui.popup). Why it closed: "esc", "away" (a press away), "hover" (the pointer off it), "closed" (either side, or another popup opened), "gone" (its panel minimized or closed, its page gone). */
export interface LighthousePopup {
  readonly name: string;
  readonly side: "above" | "below";
  readonly closed: boolean;
  /** Settled once it has closed, with why. */
  readonly done: Promise<string>;
  /** A message to the popup's page (its lighthouse.popup.onMessage), over their port: the page carries nothing. */
  post(message: unknown): void;
  /** Each message from the popup's page; those before the first fn, held for it. */
  onMessage(fn: (message: unknown) => void): LighthousePopup;
  onPlace(fn: (place: LighthousePopupPlace) => void): LighthousePopup;
  onClose(fn: (why: string) => void): LighthousePopup;
  close(): void;
}

/** In a popup's own page: its name, and the panel that opened it, at the other end of their port. */
export interface LighthousePopupSelf {
  readonly name: string;
  /** A message to the panel that opened it (its handle's onMessage). */
  post(message: unknown): void;
  /** Each message from that panel; those before the first fn, held for it. */
  onMessage(fn: (message: unknown) => void): LighthousePopupSelf;
  /** It closes itself. */
  close(): void;
}

/** The panel's \`lighthouse\` object: \`await Lighthouse.connect()\`. */
export interface Lighthouse {
  readonly protocol: LighthouseProtocol;
  readonly instance: LighthouseInstance;
  /** The platform's own origin, as the panel's connection's hello says it: where what the page shows is served (an actor's avatar, /avatars/<name>.svg; an app's mark, /apps/mark/<app>.svg). */
  readonly origin: string;
${OWN_TOP.map((m) => m.replace(/^/gm, "  ")).join("\n")}
${Object.entries(parts)
  .map(([part, members]) => `  readonly ${part}: {\n${members.map((m) => m.replace(/^/gm, "    ")).join("\n")}\n  };`)
  .join("\n")}
}

/** \`window.Lighthouse\`, which /_lighthouse/lighthouse.js sets. */
export interface LighthouseGlobal {
  /** The panel connected to the page around it: its object, bound to the instance it shows. */
  connect(): Promise<Lighthouse>;
}
`;
  const options = { ...(await prettier.resolveConfig(DTS)), filepath: DTS, printWidth: 120 };
  return prettier.format(body, options);
}

/** The system tier's declarations (lighthouse-system.d.ts): `lighthouse.system`, for a panel of an app of Lighthouse's own. */
async function systemDeclarations(def, side) {
  const parts = {};
  for (const [name, c] of Object.entries(def.calls)) {
    if (!side.calls[name]) continue;
    (parts[name.split(".")[0]] ||= []).push(signature(name, c));
  }
  const members = Object.entries(parts)
    .map(([part, ms]) => `  readonly ${part}: {\n${ms.map((m) => m.replace(/^/gm, "    ")).join("\n")}\n  };`)
    .join("\n");
  const body = `// Lighthouse's system tier, as the panel's \`lighthouse.system\` has it (frontend/packages/kit/src/lighthouse.js), generated
// from the interface's definition (data/definition.json's \`system\`) by frontend/packages/kit/scripts/gen-kit.mjs:
// \`pnpm gen:kit\` writes it again, and \`pnpm check:kit\` fails when it is stale. Not edited by hand.
//
// What only Lighthouse's own apps -- first party: shipped with it, in its repository's apps/ -- may call: versioned with
// Lighthouse itself, no promise kept to any other app, free to change in any commit; any other app is refused each call,
// whatever its manifest asks. Declared apart from lighthouse.d.ts, so that no other app's types show them. A system call
// named as a public one (agents.send) is the system tier's when such an app makes it: its own parameters, its reach.

import type { Lighthouse, LighthouseStream, JSONObject } from "./lighthouse";

/** The system tier's calls, bound to the panel's instance, part by part: \`lighthouse.system\`. */
export interface LighthouseSystem {
${members}
}

/** The panel's object for an app of Lighthouse's own: \`lighthouse.system\` too (\`lighthouse.has("system.agents.view")\`). */
export interface LighthouseFirstParty extends Lighthouse {
  readonly system: LighthouseSystem;
}
`;
  const options = { ...(await prettier.resolveConfig(SYSTEM_DTS)), filepath: SYSTEM_DTS, printWidth: 120 };
  return prettier.format(body, options);
}

// ---------------------------------------------------------------- the protocol's list

/** Every call of both tiers, from every side, as the capability check reads it: where it is made, its parameters in
 * order and their types, what it answers, the capability it needs, whether a stream answers it. */
function typed(calls) {
  const out = {};
  for (const [name, c] of Object.entries(calls))
    out[name] = { where: c.where, params: c.params, returns: c.returns, capability: c.capability, stream: c.stream };
  return out;
}

async function definitionList(side, system) {
  const whole = JSON.parse(fs.readFileSync(SOURCE, "utf8"));
  const body = `// The definition's calls a panel makes, the handlers it registers and the system tier's calls, as the panel kit binds
// them (frontend/packages/kit/src/lighthouse.js) and the page answers them (the compositor's features/apps/calls.ts),
// generated from the interface's definition (lighthouse/platform/protocols/definition.json) by
// frontend/packages/kit/scripts/gen-kit.mjs: \`pnpm gen:kit\` writes it again, and \`pnpm check:kit\` fails when it is
// stale. Not edited by hand.
import type { CallDef, HandlerDef, TypedCall } from "./definition.ts";

/** Protocol ${side.protocol}: within a major version only additions. */
export const PROTOCOL = ${JSON.stringify(side.protocol)};
/** Each call a panel makes. */
export const CALLS: Readonly<Record<string, CallDef>> = ${JSON.stringify(side.calls)};
/** Each handler a panel registers. */
export const HANDLERS: Readonly<Record<string, HandlerDef>> = ${JSON.stringify(side.handlers)};
/** The system tier's calls (lighthouse.system.<part>), Lighthouse's own apps' alone. */
export const SYSTEM: Readonly<Record<string, CallDef>> = ${JSON.stringify(system.calls)};
/** Every call of both tiers -- the public contract's (\`calls\`, every side's) and the system tier's -- with its
 * parameters' types, and the system tier's capabilities: what the capability check reads (capabilities.ts). */
export const TYPED: Readonly<{
  calls: Readonly<Record<string, TypedCall>>;
  system: Readonly<Record<string, TypedCall>>;
  systemCapabilities: readonly string[];
}> = ${JSON.stringify({ calls: typed(whole.calls), system: typed(whole.system), systemCapabilities: whole.system_capabilities })};
`;
  const options = { ...(await prettier.resolveConfig(DEFINITION)), filepath: DEFINITION };
  return prettier.format(body, options);
}

// ----------------------------------------------------------------

export async function generated() {
  const def = definition();
  const side = panelSide(def);
  const sys = definition(true);
  const sysSide = panelSide({ ...sys, handlers: {} });
  return [
    [DEFINITION, await definitionList(side, sysSide)],
    [DTS, await declarations(def, side)],
    [SYSTEM_DTS, await systemDeclarations(sys, sysSide)],
  ];
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const files = await generated();
  if (process.argv.includes("--check")) {
    const stale = files.filter(([f, text]) => !fs.existsSync(f) || fs.readFileSync(f, "utf8") !== text);
    for (const [f] of stale)
      console.error(
        `${path.relative(process.cwd(), f)} is not what the interface's definition makes: run \`pnpm gen:kit\``,
      );
    if (stale.length) process.exit(1);
  } else {
    for (const [f, text] of files) fs.writeFileSync(f, text);
  }
}
