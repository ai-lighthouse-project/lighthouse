// The panel's `galaxia` object (frontend/packages/kit/src/galaxia.js, served to every panel at /_galaxia/galaxia.js),
// generated from the interface's definition (galaxia/platform/protocols/definition.json) by
// frontend/packages/kit/scripts/gen-kit.mjs: `pnpm gen:kit` writes it again, and `pnpm check:kit` fails when it is
// stale. Not edited by hand.
//
// The calls are the backend's `galaxia.at(instance)`'s, with the same names -- camelCase where the definition has
// snake_case -- bound to the instance the panel shows; `ui` is the panel's alone. A call's required parameters are its
// arguments, in order; its optional ones an object after them, by name. A call answered by a stream returns a
// GalaxiaStream: `for await` its items, or `.on(fn)` (a function as its last argument is the same), and `.close()`.

/** Protocol 1.30: within a major version only additions. */
export type GalaxiaProtocol = "1.30";
export type JSONObject = Record<string, unknown>;

/** A call's answer that comes as a stream of items, until either side ends it. */
export interface GalaxiaStream<T> extends AsyncIterable<T> {
  /** Each item, as it comes, given to `fn` too. */
  on(fn: (item: T) => void): GalaxiaStream<T>;
  /** Ended from the panel's side. */
  close(): void;
  /** Settled once it has ended, either side ending it; with why the page ended it, if it failed. */
  readonly done: Promise<Error | null>;
}

/** The instance a panel shows, which its calls are bound to. */
export interface GalaxiaInstance {
  app: string;
  label: string;
  group: string;
  id: string;
  title: string;
  folder: string | null;
}

/** A call's failure: its `kind` ("refused", "busy", "not_found", "invalid", "gone", or another), and, a request's, its HTTP status. */
export interface GalaxiaError extends Error {
  kind: string;
  status?: number;
}

/** galaxia.request's options: its method (POST with a body, else GET), its query, and whether it outlives the page (a last save as the panel goes). */
export interface GalaxiaRequestOptions {
  method?: string;
  query?: Record<string, string | number | boolean | null | undefined>;
  keepalive?: boolean;
  headers?: Record<string, string>;
}

/** One frame of a backend's Response.stream: its head (JSON) and its data (bytes, or none). */
export interface GalaxiaFrame {
  head: JSONObject;
  data: Uint8Array | null;
}

/** An event as the group's log has it (events.read, events.subscribe, events.on). */
export interface GalaxiaEvent {
  row_id: number;
  type: string;
  payload: JSONObject;
  text?: string | null;
  at?: number;
  properties?: JSONObject;
  [more: string]: unknown;
}

/** What galaxia.events.on returns: its place (the last row given), and close() to stop. */
export interface GalaxiaFollower {
  readonly position: number;
  close(): void;
}

/** A rect in the panel's own coordinates (CSS pixels from its frame's top left). */
export interface GalaxiaRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** galaxia.ui.popup's options: what it hangs from (the whole panel, none given), the side it goes ("below" unless there is more room above, or "above"), its width and height (a number, or [least, most]: its height as tall as its page within them), and what closes it besides Esc and a press away ("hover": the pointer off it and its anchor a moment). */
export interface GalaxiaPopupOptions {
  anchor?: GalaxiaRect;
  place?: "below" | "above";
  width?: number | [number, number];
  height?: number | [number, number];
  close?: "press" | "hover";
}

/** Where a popup is placed: the side of its anchor, its size. */
export interface GalaxiaPopupPlace {
  side: "above" | "below";
  w: number;
  h: number;
}

/** A popup the panel opened (galaxia.ui.popup). Why it closed: "esc", "away" (a press away), "hover" (the pointer off it), "closed" (either side, or another popup opened), "gone" (its panel minimized or closed, its page gone). */
export interface GalaxiaPopup {
  readonly name: string;
  readonly side: "above" | "below";
  readonly closed: boolean;
  /** Settled once it has closed, with why. */
  readonly done: Promise<string>;
  /** A message to the popup's page (its galaxia.popup.onMessage), over their port: the page carries nothing. */
  post(message: unknown): void;
  /** Each message from the popup's page; those before the first fn, held for it. */
  onMessage(fn: (message: unknown) => void): GalaxiaPopup;
  onPlace(fn: (place: GalaxiaPopupPlace) => void): GalaxiaPopup;
  onClose(fn: (why: string) => void): GalaxiaPopup;
  close(): void;
}

/** In a popup's own page: its name, and the panel that opened it, at the other end of their port. */
export interface GalaxiaPopupSelf {
  readonly name: string;
  /** A message to the panel that opened it (its handle's onMessage). */
  post(message: unknown): void;
  /** Each message from that panel; those before the first fn, held for it. */
  onMessage(fn: (message: unknown) => void): GalaxiaPopupSelf;
  /** It closes itself. */
  close(): void;
}

/** The panel's `galaxia` object: `await Galaxia.connect()`. */
export interface Galaxia {
  readonly protocol: GalaxiaProtocol;
  readonly instance: GalaxiaInstance;
  /** The platform's own origin, as the panel's connection's hello says it: where what the page shows is served (an actor's avatar, /avatars/<name>.svg; an app's mark, /apps/mark/<app>.svg). */
  readonly origin: string;
  /** Its backend's /api/<path> for this instance: its JSON answer (null for none). `body` is sent as JSON (POST, unless `method` says) -- a Blob, ArrayBuffer or typed array as it is, for a raw route; a non-2xx answer rejects with a GalaxiaError: the backend's {"error": kind, "message"}. 1.2 */
  request<T = unknown>(path: string, body?: unknown, options?: GalaxiaRequestOptions): Promise<T>;
  /** Its backend's Response.stream: each frame {head, data} as it comes, over the panel's own connection (where it carries it: requests.stream), else an HTTP request of its own. 1.2 */
  stream(path: string, query?: Record<string, string | number | boolean>): GalaxiaStream<GalaxiaFrame>;
  /** The URL of its backend's /api/<path> for this instance, as galaxia.request asks it: for what the page loads by itself (an <img src>, a link to download, a video), which names no panel. 1.2 */
  url(path: string, query?: Record<string, string | number | boolean | null | undefined>): string;
  /** Whether this platform serves the call `name` here: named as this object has it ("agents.interrupt", "ui.nativePlace") or as the definition does ("ui.native_place"). 1.2 */
  has(name: string): boolean;
  /** In a popup's own page (galaxia.ui.popup), what it is and the panel that opened it, at the other end of their port; null in a panel. 1.3 */
  readonly popup: GalaxiaPopupSelf | null;
  readonly agents: {
    /** the channels of the agents attached to the instance */
    attached(): Promise<unknown[]>;
    /** the agents, as the platform lists them: {channel, name, avatar, folder, status} -- (1.25) agent, the same id as channel -- and (1.2) hue (its avatar's), said (the first line of its latest message from the user), last (when it last did something), harness, role ("coordinator" for a group's coordinator agent); (1.18) own (whether the app made it for the instance: one of its [[agents]], or one agents.start started attached); all: the group's */
    list(options?: { all?: boolean }): Promise<unknown[]>;
    /** the harnesses an agent can be started on here (agents.start's `harness`), the default first: [{name, label}]. 1.2 */
    harnesses(): Promise<unknown[]>;
    /** an agent attached to the instance */
    attach(agent: string): Promise<void>;
    detach(agent: string): Promise<void>;
    /** {status, turn_over, asking, failing, stopped, name}: what it is doing */
    state(agent: string): Promise<JSONObject>;
    /** each agent's state as it changes: items {channel, state} -- (1.25) and agent, the same id as channel */
    states(options?: { all?: boolean }, each?: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    states(each: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** a message to it, as the user, as Chat sends one -> {channel} -- (1.25) and agent, the same id; an agent not attached: capability message_actors -- "gatherer" its group's coordinator agent, started if it has none (1.2); `kind` (1.11): one of the app's [[messages]] kinds, `fields` its data -- the message kept as the app's, not the user's (by_user as its manifest says), and drawn by its kind's shape; a kind it doesn't declare refused (capability `message_agents`) */
    send(agent: string, text: string, options?: { kind?: string; fields?: JSONObject }): Promise<JSONObject>;
    /** what it asks answered, as the user (capability `message_agents`) */
    answer(agent: string, call: string, choice: JSONObject): Promise<void>;
    /** its turn stopped (Esc) (capability `message_agents`) */
    interrupt(agent: string): Promise<void>;
    /** what it said and did after a row: {items: [{row_id, type, parts}]} (capability `transcript`) */
    transcript(agent: string, options?: { after?: number }): Promise<JSONObject>;
    /** a new agent of the group, its first message `text` as the user -> its channel; attached unless attach=False (capability message_actors); `kind` (1.16): one of the app's [[messages]] kinds, `fields` its data -- its first message kept as the app's, as agents.send's are (capability `message_agents`) */
    start(
      text: string,
      options?: {
        name?: string;
        harness?: string;
        model?: string;
        folder?: string;
        attach?: boolean;
        kind?: string;
        fields?: JSONObject;
      },
    ): Promise<string>;
    /** one of the instance's own agents (agents.list's `own`: one of its [[agents]], or one agents.start started attached) closed, as the list's × closes one: its process ended, a turn it is in cut off, its conversation kept -- one never messaged forgotten; any other agent refused. 1.19 (capability `message_agents`) */
    close(agent: string): Promise<void>;
    /** `text` in the context of the agent `agent`, or of each attached one: a context_stream from `source` (the app's label), at `timestamp` (now), its `id` one told again is stored once by. 1.2 */
    tell(
      text: string,
      options?: {
        agent?: string;
        /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
        source?: string;
        author?: string;
        timestamp?: number;
        id?: string;
      },
    ): Promise<void>;
  };
  readonly events: {
    /** its own types, the context types, and those its capability `reads` names; oldest first: each {row_id, type, payload, text, at, properties} -- (1.25) and agent, the agent it is of (its properties' channel), null for none */
    read(
      types: unknown[],
      options?: {
        after?: number;
        agent?: string;
        /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
        limit?: number;
      },
    ): Promise<unknown[]>;
    /** each as it is stored, as events.read has it (agent: 1.25); channel (1.2): those in that agent's channel alone */
    subscribe(
      types: unknown[],
      options?: {
        after?: number;
        agent?: string;
        /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
      },
      each?: (item: JSONObject) => void,
    ): GalaxiaStream<JSONObject>;
    subscribe(types: unknown[], each: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** its own types, or context_stream / environment_update for an agent to see (channel: that agent) -- the context types need capability `context` (1.2) */
    insert(
      events: unknown[],
      options?: { agent?: string; /** @deprecated the agent, as it was named before: use `agent` */ channel?: string },
    ): Promise<void>;
    /** fn(event) for each event of `types`, those after `after` first (0: every one), then each as it is stored -- subscribed again as the panel's connection opens again. 1.2 */
    on(
      types: string[],
      fn: (event: GalaxiaEvent) => void,
      options?: {
        agent?: string;
        /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
        after?: number;
      },
    ): GalaxiaFollower;
  };
  readonly tools: {
    call(tool: string, args: JSONObject): Promise<JSONObject>;
    /** The panel's handler `panel_tool`. */
    handle(
      tool: string,
      fn: (args: JSONObject, caller: JSONObject) => JSONObject | string | Promise<JSONObject | string>,
    ): void;
  };
  readonly notices: {
    /** -> its id (capability `notify`) */
    send(
      title: string,
      options?: { text?: string; key?: string; show?: unknown[]; where?: JSONObject },
    ): Promise<string>;
    /** by id, or every one of a key (capability `notify`) */
    clear(which: string): Promise<void>;
    /** The panel's handler `notice_opened`. */
    onOpen(fn: (where: JSONObject, id: string) => unknown): void;
  };
  readonly docs: {
    /** a folder's entries, each with its writers, the agents that changed it lately: {gatherer, channel, at, how} -- (1.25) and agent, the same id as channel (capability `docs`) */
    listing(dir: string, root: string, options?: { since?: number }): Promise<JSONObject>;
    /** (capability `docs`) */
    about(path: string, root: string): Promise<JSONObject>;
    /** (capability `docs`) */
    create(path: string, root: string, options?: { folder?: boolean }): Promise<JSONObject>;
    /** (capability `docs`) */
    files(dir: string, root: string): Promise<JSONObject>;
    /** the open file's stream: init, update, aware, left, state, failed (Yjs updates as bytes) (capability `docs`) */
    open(
      path: string,
      root: string,
      client: number,
      options?: { hold?: string },
      each?: (item: JSONObject) => void,
    ): GalaxiaStream<JSONObject>;
    open(path: string, root: string, client: number, each: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** (capability `docs`) */
    edit(path: string, root: string, update: Uint8Array): Promise<JSONObject>;
    /** (capability `docs`) */
    aware(path: string, root: string, update: Uint8Array): Promise<void>;
    /** (capability `docs`) */
    hold(path: string, root: string, how: string): Promise<JSONObject>;
    /** (capability `docs`) */
    state(path: string, root: string): Promise<JSONObject>;
    /** (capability `docs`) */
    view(
      path: string,
      root: string,
      options?: { agent?: string; /** @deprecated the agent, as it was named before: use `agent` */ channel?: string },
    ): Promise<string>;
    /** (capability `docs`) */
    put(path: string, root: string, seen: string, wanted: string, by: JSONObject, how: string): Promise<JSONObject>;
    /** (capability `docs`) */
    save(path: string, root: string): Promise<JSONObject>;
    /** (capability `docs`) */
    settle(
      path: string,
      root: string,
      conflict: string,
      take: string,
      options?: { text?: string; theirs?: string; mine?: string },
    ): Promise<JSONObject>;
    /** (capability `docs`) */
    clearZone(path: string, root: string): Promise<JSONObject>;
    /** (capability `docs`) */
    branches(root: string): Promise<unknown[]>;
    /** (capability `docs`) */
    approve(session: string, on: boolean): Promise<void>;
    /** (capability `docs`) */
    decide(session: string, path: string, take: string): Promise<void>;
    /** (capability `docs`) */
    changes(agent: string, path: string, since: number, options?: { cwd?: string }): Promise<JSONObject>;
    /** who changed what in the folders since then: {path: [{gatherer, channel, at, how}]} -- (1.25) each with agent, the same id as channel (capability `docs`) */
    writers(dirs: unknown[], since: number): Promise<JSONObject>;
  };
  readonly settings: {
    /** {name: value} of each of its manifest's [[settings]]: the user's, else its default. 1.2 */
    get(): Promise<JSONObject>;
    /** The panel's handler `settings_changed`: the user changed the app's settings on the Apps page: all of them now, as settings.get answers; told to its backend and to each of its open panels. 1.2 */
    onChange(fn: (settings: JSONObject) => unknown): void;
  };
  readonly ui: {
    /** the agent in focus, as it changes: {gatherer, channel} -- (1.25) and agent, the same id as channel -- or null */
    selection(each?: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** the group's agents as the platform's list shows them, as they change: {agents: [{channel, agent (1.25: the same id), name, avatar, status: [kind, words], harness, cwd, role, saved, asking, asked_of, ...}], harnesses: [{name, label}] (those a new agent can start on), start_cwd (where one starts), home_dir, cwd}. 1.2 (capability `actors`) */
    actors(each?: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** {mode, vars}, as it changes */
    theme(each?: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** an attached agent's message box focused */
    focus(agent: string): Promise<void>;
    /** an agent's Chat shown (capability `message_actors`) */
    show(agent: string): Promise<void>;
    /** what the backend's panels.tell sends */
    onMessage(each?: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** something asked of whichever app handles it */
    intent(kind: string, options?: { data?: JSONObject }): Promise<void>;
    /** any app's link opened */
    link(href: string): Promise<void>;
    /** a native page kept over the panel, in the desktop app: {target, x, y, w, h, covered} in the panel's own coordinates, `covered` while something of the panel's is over it; null: none. Refused outside the desktop app (capability `native_view`) */
    nativePlace(place: JSONObject): Promise<void>;
    /** (capability `native_view`) */
    nativeRelease(): Promise<void>;
    /** the still picture of the native page the panel placed, while something covers it, as the desktop app sends it: items {target, url} (url null: none, the page shown again). The panel draws it where the page is, under what covers it, then ui.native_drawn. 1.2 (capability `native_view`) */
    nativeStills(each?: (item: JSONObject) => void): GalaxiaStream<JSONObject>;
    /** the still picture of native page `target` drawn in the panel: the desktop app hides the page. 1.2 (capability `native_view`) */
    nativeDrawn(target: string): Promise<void>;
    spellingCheck(word: string): Promise<JSONObject>;
    spellingLearn(word: string): Promise<void>;
    /** the panel removed from view. An agent pane can pass the channel it shows to close that agent's session. */
    close(options?: {
      agent?: string;
      /** @deprecated the agent, as it was named before: use `agent` */ channel?: string;
    }): Promise<void>;
    /** the keyboard asked for: the page focuses the panel's frame (a frame's script can't take focus from the page in every browser: Firefox's). 1.1 */
    requestFocus(): Promise<void>;
    /** the panel's mode as it changes, what is now first: "whole", or "compact" -- minimized: its own small form shown, as tall as ui.compact_height asked (an app whose manifest's [panel] says compact), else its frame kept as it is but out of sight, the page's one-line bar in its place. 1.3 */
    mode(each?: (item: string) => void): GalaxiaStream<string>;
    /** the height, in CSS pixels, the panel's small form needs, as its content changes -> the height it is given: clamped by the page (28 to 240). 1.3 */
    compactHeight(px: number): Promise<number>;
    /** the panel whole ("whole") or minimized ("compact"), as its button would make it: with the panels beside it, where the layout lets it be (something whole left above or below) -> the mode it has now. 1.3 */
    setMode(mode: string): Promise<string>;
    /** One of the manifest's [panel] popups opened: the app's own page in a second frame, placed outside the panel above or below `anchor` (the panel's own coordinates; the whole panel, none given) where there is room, its width and height within the ranges given -- closed on Esc, on a press away from it and its anchor, or (close "hover") once the pointer has left both a moment. Its handle talks to it over a port of their own. 1.3 */
    popup(name: string, options?: GalaxiaPopupOptions): Promise<GalaxiaPopup>;
    /** a drag out of the panel, from a press at (x, y) in the panel's own coordinates (made while it is held: on its pointerdown or a pointermove after it): `item` what is dragged, {kind, label?, ...} -- "actor" {channel, group?} (1.25: agent for channel, or both, alike; handed on with both), "file" {path}, "link" {href}, "text" {text}, or one of the app's own, "<app>.<what>" -- the page drawing its label under the pointer until the press ends. Answered as it ends: {dropped: true, on: "page" or the app's name it was dropped on}, or {dropped: false}. 1.4 */
    drag(item: JSONObject, x: number, y: number): Promise<JSONObject>;
    /** The panel's handler `drop`: something dragged onto the panel and let go there, at (x, y) in its own coordinates: `item` as ui.drag says it -- another app's panel's, or the page's own (an agent dragged from the list) -> whether it took it. A panel that registers none is no place to drop. 1.4 */
    onDrop(fn: (item: JSONObject, x: number, y: number) => boolean | string | Promise<boolean | string>): void;
    /** A press the panel's own handlers drag (a bar, a row picked up), followed from `ev` -- its pointerdown, or a pointermove while it is held: its pointer kept on `el`, each move with the button held told to `move`, and `end` told once, however the press ends -- its release (`up`, the pointerup) or not (null: cancelled, the capture lost, the frame's window losing the keys, a move with no button held, or let go where the frame never hears it, over a native page of the desktop app). -> a way to end it now (end told null). 1.4 */
    followPress(
      el: Element,
      ev: PointerEvent,
      on: { move?: (ev: PointerEvent) => void; end: (up: PointerEvent | null) => void },
    ): () => void;
  };
  readonly instances: {
    /** the instance ended by its own app (a shell that exited): closed as the user closes one -- its agents detached, its `close` handler told, out of its task. 1.3 */
    close(): Promise<void>;
    /** (Files) the machines the Files instance can show, this Lighthouse's own (`local`) first: [{name, label, state, why, current, view?}] -- `state` "reachable" or "unreachable" (`why`: in words), `current` the one it shows now, listed even where it is gone, with `view`, the placement it shows (`<machine>@<moves>`): what instances.move's `view` and the panel's requests (`files_view`) are checked against. Any other app refused. 1.23 (capability `docs`) */
    machines(): Promise<unknown[]>;
    /** (Files) the Files instance shown on machine `machine` from now on (one instances.machines offers, reachable), at `folder` there (none: the home folder there) -> the instance, as instances.list has it. `view`: the placement the panel shows (instances.machines' `view`): refused if it has moved since. Nothing is copied, and nothing falls back to another machine: a folder not found there, the machine not reached, or the instance closed or moved meanwhile refuses it with the instance unchanged. Moves and closes of one instance run in turn. Its agents stay attached. Any other app refused, and an instance another Lighthouse instance opened. 1.23 (capability `docs`) */
    move(machine: string, options?: { folder?: string; view?: string }): Promise<JSONObject>;
    /** what the instance shows now, said by its own app as it changes (a Browser's page): its title -- one line, 120 characters at most; "": none, its app's label shown -- which names it in the Dock's menu and the list, under the user's name for it where they gave one; and `detail`, a line more that says which it is (a Browser's page's address), shown under its title in the Dock's menu in place of its folder -- none, or "": its folder there, as before. Kept while the instance runs, not recorded: the title its `open` handler gave is the one it has again as it opens, until said again. An instance another Lighthouse instance opened is said by that one. 1.29 */
    retitle(title: string, options?: { detail?: string }): Promise<void>;
  };
  readonly badges: {
    /** one of the manifest's [[badges]] set on an agent -- on an agent attached to the instance, or, the app asking `actors`, any agent of the instance's group: `value` the few characters it shows (16 at most; none, or "": the badge taken off), `tip` what a pointer on it reads. Drawn where the agent's row is; kept until set again or taken off, or the instance closes. 1.4 */
    set(badge: string, agent: string, options?: { value?: string; tip?: string }): Promise<void>;
  };
  readonly status: {
    /** one of the manifest's [[status]] items set in the top bar: `text` what it shows (40 characters at most; none, or "": hidden), `tip` what a pointer on it reads. The app's own, not an instance's; kept until set again, or the app is uninstalled. 1.4 */
    set(item: string, options?: { text?: string; tip?: string }): Promise<void>;
  };
  readonly machines: {
    /** the machines the home reaches, the home itself (`local`) first: [{name, reach, home, state, since}] -- `reach` the command that gives a pipe to it, `home` its Lighthouse folder there, `state` "reachable" or "unreachable" (`since`: when it was lost, or null). 1.6 (capability `machines`) */
    list(): Promise<unknown[]>;
    /** a machine added to the home's list, or changed: `reach` the command that gives a pipe to it (["ssh", "vm", "python3", "-"]), `home` its Lighthouse folder there (none: ~/.galaxia-node) -> it, as machines.list says it. A link to it is kept up from then on, its supervisor started there through it. 1.6 (capability `machines`) */
    add(name: string, reach: unknown[], options?: { home?: string }): Promise<JSONObject>;
    /** a machine taken off the home's list: its link closed (what runs there runs on). 1.6 (capability `machines`) */
    remove(name: string): Promise<void>;
    /** a port of a machine (none named: the one the instance runs on) reachable from the home -> {machine, port, address}: `address` ("127.0.0.1:<p>") where the home reaches it -- the port itself on the home's own machine, else a forward of it. 1.6 (capability `machines`) */
    port(port: number, options?: { machine?: string }): Promise<JSONObject>;
  };
  readonly intents: {
    /** The panel's handler `intent`. */
    on(kind: string, fn: (data: JSONObject) => unknown): void;
  };
  readonly links: {
    /** The panel's handler `link`. */
    onOpen(fn: (form: string, values: JSONObject, part?: string) => unknown): void;
  };
}

/** `window.Galaxia`, which /_galaxia/galaxia.js sets -- and `window.Lighthouse`, the same, by its name since the
 * rename to Lighthouse. */
export interface GalaxiaGlobal {
  /** The panel connected to the page around it: its object, bound to the instance it shows. */
  connect(): Promise<Galaxia>;
}

/** The same, by their names since the rename to Lighthouse. */
export type Lighthouse = Galaxia;
export type LighthouseGlobal = GalaxiaGlobal;
