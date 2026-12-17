// THE GATE (DESIGN.md, step 15, section 2): every call of the apps' contract checked once and handed to the part that
// answers it, whatever the transport -- a socket of the page's or of a panel's (connection.ts), an app's backend's
// stdin (apps/, step 15.5). The Python server's apps/calls.py's `serve` and `system_of`, apps/capabilities.py's
// `check`, apps/compositor.py's principal, api/panel_socket.py's `served`:
//
//   serve(who, call, args, ...)   the call made by `who` (a Principal: an app's, or the compositor's) with `args` (its
//                                 instance among them: {id, gatherer}), checked and answered: a call of no part
//                                 refused 404 "no such call"; the instance it is bound to found (the compositor's:
//                                 none unless the call names one; an app's own call, or a first party app's of the
//                                 system tier: none, else the one it names, of its own); then the ONE capability check
//                                 (@lighthouse/protocol's `check`, pinned by the interface's vectors) -- an instance of
//                                 another app 403, a call the caller does not make 404, the manifest's refusals --
//                                 then its part's answer; a call no part answers yet, "not here yet" (owners.ts)
//   compositor                    the page itself as a caller: Lighthouse's own, trusted as a first party app, asking every
//                                 system capability, bound to no instance of its own; SERVED, what it may call: the
//                                 system tier's calls and the public calls that need no instance (PUBLIC)
//   panelCalls(system)            the calls a panel's hello lists: the definition's for both sides, those its
//                                 connection answers itself (LOCAL), and the system tier's for both sides of the system
//                                 capabilities `system` (systemOf: those a first party app's manifest asks)
//   answer(part, answers)         a part's answers registered (each call one part's: a second refused)
import { check, PROTOCOL, TYPED, type CheckedManifest, type LighthouseError } from "@lighthouse/protocol";
import {
  AppError,
  type Answer,
  type Bound,
  type CallContext,
  type Instances,
  type Principal,
} from "../../interfaces/dispatch.ts";
import { ownerOf } from "./answered_by.ts";

export const VERSION = PROTOCOL;
export const BOTH = "both";
/** The public calls the compositor makes: those whose answer is no instance's. */
export const PUBLIC = ["agents.harnesses"] as const;
/** The calls a backend makes bound to no instance: the app's own (definition.json's `unbound`). */
export const UNBOUND = new Set([
  "instances.list",
  "data.folder",
  "data.home",
  "settings.get",
  "status.set",
  "machines.list",
  "machines.add",
  "machines.remove",
]);
/** The panel's calls its connection answers itself: what its backend tells its panels, and its backend's stream of
 * frames for this instance. */
export const LOCAL = ["ui.on_message", "requests.stream"] as const;
/** The system tier's capabilities. */
export const SYSTEM_CAPABILITIES: readonly string[] = TYPED.systemCapabilities;
/** What a status means as the protocol says it (calls.py's KINDS). */
export const KINDS: Readonly<Record<number, string>> = {
  400: "invalid",
  401: "refused",
  403: "refused",
  404: "not_found",
  409: "refused",
  410: "gone",
  413: "invalid",
  502: "gone",
  503: "gone",
};
/** A refusal's kind -> its status (capabilities.py's STATUS). */
const STATUS: Readonly<Record<string, number>> = {
  refused: 403,
  not_found: 404,
  invalid: 400,
  gone: 410,
};

/** An AppError's kind as the protocol says it: its own, else its status's; or a status's. */
export function kindOf(err: AppError | number): string {
  if (typeof err !== "number") {
    if (err.kind) return err.kind;
    err = err.status;
  }
  return KINDS[err] ?? "error";
}

const COMPOSITOR_MANIFEST: CheckedManifest = {
  name: "compositor",
  label: "The page",
  capabilities: Object.fromEntries(SYSTEM_CAPABILITIES.map((c) => [c, true])),
};
export const SERVED: readonly string[] = [...new Set([...Object.keys(TYPED.system), ...PUBLIC])].sort();
export const COMPOSITOR: Principal = {
  name: "compositor",
  manifest: COMPOSITOR_MANIFEST,
  firstParty: true,
  instanced: false,
  serves: new Set(SERVED),
};

/** The system capabilities an app may use: those its manifest asks, if it is first party; none, for any other. */
export function systemOf(m: CheckedManifest, firstParty: boolean): string[] {
  if (!firstParty) return [];
  return SYSTEM_CAPABILITIES.filter((c) => {
    const v = m.capabilities ? m.capabilities[c] : undefined;
    return Array.isArray(v) ? v.length > 0 : !!v;
  });
}

/** The calls a panel makes over its connection (module doc). */
export function panelCalls(system: readonly string[] = []): string[] {
  const out = new Set<string>(LOCAL);
  for (const [name, c] of Object.entries(TYPED.calls)) if (c.where === BOTH) out.add(name);
  for (const [name, c] of Object.entries(TYPED.system))
    if (c.where === BOTH && c.capability && system.includes(c.capability)) out.add(name);
  return [...out].sort();
}

/** The calls the platform serves an app's backend: what its hello lists (apps/process.py's `calls.served`) -- the
 * definition's but those a panel alone makes (the page's, postMessage), and the system tier's (but the page's own) of
 * the system capabilities `system` (systemOf), so that its `lighthouse.has` says them. */
export function backendCalls(system: readonly string[] = []): string[] {
  const out = new Set<string>();
  for (const [name, c] of Object.entries(TYPED.calls)) if (c.where !== "panel") out.add(name);
  for (const [name, c] of Object.entries(TYPED.system))
    if (c.where !== "panel" && c.capability && system.includes(c.capability)) out.add(name);
  return [...out].sort();
}

/** The calls that message an agent: one of the instance's group's counts as its own (Dispatch's `checked`). */
const MESSAGES = new Set(["agents.send", "agents.answer", "agents.interrupt"]);

/** Where no part finds instances yet (before relationships/, step 15.3): a call naming one is told so. */
export const NO_INSTANCES: Instances = {
  named: () => {
    throw new AppError("no app window here: nothing keeps them", 404, "not_found");
  },
  of: () => {
    throw new AppError("no app window here: nothing keeps them", 404, "not_found");
  },
  found: () => Promise.reject(new AppError("no app window here: nothing keeps them", 404, "not_found")),
  agentsOf: () => [],
};

export class Dispatch {
  private answers = new Map<string, { part: string; answer: Answer }>();
  instances: Instances;

  constructor(instances: Instances = NO_INSTANCES) {
    this.instances = instances;
  }

  /** `part`'s answers registered: each call it answers (module doc). Error: a call another part answers already. */
  answer(part: string, answers: Record<string, Answer>): void {
    for (const [call, answer] of Object.entries(answers)) {
      const had = this.answers.get(call);
      if (had && had.part !== part) throw new Error(`${call} is answered by ${had.part}/ already: one part a call`);
      this.answers.set(call, { part, answer });
    }
  }

  /** The part that answers `call` now (null: none yet). */
  answeredBy(call: string): string | null {
    return this.answers.get(call)?.part ?? null;
  }

  /** The call checked (`checked`) and answered by its part (module doc). Throws an AppError of what refused it. */
  async serve(
    who: Principal,
    call: string,
    args: Record<string, unknown>,
    o: {
      side?: "backend" | "panel";
      seat?: string;
      /** an app's backend's connection's seat (calls.py's `backend_seat`): each instance a seat of it */
      backendSeat?: string;
      panel?: string | null;
      signal?: AbortSignal;
    } = {},
  ): Promise<unknown> {
    const got = this.answers.get(call);
    // (a call of the definition no part answers: refused before anything of it is looked at)
    if (!got && (call in TYPED.calls || call in TYPED.system))
      throw new AppError(`${call}: ${ownerOf(call) ?? "no part"} answers none here`, 404, "not_found");
    const inst = await this.checked(who, call, args, o.side ?? "backend");
    const given = Object.fromEntries(Object.entries(args).filter(([k]) => k !== "instance"));
    if (!got) throw new AppError(`${call}: no such call`, 404);
    const c: CallContext = {
      who,
      instance: inst,
      seat: o.seat ?? (o.backendSeat ? `${o.backendSeat}:${inst ? inst.id : ""}` : `app:${who.name}`),
      panel: o.panel ?? null,
      signal: o.signal ?? new AbortController().signal,
    };
    return got.answer(c, given);
  }

  /** The call checked as `who` makes it from `side` -> the instance it is bound to. AppError: refused (module doc). A
   * message to an agent of the instance's group (MESSAGES) is to one of its own: every agent of its group may use it
   * (DESIGN.md step 44; an app written before it -- Slack's toAgent -- attached such an agent first). */
  async checked(
    who: Principal,
    call: string,
    args: Record<string, unknown>,
    side: "backend" | "panel" = "backend",
  ): Promise<Bound | null> {
    if (!(call in TYPED.calls) && !(call in TYPED.system)) throw new AppError(`${call}: no such call`, 404);
    const bound = args.instance;
    let inst: Bound | null;
    if (!who.instanced) inst = bound ? this.instances.named(bound) : null;
    else {
      const free = UNBOUND.has(call) || (who.firstParty && call in TYPED.system);
      inst = free && !bound ? null : this.instances.of(who.name, bound);
    }
    if (inst && who.instanced && inst.app !== who.name)
      throw new AppError(`${inst.id}: not an instance of ${who.name}`, 403);
    if (who.serves && !who.serves.has(call))
      throw new AppError(`${call}: not a call ${who.manifest.label || who.manifest.name} makes`, 404);
    let attached = inst ? this.instances.agentsOf(inst) : [];
    const ch = args.channel;
    if (inst && MESSAGES.has(call) && typeof ch === "string" && !attached.includes(ch) && this.instances.groupOf)
      if ((await this.instances.groupOf(ch)) === inst.gatherer) attached = [...attached, ch];
    try {
      check(who.manifest, call, args, attached, side, who.firstParty);
    } catch (err) {
      const e = err as LighthouseError;
      throw new AppError(e.message, STATUS[e.kind] ?? 400);
    }
    return inst;
  }
}
