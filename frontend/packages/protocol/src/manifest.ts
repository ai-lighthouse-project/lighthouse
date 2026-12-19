// An app's manifest: its `app.toml`, read and checked (DESIGN.md, "Apps: the platform"), as plain data: what an app,
// the platform and the panel kit read alike -- lighthouse_interface's manifest.py, in TypeScript, rule by rule (the
// interface's README, "The manifest"); the interface's vectors (manifest.json) pin both (manifest.test.ts).
//
//   parseManifest(data, folder, options)   the manifest the TOML's `data` says (manifest-parse.ts): with `folder`, the
//                                          files it names read there through `options.files`; `@lighthouse/protocol/
//                                          node`'s loadManifest(folder) reads its app.toml and the disk
//   Manifest                  what the manifest says: name, label, version, instances, access, on_task, backend, panel
//                             (its entry; and, 1.3, whether it has a small form of its own, `compact`, and its
//                             `popups`), tools, events, the intents it handles, the links to it it opens (links.ts),
//                             its schedules (schedules.ts), its settings (Setting), its capabilities, what agents are told
//                             of it
//   toDict(m)                 the manifest as JSON, as the host answers it (/api/apps), its keys in the Python's order
//   settingValue(s, v)        `v` as setting `s` takes it (a path's "~" left as it is); throws: not one it takes
//   toolName(app, tool)       a tool's name as agents see it: <app>_<tool>
//   splitToolName(name, apps) the reverse, given the apps there are
//   tooNew(manifest)          why a platform speaking this protocol can't run it (its `lighthouse` asks a newer one), or null
//   checkedOf(manifest)       as the capability check reads one (capabilities.ts: check, installRefusal, mayRead,
//                             mayInsert -- Manifest.may_read and may_insert are those)
//
// (1.4) What it adds to the shared screen without a panel -- its CONTRIBUTIONS (contributions.ts; README.md,
// "Contributions"): its [[commands]] (Command: run by its backend's `command` handler), [[menus]] (Menu: a command
// offered at one of Lighthouse's contribution points, where its `when` holds), [[badges]] (Badge: a mark on actors' rows,
// badges.set) and [[status]] (StatusItem: an item of the top bar, status.set); and where its panel draws (`slot`:
// SLOTS, the screen's own places a first party app's alone).
//
// An app's events are ag's, said here as plain data: each [[events]] table an EventDef of PropertyDefs, with the names
// and flags of ag's EventType and Property. (1.5) Its context source ([context_source], ContextSourceDef) is run by the
// agent layer; [[pollers]] (PollerDef), ag's pollers before it, are still read, so a 1.x manifest stays valid, and run
// by nothing.
//
// A manifest that says something the host doesn't know is refused, not read past: a capability the host can't show the
// user before it is granted, or a key in the wrong place, is a ManifestError naming where it is. Its format is data,
// read here: data/manifest.schema.json (its keys at each place, its enums and patterns: what this module's tables are
// made of) and data/capabilities.json (CAPABILITIES), as interface.gen.ts has them; what no schema says is checked too.
//
// Fields are named as the Python's dataclasses name them (and the JSON its to_dict writes): `on_task`, `input_schema`,
// `handled_by`. A method of the Python's is a function here, its object first: m.panel_path() is panelPath(m).
import { LIMITS, type CheckedManifest } from "./capabilities.ts";
export { CAPABILITY_NAMES, NAME_NOW } from "./capabilities.ts";
import { PROTOCOL } from "./definition.ts";
import { CAPABILITIES_DATA, MANIFEST_SCHEMA } from "./interface.gen.ts";
import { linksTold, matchLink, type Link } from "./links.ts";
import { cpLength, join, pyInt, pyRe, pyRepr, pyStrip, pyType } from "./py.ts";
import { scheduleToDict, type Schedule } from "./schedules.ts";

export const FILE = "app.toml";
/** app.toml's format, as JSON Schema (data/manifest.schema.json): the tables below are read from it. */
export const SCHEMA = MANIFEST_SCHEMA;
const TOP = SCHEMA.properties,
  DEFS = SCHEMA.$defs;
/** The keys a table of the schema takes, in its order. */
export const keysOf = (table: { readonly properties: object }): readonly string[] => Object.keys(table.properties);

/** An app's name: what its tools and event types start with, its panel's origin (<name>.localhost) and its folder. */
export const NAME = /* @__PURE__ */ pyRe(DEFS.app_name.pattern);
/** A tool's own name, and the part of an event type's name after "<app>.". */
export const PART = /* @__PURE__ */ pyRe(DEFS.part.pattern);
/** The longest a tool's name may be as agents see it (<app>_<tool>): the Messages API's and MCP clients' limit. */
export const TOOL_NAME_MAX = 64;
/** A property's name, as ag's (lighthouse.agents.context.interface.event.PROPERTY_NAME). */
export const PROPERTY_NAME = /* @__PURE__ */ pyRe(DEFS.property_name.pattern);
/** The protocol version a manifest's `lighthouse` names: "<major>.<minor>". */
export const LIGHTHOUSE_VERSION = /* @__PURE__ */ pyRe("^(\\d+)\\.(\\d+)$");
/** The argument the host adds to every tool: which instance, for an agent attached to more than one of the app's. */
export const INSTANCE_ARG = "instance";

/** How many instances of an app there are: one per gatherer, one per folder, one per git checkout, one per git
 * repository (its worktrees share it), or any number. */
export const INSTANCES: readonly string[] = TOP.instances.enum;
/** Who may use an app's instances (lighthouse/platform/src/relationships/access/access.ts, checked at every call): the
 * agents in the same task as the instance ("task"), or every agent of the instance's group ("group"). A coordinator
 * agent may use every instance of the groups it is over, either way. A "task" app's instructions go in the agent's own
 * instructions when it starts able to use one (the harness's `instruction_args`); a "group" app's in its MCP server's,
 * for every agent. */
export const ACCESS: readonly string[] = TOP.access.enum;
/** The older key `offer`, read as `access`: "always" -> "group", "attached" -> "task". */
export const OFFERS: Readonly<Record<string, string>> = { always: "group", attached: "task" };
/** What the platform does with an app the user adds to an actor or a task ("+" on its row, an app's row dragged onto
 * it, a link opened for an actor): "join", the app put in the task, its agents attached (a "task" app's default);
 * "folder", the app opened at the actor's directory and shown with the task, not put in it (none attached); "no", it
 * isn't added at all (a "group" app's default). A "group" app is in no task, so never "join". The user may choose
 * otherwise, app by app, on the Apps page (application_layer/server/app_policy.py). */
export const ON_TASK: readonly string[] = TOP.on_task.enum;
/** Names no app may take: the tools agents are given for the apps themselves are named <name>_<what> (`apps_list`,
 * `platform_ls`: lighthouse/platform/src/agents/told.ts's AG_TOOLS), as an app's are <app>_<tool>. */
export const RESERVED: readonly string[] = TOP.name.not.enum;
/** Who answers a tool's calls: the app's backend, or its open panel (the call waits for one to be open). */
export const HANDLED_BY: readonly string[] = DEFS.tool.properties.handled_by.enum;
/** (1.13) What the platform answers a call of a tool with no response, where its manifest gives no `reply`. */
export const DEFAULT_REPLY: string = DEFS.tool.properties.reply.default;
/** (1.13) The access of an app for every agent: its tools offered to, and its instructions told to, every agent -- an
 * app that comes with Lighthouse's alone (capabilities.ts's installRefusal). */
export const ALL = "all";
/** The accesses whose app is in no task: every agent of a group may use it ("group"), or every agent ("all"). */
export const NO_TASK: readonly string[] = ["group", ALL];
/** The properties the host puts on every app event itself, which an app's event type does not declare: the app's
 * name, the instance's id, and the agent's channel -- identifying, as on every type of ag's that carries it.
 * [name, required, identifies] */
export const HOST_PROPERTIES = [
  ["app", true, false],
  ["instance", false, false],
  ["channel", false, true],
] as const;
/** (the schema's: an event's properties not these) */
export const HOST_PROPERTY_NAMES: readonly string[] = HOST_PROPERTIES.map((p) => p[0]);
// CONTEXT_TYPES, the event types any app may insert besides its own (those ag's policy already shows agents), and
// HOST_RECORDS, the records the host keeps of each app (an app reads its own; no app inserts them): capabilities.ts's.
/** A NOTIFICATION an app sends the user, as an agent's `asked` is: open until settled, as `ask_settled` settles that.
 *     app_notified        {id, key, title, text, show, where}: listed by the platform, and where it pops up too
 *                         (SHOWS: "ag", a pop-up in the platform; "system", the computer's notification; none: only
 *                         listed) and where in the app a click on it takes the user (`where`, the app's own JSON,
 *                         handed back to its panel); a newer one of the same `key` takes an open one's place
 *     app_notice_settled  {id or key, how}: it no longer asks for the user -- "cleared" by the app, "dismissed" by the
 *                         user -- every open one of that key, with a key
 * Its instance closed settles all of its. Whether the user has seen it is the reader's, as an agent's FINISHED is (the
 * platform's seen.py, the item "app:<instance id>"). */
export const NOTICE_TYPES = ["app_notified", "app_notice_settled"] as const;
export const SHOWS = ["ag", "system"] as const;
export const NOTICE_TITLE_CHARS = 120;
export const NOTICE_TEXT_CHARS = 400;
export const NOTICE_KEY_CHARS = 120;
/** The most JSON an app keeps with one for where a click takes the user. */
export const NOTICE_WHERE_BYTES = 4000;
/** The intents the host routes, and what each one carries. */
export const INTENTS: Readonly<Record<string, string>> = /* @__PURE__ */ Object.fromEntries(
  DEFS.handles.properties.intent.oneOf.map((o) => [o.const, o.description]),
);
/** What an app may ask of the host beyond its own events, tools and panel; each shown to the user before it is granted
 * (data/capabilities.json: its words for each; `chat`, the system tier's, a first party app's alone). */
export const CAPABILITIES: Readonly<Record<string, string>> = /* @__PURE__ */ Object.fromEntries(
  Object.entries(CAPABILITIES_DATA.capabilities).map(([k, c]) => [k, c.says]),
);

/** The system tier's capabilities after `chat` (step 5: the shell's apps'; `regroup`, step 35: tree.regroup alone, split
 * from `organize` for Chat's Details), each a flag of Capabilities, in its JSON whether asked or not. */
export const SYSTEM_TIER_LATER = [
  "home",
  "organize",
  "regroup",
  "layout",
  "config",
  "manage_apps",
  "notifications",
  "coordinate",
] as const;
/** (1.6) The capabilities after `context`, each a flag of Capabilities: in the manifest's JSON (`toDict`) only where
 * asked, so an app's JSON from before says what it said (manifest.py's NEWER_FLAGS). */
export const NEWER_FLAGS = ["processes", "machines", "agent_files"] as const;

/** The kinds of an app's [[settings]] (1.2): text, a path on this computer, on or off, one of its `choices`. */
export const SETTING_TYPES: readonly string[] = DEFS.setting.properties.type.enum;
/** A setting's `from_config`: the home's config.toml key whose value it takes the first time ("<section>.<key>"). */
export const CONFIG_KEY = /* @__PURE__ */ pyRe(DEFS.config_key.pattern);
/** (1.4) Where its panel draws (`[panel] slot`): a panel of a task ("panel"), or one of the screen's own places, each a
 * first party app's alone, one app each (SYSTEM_SLOTS, capabilities.ts's): the column at the left, over the whole
 * screen while it is open, the bottom right corner, a new tab's page, every agent's pane (Chat's: a panel a pane, bound
 * to no instance). */
export const SLOTS: readonly string[] = TOP.panel.properties.slot.enum;
/** (1.4) The name of one of Lighthouse's icons, as a contribution names it. */
export const ICON = /* @__PURE__ */ pyRe(DEFS.icon.pattern);
/** (1.4) The longest a badge's value, a status item's text, and either's tip may be, as badges.set and status.set take
 * them. */
export const BADGE_CHARS = LIMITS.badge;
export const STATUS_CHARS = LIMITS.status;
export const TIP_CHARS = LIMITS.tip;

/** A manifest that can't be used: what is wrong, and where (the file, then the key). */
export class ManifestError extends Error {
  override name = "ManifestError";
}

/** (1.11) A manifest whose `lighthouse` asks a newer protocol, refused as that before anything else of it is read
 * (parseManifest): its message `tooNew`'s words alone, which the user is shown -- not a reader's refusal of a key or a
 * value only the newer protocol knows. */
export class TooNewError extends ManifestError {
  override name = "TooNewError";
}

// ---------------------------------------------------------------- what it says

/** A property of an app's event type, as ag's Property says one: its name; whether every event of the type carries it
 * (`required`); whether it tells one event's thread from another's (`identifies`). */
export interface PropertyDef {
  readonly name: string;
  readonly required: boolean;
  readonly identifies: boolean;
}

/** One of the app's [[events]]: its type's name ("<app>.<what>") and its own properties, as ag's EventType says them.
 * The host's (HOST_PROPERTIES) are not among them: every app event carries those. */
export interface EventDef {
  readonly name: string;
  readonly properties: readonly PropertyDef[];
}

/** A tool agents call, as MCP describes one: its own `name` (agents see `<app>_<name>`), what it does, and the JSON
 * Schema of its arguments. `handled_by` the backend, or the open panel. (1.13) `respond` false: no app answers it --
 * the platform checks a call's arguments against its schema and answers `reply` itself. */
export interface Tool {
  readonly name: string;
  readonly description: string;
  readonly input_schema: Readonly<Record<string, unknown>>;
  readonly handled_by: string;
  readonly respond: boolean;
  readonly reply: string;
  /** (1.15) its number argument saying how many seconds it may wait (an app that comes with Lighthouse's alone) */
  readonly waits?: string;
}

/** The tool as an MCP server lists it (`tools/list`): its schema with the host's `instance` argument added, its
 * description saying whose it is (`label`). (Tool.mcp) */
export function toolMcp(
  t: Tool,
  app: string,
  label = "",
  exact = false,
  single = false,
): { name: string; inputSchema: object; description: string } {
  const props = (t.input_schema.properties as Record<string, unknown> | undefined) || {};
  const schema =
    t.respond === false || single // (one of an app for every agent, 1.14: one instance, nothing to choose)
      ? { ...t.input_schema } // (no instance answers a tool with no response)
      : {
          ...t.input_schema,
          properties: {
            ...props,
            [INSTANCE_ARG]: {
              type: "string",
              description: "Which one, if you are attached to more than one (its id); else leave out.",
            },
          },
        };
  return {
    name: exact ? t.name : toolName(app, t.name),
    inputSchema: schema,
    description: label ? `${label}: ${t.description}` : t.description,
  };
}

/** An intent the app takes (INTENTS), and for `open-file` the media types it shows (`image/*`; none: any). */
export interface Handles {
  readonly intent: string;
  readonly types: readonly string[];
}

/** Whether it takes `intent` (of a file of `mediaType`). (Handles.takes) */
export function takes(h: Handles, intent: string, mediaType: string | null = null): boolean {
  if (intent !== h.intent) return false;
  if (!h.types.length || mediaType === null) return !h.types.length;
  return h.types.some((t) => t === mediaType || (t.endsWith("/*") && mediaType.startsWith(t.slice(0, -1))));
}

/** One of the app's ag pollers, as protocol 1.0-1.4 declared them: read, so such a manifest stays valid, and run by
 * nothing since 1.5 -- a context source ([context_source], ContextSourceDef) takes their place. */
export interface PollerDef {
  readonly name: string;
  readonly cls: string;
  readonly file: string | null;
  readonly args: Readonly<Record<string, unknown>>;
}

/** Its entry as ag's catalog takes one: `file` made absolute in the app's folder. (PollerDef.catalog) */
export function pollerCatalog(p: PollerDef, folder: string | null): Record<string, unknown> {
  const entry: Record<string, unknown> = { class: p.cls, args: { ...p.args } };
  if (p.file) entry.file = folder ? join(folder, p.file) : p.file;
  return entry;
}

/** (1.5) Its context source, [context_source] (lighthouse_app.context_source; DESIGN.md "Steps 16-21", 3.6): run by the
 * agent layer, not the platform -- `entry` ("module:Class" in the app's folder), the types it puts in (`outputs`),
 * whether it is asked before calls (`before_call`), given the conversation's texts (`texts`: the `transcript`
 * capability), handed these types as they are stored (`watches`: each named by its `reads` capability), on in every
 * group unless turned off (`default`, first party only). Its JSON is itself (ContextSourceDef.to_dict). */
export interface ContextSourceDef {
  readonly entry: string;
  readonly outputs: readonly string[];
  readonly before_call: boolean;
  readonly texts: boolean;
  readonly watches: readonly string[];
  readonly default: string;
}

/** Where the app's backend runs: `command`, a process of its own speaking Lighthouse's app protocol over its stdin and
 * stdout (lighthouse_interface's protocol.py; `["python", "-m", "notepad.backend"]` for a program written with
 * lighthouse_app, "python" the app's own environment's, else Lighthouse's); or `python`, a "module:Class" (the server's
 * app_backend.App) in the host's process. Neither: an app whose tools its panel answers. */
export interface Backend {
  readonly python: string | null;
  readonly command: readonly string[];
}

/** What it asks (data/capabilities.json's, each a flag but `reads`: the event types it reads). `context` (1.2): its
 * events of the context types, what agents are told. `chat`: the system tier's (definition.json's
 * system_capabilities) -- an agent's pane, any agent of the home -- a first party app's alone; `home` (the whole home
 * read), `organize` (groups, folders, tasks, actors started, apps opened), `regroup` (step 35: actors and app windows
 * moved between groups, groups merged: tree.regroup alone), `layout` (what the page shows, seen and
 * changed), `config` (ag's settings and the page's look), `manage_apps` (the apps installed), `notifications` (the
 * platform's, said and settled): the system tier's too (SYSTEM_TIER_LATER); `contributions`, the system tier's:
 * drawing other apps' contributions at its places, and running a command the user picks there. */
export type Capabilities = {
  readonly native_view: boolean;
  readonly reads: readonly string[];
  /** (1.32) the other apps of its group it uses as itself, by name (apps.use, apps.call) */
  readonly uses: readonly string[];
  readonly files: boolean;
  readonly commands: boolean;
  readonly message_agents: boolean;
  readonly transcript: boolean;
  readonly edit_guard: boolean;
  readonly docs: boolean;
  readonly actors: boolean;
  readonly notify: boolean;
  readonly message_actors: boolean;
  readonly context: boolean;
  /** (1.6) processes of its own under its machine's supervisor */
  readonly processes: boolean;
  /** (1.6) the machines the home reaches: added, removed, their ports */
  readonly machines: boolean;
  /** (1.6) its agents' files, through each one's executor */
  readonly agent_files: boolean;
  readonly chat: boolean;
  readonly home: boolean;
  readonly organize: boolean;
  readonly regroup: boolean;
  readonly layout: boolean;
  readonly config: boolean;
  readonly manage_apps: boolean;
  readonly notifications: boolean;
  /** (1.14) agents' own tools answered for them: each for the agent whose call it answers, while it does */
  readonly coordinate: boolean;
  readonly contributions: boolean;
};
/** Its flags, in the order the user is shown them (after native_view, reads and files) and its JSON has them. */
const FLAGS = [
  "commands",
  "message_agents",
  "transcript",
  "edit_guard",
  "docs",
  "actors",
  "notify",
  "message_actors",
  "context",
  ...NEWER_FLAGS,
  "chat",
  ...SYSTEM_TIER_LATER,
  "contributions",
] as const;

/** What it asks for, as the user is shown it before granting it. (Capabilities.asked) */
export function capabilitiesAsked(c: Capabilities): string[] {
  const said: string[] = [];
  if (c.native_view) said.push(CAPABILITIES.native_view);
  if (c.reads.length) said.push(`reading these events of the gatherer: ${c.reads.join(", ")}`);
  if (c.uses.length) said.push(`using these apps of its group as itself: ${c.uses.join(", ")}`);
  if (c.files) said.push(CAPABILITIES.files);
  for (const k of FLAGS) if (c[k]) said.push(CAPABILITIES[k]);
  return said;
}

/** One of the app's [[settings]] (protocol 1.2): what the user sets for the app on the Apps page, kept by the platform
 * per home (lighthouse/platform/src/apps/settings.ts) and read by the app with `settings.get()`, its backend told of a
 * change (`settings.on_change`). `type` one of SETTING_TYPES (a choice's `choices` its values); `default` its value
 * until the user sets one -- or, `from_config` naming a key of the home's config.toml ("platform.browser"), that key's
 * value the first time, where it has one. Its JSON is itself (Setting.to_dict). */
export interface Setting {
  readonly name: string;
  readonly label: string;
  readonly type: string;
  readonly default: unknown;
  readonly description: string;
  readonly choices: readonly string[];
  readonly from_config: string;
}

/** `value` as setting `s` takes it: a string for string and path, a boolean, one of a choice's `choices`; null or
 * undefined, its default. Throws an Error, saying what it takes. (`numbers`: how a value's numbers are told apart, for
 * what is said of one: py.ts) */
export function settingValue(s: Setting, value: unknown, numbers: "bigint" | "number" = "number"): unknown {
  if (value === null || value === undefined) return s.default;
  if (s.type === "string" || s.type === "path") {
    if (typeof value !== "string") throw new Error(`${s.name}: text, not ${pyType(value, numbers)}`);
    if (value.includes("\0") || cpLength(value) > 4000)
      throw new Error(`${s.name}: not a ${s.type === "path" ? "path" : "value"} it takes`);
    return value;
  }
  if (s.type === "boolean") {
    if (typeof value !== "boolean") throw new Error(`${s.name}: true or false, not ${pyRepr(value, numbers)}`);
    return value;
  }
  if (!s.choices.includes(value as string))
    throw new Error(`${s.name}: one of ${s.choices.join(", ")}, not ${pyRepr(value, numbers)}`);
  return value;
}

/** (1.4) One of its [[commands]]: its own `name`, what the user reads it as (`title`), one of Lighthouse's icons (`icon`,
 * "": none), and whether the command palette lists it (`palette`). Run by its backend's `command` handler, given what
 * the user picked it on. Its JSON is itself. */
export interface Command {
  readonly name: string;
  readonly title: string;
  readonly icon: string;
  readonly palette: boolean;
}
/** (1.4) One of its [[menus]]: its command (one of its [[commands]]) offered in the menu of contribution point `on`
 * (contributions.ts's MENU_POINTS), where `when` holds of what the menu is on ("": always). Its JSON is itself. */
export interface Menu {
  readonly command: string;
  readonly on: string;
  readonly when: string;
}
/** (1.4) One of its [[badges]]: a mark on actors' rows, its value set by badges.set; `title` what it is. */
export interface Badge {
  readonly name: string;
  readonly title: string;
  readonly icon: string;
}
/** (1.4) One of its [[status]] items: shown in the top bar once status.set gives it text; pressed, its `command` (one
 * of its [[commands]]; "": none) runs. */
export interface StatusItem {
  readonly name: string;
  readonly title: string;
  readonly icon: string;
  readonly command: string;
}

/** (1.10) One of its [[messages]]: a message it sends its agents -- the executor's note of a background command's
 * end, say -- which it names by `kind` in what it sends (a context_stream note's `said`, or agents.send's `kind`), and
 * which Chat draws by its `shape`: "notice", one quiet line, `line` with each {field} filled from the message's fields
 * as plain text ("": the words' first line), opened, clicked, at `open` (an ag:// link, its {field}s filled too; "":
 * nowhere). (1.11) "yours": the user's own words it carries (its `words` field, else the words the agent was given),
 * drawn as the user's message, `line` the source above them; "inline": never in the conversation, the app drawing it
 * where it belongs. `by_user`: its words are the user's (a yours message's always), so the message counts as the
 * user's -- a turn the user started. Its JSON is itself. */
export interface Message {
  readonly kind: string;
  readonly shape: string;
  readonly line: string;
  readonly open: string;
  readonly by_user: boolean;
  /** (1.12) A note of this kind (a context_stream whose `said` names it) wakes its agent: the message that starts its
   * next turn where its turn is over, else carried by its next model call and followed to its turn's end -- as an
   * executor's note of a command's end does. Needs the capability message_agents (WAKES_NEED). */
  readonly wakes: boolean;
  /** (1.16) What the group's other agents are shown of it: "line", a request the user made in the app, as its line
   * alone; "none", the app's own work, nothing. Not given (absent, never ""): as before. */
  readonly shared?: string;
  /** (1.16) "line": once the turn it started is over, its agent's own history keeps its line and the agent's answer,
   * not its words. Not given: kept whole. */
  readonly kept?: string;
}

/** (1.12) Why a message that wakes its agent is refused without message_agents: waking is messaging it. */
export const WAKES_NEED = "a note that wakes its agent messages it: the app needs the capability message_agents";

/** (1.16) Why a message carrying the user's own words takes no `shared` or `kept`: they are shown as the user wrote them. */
export const OWN_WORDS_WHOLE =
  "the user's own words are shown as they wrote them: a by_user message takes no shared or kept";

/** `[asked]`: what an agent was asked, as a list of actors and Chat show it, when the app writes its messages
 * (DocWriter's prompt, its document's state around the user's words; a line Notes sends, with a note on where it is
 * from): in a message holding `when`, the first group of `pattern` (a regular expression), else `otherwise`. A second
 * group, if the pattern has one, says where in the app the message came from (a page's title): Chat shows it, with the
 * app's label and mark, above the words. A third, which item in the app it is about (a Notes line's id; several lines
 * sent together, their ids, ", " between): the app's panel is told it, as what the actor is on now. The words may be
 * read from anywhere in the message, by a lookahead, so that the rest can come first: what the list keeps of a message
 * is cut at 600 characters. */
export interface Asked {
  readonly when: string;
  readonly pattern: string;
  readonly otherwise: string;
}

/** `[agent]`: whether the app can be opened with an agent of its own -- a new agent attached to the new instance (not
 * the agent in focus attached); the gatherer's menus list it once, opened that way or alone as the user chose on the
 * Apps page (lighthouse/platform/src/apps/settings.ts: with one, until they say not) -- and the name that agent is
 * given ({folder}: the instance's folder's name; {app}: its label). `offered` is the key; `start`, its older name, is
 * read too. */
export interface Agent {
  readonly offered: boolean;
  readonly name: string;
}

/** (1.17) One of its [[agents]]: an agent made for each instance as it opens -- the instance's own, named so ({app}:
 * its label; {folder}: the instance's folder's name), started once something messages it (DESIGN.md, step 44). */
export interface OwnAgentDef {
  readonly name: string;
}

/** What an app's app.toml says. `folder` is where it was read from (null: parsed from data alone). */
export interface DockAction {
  readonly label: string;
  readonly path: string;
  readonly new: boolean;
  readonly where: "tab" | "window";
}

export type RemoteLinks = (typeof SCHEMA.properties.remote_links.enum)[number];

export interface Manifest {
  readonly name: string;
  readonly label: string;
  readonly version: string;
  readonly description: string;
  readonly instances: string;
  readonly access: string;
  /** ON_TASK: what adding it to an actor or a task does */
  readonly on_task: string;
  /** (1.14) its tools named as written, not <app>_<tool>: a first party app's alone */
  readonly exact_tool_names: boolean;
  readonly instructions: string;
  readonly agent: Agent;
  /** (1.17) its [[agents]], in order */
  readonly agents: readonly OwnAgentDef[];
  readonly asked: Asked;
  /** (1.10) the messages of its own it sends its agents, as Chat draws them: its [[messages]], in order */
  readonly messages: readonly Message[];
  /** an SVG in its folder: on its menu entry, and on the agent it started */
  readonly mark: string | null;
  readonly backend: Backend;
  readonly panel: string | null;
  /** (1.3) Its panel draws a small form of its own when minimized (`[panel] compact = true`): told so (ui.mode), as
   * tall as it asks (ui.compact_height). False: the page's one-line bar shows in its frame's place. */
  readonly compact: boolean;
  /** (1.3) The popups its panel opens (`[panel] popups = ["notes"]`, ui.popup): each its panel's own page, the same
   * entry, in a frame the page places outside the panel. */
  readonly popups: readonly string[];
  readonly tools: readonly Tool[];
  /** as declared, its own properties only (the host's added by the host) */
  readonly events: readonly EventDef[];
  readonly pollers: readonly PollerDef[];
  /** (1.5) Its context source ([context_source]), or null. */
  readonly context_source: ContextSourceDef | null;
  /** (1.6) Its role as an executor ([executor]): it serves agents' machine tools, which no agent is offered by name;
   * it may insert `file_touched` (EXECUTOR_TYPES). */
  readonly executor: boolean;
  readonly handles: readonly Handles[];
  /** the `ag://<name>/...` paths its panel opens (links.ts) */
  readonly links: readonly Link[];
  readonly remote_links?: RemoteLinks;
  readonly dock_actions: readonly DockAction[];
  /** work its backend does on its own, at its times (its `scheduled` handler) */
  readonly schedules: readonly Schedule[];
  readonly capabilities: Capabilities;
  readonly folder: string | null;
  /** Apps it takes the place of: an instance of one of them -- the app gone (removed, or split into others) -- is
   * taken over by this one, as its backend says (App.takes_over), the app it was opened as no longer found. */
  readonly replaces: readonly string[];
  /** The protocol version of Lighthouse's it needs ("1.0"), its manifest's `lighthouse`; "" says none (any of the major the
   * library it is written with speaks). `tooNew` refuses one a platform can't run. */
  readonly lighthouse: string;
  /** What it does with what a group's instance keeps when that group is merged into another (its `folded` handler), as
   * the merge asks first: one sentence, {from} and {to} the two groups' titles. "" says nothing of its own (the page
   * says its instance goes, or closes for the other group's). */
  readonly folded: string;
  /** What the user sets for it on the Apps page (protocol 1.2): its [[settings]], in order. */
  readonly settings: readonly Setting[];
  /** (1.4) Where its panel draws (`[panel] slot`, SLOTS): "panel", or a place of the screen's own (a first party
   * app's). */
  readonly slot: string;
  /** (1.4) What it adds to the shared screen: its [[commands]], [[menus]], [[badges]] and [[status]] items, in order. */
  readonly commands: readonly Command[];
  readonly menus: readonly Menu[];
  readonly badges: readonly Badge[];
  readonly status: readonly StatusItem[];
}

/** Its setting of that name, else null. (Manifest.setting) */
export const settingOf = (m: Manifest, name: string): Setting | null => m.settings.find((x) => x.name === name) ?? null;
/** (1.4) Its command of that name, else null. (Manifest.command) */
export const commandOf = (m: Manifest, name: string): Command | null => m.commands.find((c) => c.name === name) ?? null;
/** Its tool of that name (its own name, not `<app>_<name>`), else null. (Manifest.tool) */
export const toolOf = (m: Manifest, name: string): Tool | null => m.tools.find((t) => t.name === name) ?? null;
/** Its event type of that name, else null. (Manifest.event) */
export const eventOf = (m: Manifest, name: string): EventDef | null => m.events.find((e) => e.name === name) ?? null;

/** (1.4) Whether it offers its command `command` at contribution point `point`: in the palette (its `palette`), in a
 * menu its [[menus]] put it in, or on a [[status]] item that names it. (Manifest.offers) */
export function offers(m: Manifest, command: string, point: string): boolean {
  const c = commandOf(m, command);
  if (!c) return false;
  if (point === "palette") return c.palette;
  if (point === "status") return m.status.some((x) => x.command === command);
  return m.menus.some((x) => x.command === command && x.on === point);
}

/** (1.4) Each menu point as the user is told an app adds to it. */
const PLACES: Readonly<Record<string, string>> = {
  "actor.row": "an agent's menu in the list",
  "actor.pane": "an agent's pane's menu",
  task: "a task's menu",
  tab: "a tab's menu",
  panel: "a panel's menu",
  notice: "a notification's actions",
};
const and = (xs: string[]): string =>
  xs.length === 1 ? xs[0] : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;

/** (1.4) What it adds to the shared screen, in the words the user is shown before installing it. (Manifest.added) */
export function added(m: Manifest): string[] {
  const said: string[] = [];
  for (const c of m.commands) {
    const where = m.menus.filter((x) => x.command === c.name).map((x) => x.on);
    const places = [...(c.palette ? ["the command palette"] : []), ...[...new Set(where)].map((p) => PLACES[p] ?? p)];
    if (m.status.some((x) => x.command === c.name)) places.push("its item in the top bar");
    said.push(`the command “${c.title}”` + (places.length ? `, in ${and(places)}` : ""));
  }
  said.push(...m.badges.map((b) => `the badge “${b.title}” on agents' rows`));
  said.push(...m.status.map((x) => `“${x.title}” in the top bar`));
  return said;
}

/** The first of its [[links]] a path (%-encoded, as in a link) is of, and its values; null: none. (Manifest.link) */
export function linkOf(m: Manifest, path: string): [Link, Record<string, string>] | null {
  for (const k of m.links) {
    const got = matchLink(k, path);
    if (got) return [k, got];
  }
  return null;
}

/** What agents are told of it: its instructions, then how to link to it (links.ts's linksTold). (Manifest.told) */
export const told = (m: Manifest): string => [pyStrip(m.instructions), linksTold(m)].filter((t) => t).join("\n\n");

/** Its panel's entry page on disk, if it has a panel and was read from a folder. (Manifest.panel_path) */
export const panelPath = (m: Manifest): string | null => (m.panel && m.folder ? join(m.folder, m.panel) : null);

/** The manifest as JSON (the host's /api/apps, the remote protocol): Manifest.to_dict, its keys in its order. */
export function toDict(m: Manifest): Record<string, unknown> {
  const c = m.capabilities;
  return {
    name: m.name,
    label: m.label,
    version: m.version,
    description: m.description,
    instances: m.instances,
    access: m.access,
    on_task: m.on_task,
    exact_tool_names: m.exact_tool_names,
    instructions: m.instructions,
    agent: { offered: m.agent.offered, name: m.agent.name },
    ...(m.agents.length ? { agents: m.agents.map((a) => ({ name: a.name })) } : {}), // (1.17: none, not said)
    asked: { when: m.asked.when, pattern: m.asked.pattern, otherwise: m.asked.otherwise },
    messages: m.messages.map((x) => ({ ...x })),
    mark: !!m.mark,
    backend: { python: m.backend.python, command: [...m.backend.command] },
    panel: m.panel,
    compact: m.compact,
    popups: [...m.popups],
    tools: m.tools.map((t) => ({
      name: t.name,
      description: t.description,
      input_schema: t.input_schema,
      handled_by: t.handled_by,
      respond: t.respond,
      reply: t.reply,
      ...(t.waits !== undefined ? { waits: t.waits } : {}),
    })),
    events: m.events.map((e) => ({
      name: e.name,
      properties: e.properties.map((p) => ({ name: p.name, required: p.required, identifies: p.identifies })),
    })),
    pollers: m.pollers.map((p) => ({ name: p.name, class: p.cls, file: p.file, args: p.args })),
    ...(m.context_source ? { context_source: { ...m.context_source } } : {}),
    ...(m.executor ? { executor: true } : {}),
    handles: m.handles.map((h) => ({ intent: h.intent, types: [...h.types] })),
    links: m.links.map((k) => ({ form: k.form, about: k.about, ...(k.paths ? { paths: true } : {}) })),
    ...(m.remote_links === undefined ? {} : { remote_links: m.remote_links }),
    ...(m.dock_actions.length ? { dock_actions: m.dock_actions.map((action) => ({ ...action })) } : {}),
    replaces: [...m.replaces],
    folded: m.folded,
    schedules: m.schedules.map(scheduleToDict),
    settings: m.settings.map((x) => ({ ...x })),
    slot: m.slot,
    commands: m.commands.map((x) => ({ ...x })),
    menus: m.menus.map((x) => ({ ...x })),
    badges: m.badges.map((x) => ({ ...x })),
    status: m.status.map((x) => ({ ...x })),
    capabilities: {
      native_view: c.native_view,
      reads: [...c.reads],
      ...(c.uses.length ? { uses: [...c.uses] } : {}),
      files: c.files,
      ...Object.fromEntries(
        FLAGS.filter((k) => c[k] || !(NEWER_FLAGS as readonly string[]).includes(k)).map((k) => [k, c[k]]),
      ),
    },
  };
}

/** The manifest as the capability check reads one (capabilities.ts's CheckedManifest: check, installRefusal, mayRead,
 * mayInsert): its name, label, capabilities, events, badges, status items, and where its panel draws; (1.11) its
 * [[messages]], which agents.send's `kind` names. */
export const checkedOf = (m: Manifest): CheckedManifest => ({
  name: m.name,
  label: m.label,
  capabilities: m.capabilities,
  events: m.events,
  badges: m.badges,
  status: m.status,
  panel: m.panel === null ? null : { slot: m.slot },
  executor: m.executor,
  messages: m.messages,
});

/** Why a platform speaking `protocol` can't run the app: its manifest's `lighthouse` names another major, or a newer
 * minor -- in the words the user is shown, saying which; null: it can (or it names none). */
export function tooNew(m: Pick<Manifest, "lighthouse" | "label">, protocol: string = PROTOCOL): string | null {
  const got = LIGHTHOUSE_VERSION.exec(m.lighthouse || "");
  if (!got) return null;
  const major = pyInt(got[1]),
    minor = pyInt(got[2]);
  const [speaksMajor, speaksMinor] = protocol.split(".").map(Number);
  const speaks = `${speaksMajor}.${speaksMinor}`;
  if (major !== speaksMajor)
    return (
      `${m.label} is written for Lighthouse's app protocol ${m.lighthouse}, and this Lighthouse speaks ${speaks}: ` +
      `a different major version. ` +
      (major > speaksMajor ? "Update Lighthouse to run it." : "It needs updating to run here.")
    );
  if (minor > speaksMinor)
    return `${m.label} needs Lighthouse's app protocol ${m.lighthouse}, and this Lighthouse speaks ${speaks}: update Lighthouse to run it.`;
  return null;
}

/** What adding an app to an actor or a task does when its manifest doesn't say (ON_TASK): a "task" app joins the task;
 * a "group" app, in no task, isn't added. */
export const onTaskDefault = (access: string): string => (NO_TASK.includes(access) ? "no" : "join");

/** A tool's name as agents see it. */
export const toolName = (app: string, tool: string): string => `${app}_${tool}`;

/** The name agents see app `m`'s tool `t` by: `<app>_<tool>`, or (1.14, `exact_tool_names`) its own. */
export const agentToolName = (m: Pick<Manifest, "name" | "exact_tool_names">, t: Pick<Tool, "name">): string =>
  m.exact_tool_names ? t.name : toolName(m.name, t.name);

/** (1.14) [the app, its tool] that agents call `name` among `apps`: an app's whose tools are named as written first,
 * then the longest app name it starts with and _ (splitToolName); null where none has it. */
export function findTool(apps: readonly Manifest[], name: string): [Manifest, Tool] | null {
  for (const m of apps)
    if (m.exact_tool_names) {
      const t = m.tools.find((x) => x.name === name);
      if (t !== undefined) return [m, t];
    }
  const split = splitToolName(
    name,
    apps.filter((m) => !m.exact_tool_names).map((m) => m.name),
  );
  if (split === null) return null;
  const m = apps.find((x) => x.name === split[0]) as Manifest;
  const t = m.tools.find((x) => x.name === split[1]);
  return t === undefined ? null : [m, t];
}

/** [app, tool] of a tool's name as agents see it, the app one of `apps`; null if none matches. The longest app name
 * that matches wins, so `a_b` and `a` can both be apps. */
export function splitToolName(name: string, apps: Iterable<string>): [string, string] | null {
  for (const app of [...apps].sort((a, b) => b.length - a.length))
    if (name.startsWith(`${app}_`) && name.length > app.length + 1) return [app, name.slice(app.length + 1)];
  return null;
}
