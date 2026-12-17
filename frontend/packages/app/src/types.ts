// The `lighthouse` object as an app's backend has it: the definition's calls (calls.gen.ts) and what the SDK adds -- each
// handler's registration, `agents.tell`, `events.on` -- as lighthouse_app's Lighthouse and Here are.
import type { LighthouseStream } from "@lighthouse/protocol";
import type { Caller, Instance, Link, Request, Response, ToolAnswer } from "./answers.ts";
import type { LighthouseCalls, HereAgents, HereCalls, HereEvents, JSONObject } from "./calls.gen.ts";

/** What a handler may return: its value, or a promise of it. */
export type Maybe<T> = T | Promise<T>;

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

/** What `events.on` returns: its place (the last row given), and close() to stop. */
export interface Following {
  readonly position: number;
  close(): void;
}

/** `agents.tell`'s options: the agent (none: each attached one), the stream it is from (the app's label), who said it,
 * when (now), and its id (one told again is stored once). */
export interface TellOptions {
  agent?: string;
  /** @deprecated the agent, as it was named before: use `agent` */
  channel?: string;
  source?: string;
  author?: string;
  timestamp?: number;
  id?: string;
}

/** (1.19) What `here.agents.job` is given: agents.start's options, and the most seconds it may take (none: no limit). */
export interface JobOptions {
  name?: string;
  harness?: string;
  model?: string;
  folder?: string;
  kind?: string;
  fields?: JSONObject;
  timeout?: number;
}

/** (1.19) How a job ended (`here.agents.job`): its agent (`channel` too, as it was named before); "done" (its turn over, or cut off), "timeout" (at
 * work after `timeout` seconds: closed all the same), "failed" (it could not start, or its process went: closed),
 * "gone" (closed meanwhile, by the user or with its instance: not closed again); its last status (agents.state's). */
export interface JobEnded {
  agent: string;
  channel: string;
  ended: "done" | "timeout" | "failed" | "gone";
  status: string;
}

/** The object bound to one instance (`lighthouse.at(instance)`): every call of the instance's, and the SDK's own. */
export interface Here extends Omit<HereCalls, "agents" | "events"> {
  readonly instance: Instance;
  readonly lighthouse: Lighthouse;
  readonly agents: HereAgents & {
    /** `text` in the context of the agent `channel` -- one attached -- or of every one attached: a context_stream from
     * the stream `source` (the app's label), by `author`, at `timestamp` (now). Capability `context`. */
    tell(text: string, options?: TellOptions): Promise<void>;
    /** (1.19) A job on a new agent of the instance's own: started with `text`, waited for until its turn is over,
     * then closed -> how it ended. What it did comes back as the app's tools it called; its conversation stays,
     * closed, in the list. Capability `message_agents`. */
    job(text: string, options?: JobOptions): Promise<JobEnded>;
  };
  readonly events: HereEvents & {
    /** fn(here, event) for each event of the instance's `types`: those after row `after` first (0: every one so far),
     * then each as it is stored, in order -- its place kept, subscribed again after its stream ends, until close() or
     * the instance closes. */
    on(
      types: string[],
      fn: (here: Here, event: LighthouseEvent) => Maybe<unknown>,
      options?: {
        agent?: string;
        /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
        after?: number;
      },
    ): Following;
  };
}

/** A route's path's values: "notes/<n>" gives {n}, "files/<path...>" {path}. */
export type RouteValues<P extends string> = P extends `${string}<${infer N}...>${infer R}`
  ? { [K in N]: string } & RouteValues<R>
  : P extends `${string}<${infer N}>${infer R}`
    ? { [K in N]: string } & RouteValues<R>
    : Record<never, string>;

/** A route's function: fn(here, data, values, request) -> JSON, or a Response. `data`: a GET's query, else its JSON body
 * (`raw`: its bytes). Throwing Invalid answers 400, Refused 403, NotFound 404, Busy 409, another LighthouseError 500. */
export type Route<P extends string, D> = (
  here: Here,
  data: D,
  values: RouteValues<P>,
  request: Request,
) => Maybe<unknown>;

/** The handlers an app registers, and the calls of its own, on the unbound object. */
export interface LighthouseOwn {
  readonly tools: {
    /** fn(here, args, caller) answers the app's tool `name`: a ToolResult, text, JSON (nothing: "done"). caller.agent:
     * the agent's (null: the user's, from its panel -- caller.panel says which). */
    handle<F extends (here: Here, args: JSONObject, caller: Caller) => Maybe<ToolAnswer>>(name: string, fn: F): F;
  };
  readonly agents: {
    /** fn(here, channel): an agent attached to an instance -- tell it what it needs to know now. */
    onAttached<F extends (here: Here, channel: string) => Maybe<unknown>>(fn: F): F;
    onDetached<F extends (here: Here, channel: string) => Maybe<unknown>>(fn: F): F;
  };
  readonly instances: LighthouseCalls["instances"] & {
    /** fn(here, args): a new instance -> {title?, data?}, what the app sets of it (nothing: nothing). */
    onOpen<F extends (here: Here, args: JSONObject) => Maybe<{ title?: string; data?: JSONObject } | null | void>>(
      fn: F,
    ): F;
    /** fn(here): the instance closed, by the user or its group gone. */
    onClose<F extends (here: Here) => Maybe<unknown>>(fn: F): F;
    /** fn(here): its task closed -- the instance kept, nothing to run for it until it is used again. */
    onSleep<F extends (here: Here) => Maybe<unknown>>(fn: F): F;
    /** fn(here, was, title): the group `was` merged into the instance's. */
    onFolded<F extends (here: Here, was: string, title: string) => Maybe<unknown>>(fn: F): F;
    /** (1.8) the user asked to see the app -- a connected one with a window of its own: brought forward, at `link` */
    onShow<F extends (here: Here, link: string) => Maybe<unknown>>(fn: F): F;
  };
  readonly requests: {
    /** Its panel's GET of `path` ("notes/<n>": a segment; "files/<path...>": the rest): fn(here, query, values, request). */
    get<P extends string>(path: P, fn: Route<P, Record<string, string>>): Route<P, Record<string, string>>;
    /** Its panel's POST of `path`: fn(here, body, values, request), its JSON body parsed (`raw`: its bytes). */
    post<P extends string, D = JSONObject>(path: P, fn: Route<P, D>, options?: { raw?: boolean }): Route<P, D>;
    /** Its panel's `method` request of `path`. One function a method and path. */
    route<P extends string, D = JSONObject>(
      method: string,
      path: P,
      fn: Route<P, D>,
      options?: { raw?: boolean },
    ): Route<P, D>;
    /** fn(here or null, request) for what no route takes -> a Response, text, bytes, JSON (nothing: 404). */
    handle<F extends (here: Here | null, request: Request) => Maybe<unknown>>(fn: F): F;
  };
  readonly panels: {
    /** fn(here, panel): a panel of the instance connected -- its id, which its requests and tool calls carry. */
    onOpen<F extends (here: Here, panel: string) => Maybe<unknown>>(fn: F): F;
    /** fn(here, panel): that panel gone -- closed, reloaded, its page left. */
    onClose<F extends (here: Here, panel: string) => Maybe<unknown>>(fn: F): F;
  };
  readonly settings: LighthouseCalls["settings"] & {
    /** fn(settings): the user changed the app's settings -- all of them now, {name: value}. */
    onChange<F extends (settings: JSONObject) => Maybe<unknown>>(fn: F): F;
  };
  readonly events: {
    /** fn(here, event) for each event of `types` in each open instance of the app, each instance's followed from when
     * the app learns of it until it closes, its place kept. */
    on(
      types: string[],
      fn: (here: Here, event: LighthouseEvent) => Maybe<unknown>,
      options?: {
        agent?: string;
        /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
        after?: number;
      },
    ): Following;
  };
  readonly schedules: {
    /** fn(due) runs the manifest's [[schedules]] `name`, due at `due` (epoch seconds): seconds until a retry, or
     * nothing when done. */
    on<F extends (due: number) => Maybe<number | null | void>>(name: string, fn: F): F;
  };
  readonly commands: {
    /** (1.4) fn(target) runs the manifest's [[commands]] `name`, picked by the user -- in the command palette, at a
     * menu its [[menus]] offer it in, or on its [[status]] item -- `target` what it was picked on and nothing else
     * ({point, ...}: the interface's README, "Contributions"). What it answers is the app's own; a LighthouseError's words
     * are shown to the user. */
    handle<F extends (target: JSONObject) => Maybe<unknown>>(name: string, fn: F): F;
  };
  readonly edits: {
    /** fn(here, path, caller): an attached agent about to change `path` with its own tools -- why it must not
     * (capability edit_guard), or nothing. */
    guard<F extends (here: Here, path: string, caller: Caller) => Maybe<string | null | void>>(fn: F): F;
  };
  readonly native: {
    /** fn(link): the desktop app connected (capability native_view) -> what takes each message from it (null: the link
     * ended), or nothing to decline it. */
    onLink<F extends (link: Link) => Maybe<((text: string | null) => Maybe<unknown>) | null | void>>(fn: F): F;
  };
}

/** The `lighthouse` object an app's backend is given (connect()'s, or FakeLighthouse's). */
export interface Lighthouse extends Omit<LighthouseCalls, keyof LighthouseOwn>, LighthouseOwn {
  /** Its name, and its label (its manifest's). */
  readonly app: string;
  readonly label: string;
  /** The protocol the platform speaks. */
  readonly protocol: string;
  /** The object bound to `instance`: one of instances.list()'s (or its id: then a promise of it, looked up there). */
  at(instance: Instance | JSONObject): Here;
  at(instance: string): Promise<Here>;
  /** Whether the platform serves `call` here (its hello's list): "agents.interrupt", or as the panel names it. */
  has(call: string): boolean;
  /** fn(instance): an instance of an app its manifest `replaces` (that app gone) -> how much it wants it (0: not at
   * all; none registered: 1). */
  takesOver<F extends (instance: Instance) => Maybe<number>>(fn: F): F;
  /** Its handlers served -- a call that came before now waiting for it, answered first -- until the platform closes the
   * connection: then it resolves, and what follows it is the program's cleanup. */
  run(): Promise<void>;
  /** (step 28) Whether it is connected to Lighthouse now: an app Lighthouse did not start may not be, and connects again. */
  readonly connected: boolean;
  /** (step 28) An app Lighthouse did not start: its connection closed and not made again, so run() returns. */
  close(): void;
}

export type { LighthouseStream, JSONObject, Response };
