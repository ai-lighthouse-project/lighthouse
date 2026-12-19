// What an app may call, by its manifest's capabilities: lighthouse_interface's capabilities.py's `check` (the interface's
// README, "Capabilities"), in TypeScript -- what a fake Lighthouse in JavaScript checks each call by (the panel kit's
// testing.ts), so a test refuses what the platform would, and what a server in TypeScript will (DESIGN.md, step 15).
// The interface's test vectors pin it, case by case, as they pin the Python one (capabilities.test.ts).
//
//   check(manifest, call, args, attached, side, firstParty)   throws why the call is refused: a LighthouseError of kind
//                                                             "not_found" (no such call), "invalid" (not its
//                                                             arguments) or "refused"; returns when it may
//   installRefusal(manifest, firstParty)                      why installing it is refused (a system capability, or a
//                                                             slot of the screen's own, asked by an app not first
//                                                             party), or null
import { TYPED, type TypedCall } from "./definition.ts";
import { failure } from "./errors.ts";
import { CAPABILITIES_DATA } from "./interface.gen.ts";
import { pyType } from "./py.ts";

/** An app's manifest, as far as the check reads it: app.toml's data, as its TOML parses. */
export interface CheckedManifest {
  name: string;
  label?: string;
  capabilities?: Readonly<Record<string, unknown>>;
  events?: readonly { name: string }[];
  /** (1.4) Its [[badges]] and [[status]] items, by name; where its panel draws. */
  badges?: readonly { name: string }[];
  status?: readonly { name: string }[];
  panel?: { slot?: string } | null;
  /** (1.6) Its [executor] role: an app serving agents' machine tools (a table of no keys in app.toml; true parsed). */
  executor?: unknown;
  /** (1.11) Its [[messages]]: the kinds agents.send's `kind` may name, each whether its words are the user's; (1.16)
   * what the group's other agents are shown of it (`shared`) and what its agent keeps (`kept`), with its `line`. */
  messages?: readonly { kind: string; by_user?: boolean; line?: string; shared?: string; kept?: string }[];
  /** (1.13) Who may use it: "all", every agent, a first party app's alone. */
  access?: string;
  /** (1.14) Its tools named as written, not <app>_<tool>: a first party app's alone. */
  exact_tool_names?: unknown;
  /** (1.15) Its tools, of which one that waits (its `waits`) is a first party app's alone. */
  tools?: readonly { name?: string; waits?: string }[];
}
/** (1.13) The access of an app for every agent (manifest.ts's ALL), a first party app's alone. */
const FOR_EVERY_AGENT = "all";
/** (1.4) The longest a badge's value, a status item's text, and either's tip may be (manifest.py's). */
export const LIMITS = { badge: 16, status: 40, tip: 200 } as const;
/** (1.4) The screen's own places a panel may draw in, a first party app's alone ([panel] slot: manifest.py's). */
export const SYSTEM_SLOTS = ["side", "overlay", "corner", "new_tab", "agent"] as const;

/** The types an app's events.insert puts in its agents' context, which the capability `context` needs (manifest.py). */
export const CONTEXT_TYPES = ["context_stream", "environment_update"] as const;
/** (1.6) The types an executor ([executor]) may insert besides, into its caller's channel, with `context`
 * (manifest.py's EXECUTOR_TYPES): `file_touched`, what each of its calls read and changed. */
export const EXECUTOR_TYPES = ["file_touched"] as const;
/** The host's records of an app's instances, which the app may read (manifest.py's HOST_RECORDS). */
export const HOST_RECORDS = [
  "app_opened",
  "app_closed",
  "app_attached",
  "app_detached",
  "app_call",
  "app_notified",
  "app_notice_settled",
  "app_named",
  "app_regrouped",
  "app_access",
  "app_machine",
] as const;
/** The arguments the way a call came adds, not the call's own: the instance it is bound to. */
export const CARRIED = ["instance"] as const;

/** (1.24) A capability's name now -> the key it has had (its name before, still read): the same capability, asked,
 * granted and refused alike (capabilities.json's `names`; DESIGN.md, "Agent, not actor"). */
export const CAPABILITY_NAMES: Readonly<Record<string, string>> = /* @__PURE__ */ Object.fromEntries(
  Object.entries(CAPABILITIES_DATA.names).filter(([k]) => k !== "$comment"),
);
/** ... and the other way: the name an app gives it now, for a key that has one. */
export const NAME_NOW: Readonly<Record<string, string>> = /* @__PURE__ */ Object.fromEntries(
  Object.entries(CAPABILITY_NAMES).map(([now, before]) => [before, now]),
);

const has = (m: CheckedManifest, capability: string): boolean => {
  // (1.24) by the key it has had, or its name now (capabilities.json's `names`): the same capability
  const now = NAME_NOW[capability];
  const v = m.capabilities ? (m.capabilities[capability] ?? (now ? m.capabilities[now] : undefined)) : undefined;
  return Array.isArray(v) ? v.length > 0 : !!v;
};
const labelOf = (m: CheckedManifest): string => m.label || m.name;
/** Why a call is refused for a capability the app does not ask: its words for the user (capabilities.json's `says`),
 * and its name (capabilities.py's `_asks`). */
const asks = (m: CheckedManifest, capability: string): string => {
  const known = (CAPABILITIES_DATA.capabilities as Readonly<Record<string, { says?: string }>>)[capability];
  return `${labelOf(m)} does not ask for ${known?.says ?? capability} (capabilities.${NAME_NOW[capability] ?? capability})`;
};
const reads = (m: CheckedManifest): readonly unknown[] => {
  const v = m.capabilities ? m.capabilities.reads : undefined;
  return Array.isArray(v) ? v : [];
};
const isContext = (t: string): boolean => (CONTEXT_TYPES as readonly string[]).includes(t);
const isExecutors = (t: string): boolean => (EXECUTOR_TYPES as readonly string[]).includes(t);

/** Whether the app may read events of type `t`: its own, the context types, the host's records of it, and those its
 * `reads` names (Manifest.may_read). */
export const mayRead = (m: CheckedManifest, t: string): boolean =>
  t.startsWith(`${m.name}.`) || isContext(t) || (HOST_RECORDS as readonly string[]).includes(t) || reads(m).includes(t);

/** Whether the app may insert an event of type `t`: one it declares, or a context type -- and, an executor's (1.6),
 * `file_touched` (Manifest.may_insert). */
export const mayInsert = (m: CheckedManifest, t: string): boolean =>
  isContext(t) || (m.events || []).some((e) => e.name === t) || (!!m.executor && isExecutors(t));

const isBytes = (v: unknown): boolean => v instanceof ArrayBuffer || ArrayBuffer.isView(v as ArrayBufferView);
const OF_TYPE: Readonly<Record<string, (v: unknown) => boolean>> = {
  string: (v) => typeof v === "string",
  integer: (v) => typeof v === "number" && Number.isInteger(v),
  number: (v) => typeof v === "number",
  boolean: (v) => typeof v === "boolean",
  object: (v) => !!v && typeof v === "object" && !Array.isArray(v) && !isBytes(v),
  array: (v) => Array.isArray(v),
  bytes: isBytes,
  null: (v) => v === null,
};
/** A value's type as Python names it (type(value).__name__), as the Python check says it. */
const typeName = (v: unknown): string => (isBytes(v) ? "bytes" : pyType(v));

/** Invalid unless `args` are the call's: each required one given, none it doesn't take, each of its type. */
export function checkArguments(name: string, call: TypedCall, args: Readonly<Record<string, unknown>>): void {
  const declared = new Map(Object.entries(call.params).map(([p, t]) => [p.replace(/\?$/, ""), [p, t] as const]));
  const unknown = Object.keys(args).filter((k) => !declared.has(k) && !(CARRIED as readonly string[]).includes(k));
  if (unknown.length)
    throw failure(
      "invalid",
      `${name}: takes no ${unknown.sort().join(", ")} (it takes ${[...declared.keys()].join(", ") || "nothing"})`,
    );
  for (const [p, [raw, kind]] of declared) {
    const v = args[p];
    if (v === null || v === undefined) {
      if (!raw.endsWith("?")) throw failure("invalid", `${name}: ${p} is required`);
      continue;
    }
    const ok = OF_TYPE[kind];
    if (ok && !ok(v)) throw failure("invalid", `${name}: ${p} is ${kind}, not ${typeName(v)}`);
  }
}

const systemRefusal = (m: CheckedManifest, name: string, system: TypedCall, firstParty: boolean): string =>
  firstParty
    ? `${name}: ${asks(m, system.capability || "")}`
    : `${name}: Lighthouse's system tier -- only an app that comes with Lighthouse may make it, and ${labelOf(m)} is not one`;

/** Whether app `m` may make `call` with `args` from `side` ("backend" or "panel"), bound to an instance whose attached
 * agents are `attached` -- the app first party or not (`firstParty`: one that comes with Lighthouse). Throws a
 * LighthouseError: "not_found", no such call; "invalid", not its arguments; "refused", not its to make. */
export function check(
  m: CheckedManifest,
  call: string,
  args: Readonly<Record<string, unknown>>,
  attached: readonly string[] = [],
  side: "backend" | "panel" = "backend",
  firstParty = false,
): void {
  const pub = TYPED.calls[call],
    system = TYPED.system[call];
  if (!pub && !system) throw failure("not_found", `${call}: no such call`);
  const tier = !!system && firstParty && has(m, system.capability || "");
  const c = tier ? system : pub;
  if (!c) throw failure("refused", systemRefusal(m, call, system, firstParty));
  if (c.where === "panel" && side !== "panel")
    throw failure("refused", `${call}: the panel's alone (lighthouse.ui), not the backend's`);
  if (c.where === "backend" && side === "panel")
    throw failure("refused", `${call}: the backend's alone, not the panel's`);
  try {
    checkArguments(call, c, args);
  } catch (e) {
    if (!system || c === system) throw e;
    checkArguments(call, system, args); // the system tier's own arguments: refused, not invalid
    throw failure("refused", systemRefusal(m, call, system, firstParty));
  }
  // (step 35) a group merged whole into another: `organize`'s too, not `regroup`'s alone (Chat's: an agent's own)
  if (
    tier &&
    call === "tree.regroup" &&
    args.from_group !== undefined &&
    args.from_group !== null &&
    !has(m, "organize")
  )
    throw failure("refused", `${call}: a group merged into another (from_group) -- ${asks(m, "organize")}`);
  if (tier) return; // any agent of the home: its system capability is all
  const channel = args.channel as string | undefined;
  const mine = channel !== undefined && attached.includes(channel);
  if (call === "agents.send" || call === "agents.answer" || call === "agents.interrupt") {
    if (mine && (has(m, "message_agents") || has(m, "message_actors"))) return;
    if (!mine && has(m, "message_actors")) return;
    throw failure(
      "refused",
      mine
        ? asks(m, "message_agents")
        : `${channel}: not an agent attached to this ${labelOf(m)}, and ${asks(m, "message_actors")}`,
    );
  }
  if (call === "agents.start") {
    const need = args.attach !== false ? "message_agents" : "message_actors";
    if (!has(m, need)) throw failure("refused", asks(m, need));
    return;
  }
  if (call === "apps.use" || call === "apps.call") {
    // (1.32) `app` one its capabilities.uses names, never itself (the platform checks the instance is of its group)
    const app = args.app;
    if (app === m.name)
      throw failure("refused", `${call}: ${labelOf(m)}'s own tools are its own to run, not another app's to call`);
    const uses = m.capabilities?.uses;
    if (!Array.isArray(uses) || !uses.includes(app))
      throw failure(
        "refused",
        `${String(app)}: not an app ${labelOf(m)} uses (capabilities.uses names the apps it may)`,
      );
    return;
  }
  if ((call === "agents.list" || call === "agents.states") && args.all && !has(m, "actors"))
    throw failure("refused", asks(m, "actors"));
  if (call === "agents.state" && !mine && !has(m, "actors"))
    throw failure("refused", `${channel}: not an agent attached to this ${labelOf(m)}, and ${asks(m, "actors")}`);
  if (call === "agents.transcript" && !mine)
    throw failure("refused", `${channel}: not an agent attached to this ${labelOf(m)}: only theirs is read`);
  if (call === "agents.close" && !mine)
    throw failure("refused", `${channel}: not an agent attached to this ${labelOf(m)}: only its own are closed`);
  if (call === "events.read" || call === "events.subscribe") {
    const refused = ((args.types as unknown[]) || []).map(String).filter((t) => !mayRead(m, t));
    if (refused.length)
      throw failure(
        "refused",
        `${refused.join(", ")}: not event types ${m.name} may read (its own, the context types, the host's records ` +
          `of it, and those its capabilities.reads names)`,
      );
  }
  if (call === "events.insert") {
    const kinds = ((args.events as unknown[]) || []).map((e) =>
      e && typeof e === "object" ? (e as { type?: unknown }).type : undefined,
    );
    const refused = kinds.filter((t) => typeof t !== "string" || !mayInsert(m, t)).map(String);
    if (refused.length)
      throw failure(
        "refused",
        `${refused.join(", ")}: not event types ${m.name} may insert (its own, declared, or context_stream, ` +
          `environment_update)`,
      );
    const told = kinds.filter((t): t is string => typeof t === "string" && (isContext(t) || isExecutors(t)));
    if (told.length && !has(m, "context"))
      throw failure(
        "refused",
        `${[...new Set(told)].sort().join(", ")}: what agents are told, and ${asks(m, "context")}`,
      );
  }
  if (call === "badges.set") {
    if (!(m.badges || []).some((b) => b.name === args.badge))
      throw failure("refused", `${String(args.badge)}: not a badge ${labelOf(m)} declares ([[badges]])`);
    if (!mine && !has(m, "actors"))
      throw failure("refused", `${channel}: not an agent attached to this ${labelOf(m)}, and ${asks(m, "actors")}`);
    noLonger(call, args, [
      ["value", LIMITS.badge],
      ["tip", LIMITS.tip],
    ]);
  }
  if (call === "status.set") {
    if (!(m.status || []).some((x) => x.name === args.item))
      throw failure("refused", `${String(args.item)}: not a status item ${labelOf(m)} declares ([[status]])`);
    noLonger(call, args, [
      ["text", LIMITS.status],
      ["tip", LIMITS.tip],
    ]);
  }
  if (c.capability && !has(m, c.capability)) throw failure("refused", asks(m, c.capability));
}

function noLonger(call: string, args: Readonly<Record<string, unknown>>, limits: [string, number][]): void {
  for (const [key, most] of limits)
    if (String(args[key] ?? "").length > most)
      throw failure("invalid", `${call}: ${key} is ${most} characters at most`);
}

/** Why installing app `m` is refused -- a capability only a first party app may ask (the system tier's), asked by one
 * that is not -- or null: it may be. */
export function installRefusal(m: CheckedManifest, firstParty: boolean): string | null {
  const asked = TYPED.systemCapabilities.filter((c) => has(m, c)).map((c) => `capabilities.${c}`);
  const slot = m.panel && m.panel.slot;
  if (slot && (SYSTEM_SLOTS as readonly string[]).includes(slot))
    asked.push(`the screen's ${slot} slot ([panel] slot)`);
  if (m.access === FOR_EVERY_AGENT) asked.push('access "all" (every agent)'); // (1.13)
  if (m.exact_tool_names === true) asked.push("tools named as written (exact_tool_names)"); // (1.14)
  if ((m.tools ?? []).some((t) => t.waits !== undefined)) asked.push("tools that wait (a tool's waits)"); // (1.15)
  if (firstParty || !asked.length) return null;
  return `${labelOf(m)} asks for ${asked.join(", ")}, which only an app that comes with Lighthouse may have`;
}
