// A fake Lighthouse in JavaScript (`@lighthouse/kit/testing`), for the unit tests of a panel and of a feature of the page
// ported to the `lighthouse` interface (DESIGN.md, "The end", step 3): an in-memory `lighthouse` object, the same calls and
// types a panel's has -- public and system tier, built from the definition's tables as the panel kit's is
// (@lighthouse/protocol) -- each call checked as the platform checks it (the protocol's capability check, which the
// interface's test vectors pin), answered by what the test gives or by defaults, its streams the test's to push into,
// and every call recorded. The Python one is lighthouse_app.testing's FakeLighthouse, for an app's backend. The kit's
// README.md says how to use it.
import {
  apiPath,
  bindCall,
  bindParts,
  CALLS,
  camel,
  check,
  definitionName,
  failure,
  follow,
  HANDLERS,
  handlerArgs,
  handlerKey,
  makeStream,
  PROTOCOL,
  SYSTEM,
  tell,
  toolResult,
  TYPED,
  type CheckedManifest,
  type LighthouseStream,
} from "@lighthouse/protocol";
import type { LighthouseInstance } from "../lighthouse";
import { endPresses, followPress } from "./press.js";
import type { LighthouseFirstParty } from "../lighthouse-system";

/** What a call is answered with: a value, or fn(args) -> its value (or a promise of it; thrown: refused). A stream's:
 * a value, its first item; or fn(args, stream), which pushes its items itself. */
export type FakeAnswer = unknown;

export interface FakeOptions {
  /** The app's manifest, as its app.toml's data: what it may call. Default: Lighthouse's own app asking every system
   * capability ({name: "probe", capabilities: {chat: true}}, first party). null: every call allowed (its arguments
   * still checked). */
  manifest?: CheckedManifest | null;
  /** Whether the app comes with Lighthouse (the system tier's need). Default: true with the default manifest, else false. */
  firstParty?: boolean;
  /** The instance its panel shows -- `lighthouse.instance` -- or null for none (the page's own: the compositor's). */
  instance?: Partial<LighthouseInstance> | null;
  /** The channels of the agents attached to it. */
  attached?: string[];
  /** The calls served, as the platform's hello lists them (definition names, "agents.view"): any other refused as
   * none here (not_found). Default: every public call a panel makes, and the system tier's of the system
   * capabilities the app asks, if it is first party. */
  calls?: readonly string[];
  /** Each call's answer, by its definition name (FakeAnswer). */
  answers?: Record<string, FakeAnswer>;
  /** The platform's own origin (`lighthouse.origin`). Default: http://127.0.0.1:4200. */
  origin?: string;
}

/** A stream a call opened, which the test pushes into. */
export interface FakeStream {
  readonly call: string;
  readonly args: Record<string, unknown>;
  /** Whether it has ended, either side ending it. */
  readonly closed: boolean;
  /** An item, to each listener. */
  push(item: unknown): void;
  /** It ended from Lighthouse's side; with `error`, failed (failure(kind, message), @lighthouse/protocol). */
  end(error?: Error | null): void;
}

/** A call made, as the fake was asked it (its args by name, as the definition names them). */
export interface FakeCall {
  call: string;
  args: Record<string, unknown>;
}

/** An app asking every capability there is: a fake given no manifest checks a call's arguments by it, nothing else. */
const ANY: CheckedManifest = {
  name: "any",
  capabilities: Object.fromEntries(
    [
      ...TYPED.systemCapabilities,
      ...[...Object.values(TYPED.calls), ...Object.values(TYPED.system)].map((c) => c.capability),
      "actors",
      "message_actors",
      "message_agents",
      "context",
      "transcript",
    ]
      .filter((c): c is string => !!c)
      .map((c) => [c, true]),
  ),
};
const DEFAULT_MANIFEST: CheckedManifest = {
  name: "probe",
  label: "Probe",
  capabilities: Object.fromEntries(TYPED.systemCapabilities.map((c) => [c, true])),
};
/** What a call answers when the test gives nothing, by what the definition says it answers. */
const BY_TYPE: Readonly<Record<string, () => unknown>> = {
  null: () => null,
  object: () => ({}),
  array: () => [],
  string: () => "",
  integer: () => 0,
  number: () => 0,
  boolean: () => false,
};
/** The page's streams that give what is now first: the theme, the agent in focus, the panel's mode, and (the system
 * tier's) what the page shows -- nothing, the page in front. */
const NOW_FIRST: Readonly<Record<string, unknown>> = {
  "ui.theme": { mode: "light", vars: {} },
  "ui.selection": null,
  "ui.mode": "whole",
  "layout.watch": { tabs: [], shown: [], front: true },
};

type Fn = (...a: unknown[]) => unknown;

export class FakeLighthouse {
  /** The `lighthouse` object a panel (or a ported feature) is given. */
  readonly lighthouse: LighthouseFirstParty;
  /** Every call made, in order (those refused too). */
  readonly calls: FakeCall[] = [];
  /** The calls refused, and why: {call, kind, message}. */
  readonly refused: { call: string; kind: string; message: string }[] = [];
  /** The answers given, by call: set more as the test goes. */
  readonly answers: Record<string, FakeAnswer>;
  /** The agents attached to its instance (agents.attach and detach change it). */
  readonly attached: string[];
  /** The events inserted (events.insert), each {row_id, type, payload, properties: {channel, ...}}: what events.read and
   * events.subscribe give back. */
  readonly rows: Record<string, unknown>[] = [];
  /** The app's settings (settings.get), as the user set them. */
  settings: Record<string, unknown> = {};
  readonly manifest: CheckedManifest | null;
  readonly firstParty: boolean;
  readonly served: ReadonlySet<string>;
  readonly origin: string;
  #open = true;
  readonly #streams: FakeStream[] = [];
  readonly #opening = new Map<string, ((s: FakeStream) => void)[]>();
  readonly #reopened = new Set<() => void>();
  readonly #handlers = new Map<string, Map<string, Fn[]>>();
  readonly #instance: LighthouseInstance | null;

  constructor(o: FakeOptions = {}) {
    this.manifest = o.manifest === undefined ? DEFAULT_MANIFEST : o.manifest;
    this.firstParty = o.firstParty ?? o.manifest === undefined;
    this.attached = [...(o.attached || [])];
    this.answers = { ...(o.answers || {}) };
    this.origin = o.origin || "http://127.0.0.1:4200";
    const m = this.manifest;
    const label = (m && (m.label || m.name)) || "App";
    this.#instance =
      o.instance === null
        ? null
        : Object.freeze({
            app: (m && m.name) || "app",
            label,
            group: "g",
            id: "i1",
            title: label,
            folder: null,
            ...(o.instance || {}),
          });
    const systemCaps = TYPED.systemCapabilities.filter((c) => this.firstParty && !!m && !!m.capabilities?.[c]);
    this.served = new Set(
      o.calls ||
        [
          ...Object.keys(CALLS),
          ...Object.entries(SYSTEM)
            .filter(([, c]) => !m || systemCaps.includes(c.capability || ""))
            .map(([n]) => n),
        ].filter((n, i, all) => all.indexOf(n) === i),
    );
    this.lighthouse = this.#build();
  }

  // ---------------------------------------------------------------- what the test does

  /** The streams of `call` opened so far (every one, none named), oldest first. */
  streams(call?: string): FakeStream[] {
    return this.#streams.filter((s) => !call || s.call === call);
  }

  /** The newest open stream of `call`; an Error if none is open. */
  stream(call: string): FakeStream {
    const s = [...this.#streams].reverse().find((x) => x.call === call && !x.closed);
    if (!s) throw new Error(`no open stream of ${call}`);
    return s;
  }

  /** fn(stream) for each stream of `call` as it opens (before its first item). */
  onStream(call: string, fn: (s: FakeStream) => void): void {
    this.#opening.set(call, [...(this.#opening.get(call) || []), fn]);
  }

  /** An item pushed to every open stream of `call`. */
  push(call: string, item: unknown): void {
    for (const s of this.#streams) if (s.call === call && !s.closed) s.push(item);
  }

  /** The calls made of `call` (each its args), in order. */
  made(call: string): Record<string, unknown>[] {
    return this.calls.filter((c) => c.call === call).map((c) => c.args);
  }

  /** The connection gone, as when the platform restarts: each open stream ended "gone", and every call failing so
   * until `reopen`. */
  drop(): void {
    this.#open = false;
    for (const s of this.#streams) if (!s.closed) s.end(failure("gone", "the fake's connection closed"));
  }

  /** The connection open again: what waits for it told (events.on subscribed again). */
  reopen(): void {
    this.#open = true;
    for (const fn of [...this.#reopened]) fn();
  }

  /** A tool its manifest says the panel answers, called as an agent calls it: its result, {content, isError}. */
  async tool(name: string, args: Record<string, unknown> = {}, caller: Record<string, unknown> = {}) {
    return (await this.#handle("panel_tool", { tool: name, args, caller })) as {
      content: { type: string; text: string }[];
      isError?: boolean;
    };
  }
  /** What the page asks of the panel (an intent: open-file, open-url, ...). */
  intent(kind: string, data: Record<string, unknown> = {}): Promise<unknown> {
    return this.#handle("intent", { kind, data });
  }
  /** A link to something in the app opened (`ag://<app>/<path>#<part>`). */
  link(form: string, values: Record<string, unknown>, part?: string): Promise<unknown> {
    return this.#handle("link", { form, values, ...(part !== undefined ? { part } : {}) });
  }
  /** One of its notices clicked. */
  noticeOpened(where: Record<string, unknown>, id: string): Promise<unknown> {
    return this.#handle("notice_opened", { where, id });
  }
  /** (1.4) Something dropped on the panel (another panel's drag, or the page's own) at (x, y): whether it took it. */
  dropOn(item: Record<string, unknown>, x = 0, y = 0): Promise<unknown> {
    return this.#handle("drop", { item, x, y });
  }
  /** (1.4) The mouse's button let go where the panel's frame never hears it (over a native page of the desktop app):
   * every press it follows (ui.followPress) ended, as the page's word ends them. */
  released(): void {
    endPresses();
  }
  /** The user's change of its settings: kept, and its settings_changed handler told. */
  setSettings(values: Record<string, unknown>): Promise<unknown> {
    this.settings = { ...this.settings, ...values };
    return this.#handle("settings_changed", { settings: { ...this.settings } });
  }

  // ---------------------------------------------------------------- the object

  #build(): LighthouseFirstParty {
    const o: Record<string, unknown> = {};
    const call = (name: string, on: string) => {
      const def = (on === "lighthouse.system" ? SYSTEM : CALLS)[name];
      const js = `${on}.${name.split(".")[0]}.${camel(name.split(".")[1])}`;
      return bindCall(
        js,
        def,
        (args) => this.#ask(name, args, on === "lighthouse.system"),
        (args) => this.#open_(name, args),
      );
    };
    bindParts(o, CALLS, (name) => call(name, "lighthouse"));
    for (const [name, h] of Object.entries(HANDLERS)) {
      const [part, what] = h.as.split(".");
      if (!o[part]) o[part] = {};
      (o[part] as Record<string, unknown>)[camel(what)] = h.key
        ? (k: unknown, fn: Fn) => this.#register(name, String(k), fn)
        : (fn: Fn) => this.#register(name, "", fn);
    }
    const system = bindParts({}, SYSTEM, (name) => call(name, "lighthouse.system"));
    for (const part of Object.values(system)) Object.freeze(part);
    o.system = Object.freeze(system);
    const agents = o.agents as Record<string, unknown>,
      events = o.events as Record<string, unknown>,
      ui = o.ui as Record<string, unknown>;
    const inst = this.#instance;
    const isOpen = () => this.#open;
    agents.tell = (text: string, opts?: Record<string, unknown>) =>
      tell(o as never, text, opts, (inst && inst.label) || "app");
    events.on = (types: unknown[], fn: (e: Record<string, unknown>) => void, opts?: Record<string, unknown>) =>
      follow(o as never, types, fn, opts, {
        get isOpen() {
          return isOpen();
        },
        whenOpen: (fn) => {
          const again = () => {
            this.#reopened.delete(again);
            fn();
          };
          this.#reopened.add(again);
          return () => this.#reopened.delete(again);
        },
      });
    ui.popup = (name: string, opts?: Record<string, unknown>) =>
      this.#ask("ui.popup", { name, ...(opts || {}) }, false);
    ui.followPress = followPress; // (the kit's own, as it is: the panel's window's events, nothing of Lighthouse's)
    Object.assign(o, {
      protocol: PROTOCOL,
      instance: inst,
      origin: this.origin,
      popup: null,
      has: (name: string) => {
        const n = definitionName(name);
        return this.served.has(n.startsWith("system.") ? n.slice(7) : n);
      },
      url: (path: string, query?: Record<string, unknown>) => apiPath(path, query, inst?.group || "", inst?.id || ""),
      request: (path: string, body?: unknown, options?: Record<string, unknown>) =>
        this.#ask("request", { path, body, options }, false),
      stream: (path: string, query?: Record<string, unknown>) => this.#open_("stream", { path, query }),
    });
    for (const part of Object.keys(o)) if (o[part] && typeof o[part] === "object") Object.freeze(o[part]);
    return Object.freeze(o) as unknown as LighthouseFirstParty;
  }

  /** Why `name` is refused now, recorded; null: it may be made. The kit's own (request, stream) are never checked. */
  #refusal(name: string, args: Record<string, unknown>): Error | null {
    this.calls.push({ call: name, args });
    if (name === "request" || name === "stream") return this.#open ? null : failure("gone", "the fake is closed");
    let e: Error | null = null;
    if (!this.served.has(name)) e = failure("not_found", `${name}: no such call here`);
    else if (!this.#open) e = failure("gone", `${name}: the fake's connection is closed`);
    else
      try {
        check(this.manifest || ANY, name, args, this.attached, "panel", this.firstParty || !this.manifest);
      } catch (x) {
        e = x as Error;
        if (!this.manifest && (x as { kind?: string }).kind === "refused") e = null; // (no manifest: every call allowed)
      }
    if (e) this.refused.push({ call: name, kind: (e as { kind?: string }).kind || "error", message: e.message });
    return e;
  }

  async #ask(name: string, args: Record<string, unknown>, system: boolean): Promise<unknown> {
    const refused = this.#refusal(name, args);
    if (refused) throw refused;
    await Promise.resolve();
    if (name in this.answers) {
      const a = this.answers[name];
      return typeof a === "function" ? await (a as Fn)(args) : a;
    }
    return this.#default(name, args, system);
  }

  #default(name: string, args: Record<string, unknown>, system: boolean): unknown {
    const ch = String(args.channel ?? "");
    switch (name) {
      case "agents.attached":
        return [...this.attached];
      case "agents.attach":
        if (!this.attached.includes(ch)) this.attached.push(ch);
        return null;
      case "agents.detach":
        if (this.attached.includes(ch)) this.attached.splice(this.attached.indexOf(ch), 1);
        return null;
      case "agents.state":
        return { status: "idle", turn_over: true, asking: null, failing: null, stopped: null, name: ch };
      case "events.read":
        return this.#rows(args);
      case "events.insert":
        return this.#insert(args);
      case "notices.send":
        return `n${this.made("notices.send").length}`;
      case "settings.get":
        return { ...this.settings };
      case "request":
        throw failure("not_found", `${String(args.path)}: no answer given (fake.answers.request)`);
      case "ui.popup":
        throw failure("refused", "the fake has no page to open a popup in (fake.answers['ui.popup'])");
      case "config.look": // (the system tier's: the page's look as picked, each given set)
        return { theme: String(args.theme ?? "system"), avatars: String(args.avatars ?? "acting") };
      case "notify.leave":
        return "default";
    }
    const def = (system ? TYPED.system : TYPED.calls)[name];
    return (BY_TYPE[def ? def.returns : "null"] || BY_TYPE.null)();
  }

  #rows(args: Record<string, unknown>): Record<string, unknown>[] {
    const types = ((args.types as unknown[]) || []).map(String),
      after = Number(args.after) || 0;
    return this.rows.filter(
      (r) =>
        types.includes(String(r.type)) &&
        Number(r.row_id) > after &&
        (args.channel === undefined || (r.properties as Record<string, unknown>).channel === args.channel),
    );
  }

  #insert(args: Record<string, unknown>): null {
    for (const e of (args.events as Record<string, unknown>[]) || []) {
      const row = {
        row_id: this.rows.length + 1,
        type: e.type,
        payload: e.payload,
        ...(e.id ? { id: e.id } : {}),
        properties: {
          app: this.manifest?.name || "app",
          instance: this.#instance?.id || "",
          ...(args.channel !== undefined ? { channel: args.channel } : {}),
        },
      };
      this.rows.push(row);
      for (const s of this.#streams)
        if (s.call === "events.subscribe" && !s.closed && this.#rows({ ...s.args, after: 0 }).includes(row))
          s.push(row);
    }
    return null;
  }

  #open_(name: string, args: Record<string, unknown>): LighthouseStream<unknown> {
    const refused = this.#refusal(name, args);
    return makeStream((item, end) => {
      if (refused) {
        queueMicrotask(() => end(refused));
        return null;
      }
      let closed = false;
      const s: FakeStream = {
        call: name,
        args,
        get closed() {
          return closed;
        },
        push: (v: unknown) => {
          if (!closed) item(v);
        },
        end: (e?: Error | null) => {
          if (closed) return;
          closed = true;
          end(e || null);
        },
      };
      this.#streams.push(s);
      queueMicrotask(() => {
        if (closed) return;
        for (const fn of this.#opening.get(name) || []) fn(s);
        if (name === "events.subscribe") for (const r of this.#rows(args)) s.push(r);
        else if (name in this.answers) {
          const a = this.answers[name];
          if (typeof a === "function") (a as Fn)(args, s);
          else s.push(a);
        } else if (name in NOW_FIRST) s.push(NOW_FIRST[name]);
      });
      return () => {
        closed = true;
      };
    });
  }

  // ---------------------------------------------------------------- its handlers

  #register(name: string, key: string, fn: Fn): void {
    if (typeof fn !== "function") throw new TypeError(`${HANDLERS[name].as}: a function, please`);
    if (!this.#handlers.has(name)) this.#handlers.set(name, new Map());
    const byKey = this.#handlers.get(name)!;
    byKey.set(key, HANDLERS[name].answers ? [fn] : [...(byKey.get(key) || []), fn]);
  }

  async #handle(name: string, args: Record<string, unknown>): Promise<unknown> {
    const def = HANDLERS[name];
    const fns = this.#handlers.get(name)?.get(handlerKey(def, args)) || [];
    if (name === "panel_tool") {
      try {
        if (!fns.length) throw new Error(`${String(args.tool)}: the panel answers no such tool`);
        return toolResult(await fns[0](...handlerArgs(def, args)));
      } catch (e) {
        return { content: [{ type: "text", text: String((e as Error)?.message || e) }], isError: true };
      }
    }
    if (def.answers) return fns.length ? await fns[fns.length - 1](...handlerArgs(def, args)) : null; // (the last)
    for (const fn of fns) await fn(...handlerArgs(def, args));
    return null;
  }
}
