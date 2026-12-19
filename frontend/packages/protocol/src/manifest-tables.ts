// Each table of an app's manifest read and checked (manifest.py's _backend, _panel, _tool, _event, _poller,
// _context_source, _handles, _setting, _contributed, _link, _capabilities), rule by rule, in the Python's order: the
// first thing wrong is the one refused. parseManifest (manifest-parse.ts) reads the manifest's top with them.
import { MENU_POINTS, whenRefusal } from "./contributions.ts";
import { linkForm, matchLink, type Link } from "./links.ts";
import {
  CAPABILITIES,
  CAPABILITY_NAMES,
  ALL,
  CONFIG_KEY,
  DEFAULT_REPLY,
  HANDLED_BY,
  HOST_PROPERTY_NAMES,
  ICON,
  INSTANCE_ARG,
  INTENTS,
  keysOf,
  NAME,
  PART,
  PROPERTY_NAME,
  SCHEMA,
  SETTING_TYPES,
  settingValue,
  SLOTS,
  TOOL_NAME_MAX,
  toolName,
  type Backend,
  type Badge,
  type Capabilities,
  type Command,
  type ContextSourceDef,
  type DockAction,
  type EventDef,
  type Handles,
  type Menu,
  OWN_WORDS_WHOLE,
  type Message,
  type OwnAgentDef,
  type PollerDef,
  type PropertyDef,
  type Setting,
  type StatusItem,
  type Tool,
} from "./manifest.ts";
import {
  get,
  has,
  hasBackend,
  inside,
  isDict,
  known,
  plain,
  pyIn,
  Reader,
  unique,
  type Dict,
  type Disk,
} from "./manifest-reader.ts";
import { cpLength, join, pyRe, pyStrip, pyTruthy, strRepr } from "./py.ts";

const TOP = SCHEMA.properties,
  DEFS = SCHEMA.$defs;
const BACKEND_PYTHON = /* @__PURE__ */ pyRe(TOP.backend.properties.python.pattern);
const CLASS_IN_FILE = /* @__PURE__ */ pyRe(DEFS.poller.then.properties.class.pattern);
const MODULE_CLASS = /* @__PURE__ */ pyRe(DEFS.poller.else.properties.class.pattern);
const SOURCE_ENTRY = /* @__PURE__ */ pyRe(DEFS.context_source.properties.entry.pattern);
const MEDIA_TYPE = /* @__PURE__ */ pyRe(DEFS.handles.properties.types.items.pattern);

export function readDockAction(r: Reader, i: number, d: Dict, links: Link[], instances: string): DockAction {
  const at = "dock_actions[" + i + "].";
  known(r, d, at, keysOf(DEFS.dock_action));
  const label = pyStrip(r.string(d, "label", null, at));
  if (!label) r.fail(at + "label", "a menu label is required");
  const path = r.string(d, "path", "", at);
  if (path && (path.startsWith("/") || /[?#]/.test(path) || !links.some((link) => matchLink(link, path) !== null)))
    r.fail(at + "path", "a path matching one of the app's [[links]]");
  const fresh = r.flag(d, "new", at);
  if (fresh && instances !== "many") r.fail(at + "new", 'a new instance requires instances = "many"');
  const where = r.string(d, "where", "tab", at);
  if (where !== "tab" && where !== "window") r.fail(at + "where", 'expected "tab" or "window"');
  return { label, path, new: fresh, where };
}

export function readBackend(r: Reader, d: unknown): Backend {
  known(r, d, "backend.", keysOf(TOP.backend));
  let python = get(d, "python") ?? null;
  if (python !== null) {
    python = r.string(d, "python", null, "backend.");
    if (!BACKEND_PYTHON.test(python as string))
      r.fail("backend.python", `${strRepr(python as string)}: "module:Class"`);
  }
  const command = r.strings(d, "command", "backend.");
  if (python && command.length) r.fail("backend", "python or command, not both");
  return { python: python as string | null, command };
}

/** [panel]: its entry page; whether it draws a small form of its own when minimized (`compact`, 1.3); the popups it
 * opens (`popups`, 1.3: names, each its entry's own page in a frame of its own); where it draws (`slot`, 1.4). */
export function readPanel(r: Reader, d: unknown, disk: Disk): [string | null, boolean, string[], string] {
  if (d === undefined || d === null) return [null, false, [], "panel"];
  known(r, d, "panel.", keysOf(TOP.panel));
  const entry = r.string(d, "entry", null, "panel.");
  if (disk && !disk.files.isFile(inside(r, disk, entry, "panel.entry")))
    r.fail("panel.entry", `${entry}: no such file in the app's folder`);
  const popups = r.strings(d, "popups", "panel.");
  for (const [i, name] of popups.entries())
    if (!PART.test(name))
      r.fail(`panel.popups[${i}]`, `${strRepr(name)}: lowercase letters, digits and _, starting with a letter`);
  if (!unique(popups)) r.fail("panel.popups", "a popup named twice");
  const slot = r.string(d, "slot", "panel", "panel.");
  if (!SLOTS.includes(slot)) r.fail("panel.slot", `${strRepr(slot)}: one of ${SLOTS.join(", ")}`);
  return [entry, r.flag(d, "compact", "panel."), popups, slot];
}

export function readTool(r: Reader, app: string, i: number, d: Dict, exact = false, access = "task"): Tool {
  const at = `tools[${i}].`;
  known(r, d, at, keysOf(DEFS.tool));
  const name = r.string(d, "name", null, at);
  if (!PART.test(name))
    r.fail(at + "name", `${strRepr(name)}: lowercase letters, digits and _, starting with a letter`);
  const seenAs = exact ? name : toolName(app, name); // (1.14: an app's whose tools are named as written)
  if (cpLength(seenAs) > TOOL_NAME_MAX) r.fail(at + "name", `${strRepr(seenAs)} is longer than ${TOOL_NAME_MAX}`);
  const schema = get(d, "input_schema", { type: "object", properties: {} });
  if (!isDict(schema) || get(schema, "type") !== "object")
    r.fail(at + "input_schema", 'a JSON Schema whose type is "object"');
  const props = get(schema, "properties");
  if (pyIn(INSTANCE_ARG, pyTruthy(props) ? props : {}) && access !== ALL)
    // (1.14: an app for every agent has one instance, nothing to choose: `instance` its tools' own)
    r.fail(
      at + "input_schema",
      `${strRepr(INSTANCE_ARG)} is the host's argument: which instance, for an agent attached to more than one`,
    );
  const handledBy = r.string(d, "handled_by", "backend", at);
  if (!HANDLED_BY.includes(handledBy))
    r.fail(at + "handled_by", `${strRepr(handledBy)}: one of ${HANDLED_BY.join(", ")}`);
  const respond = r.flagDefault(d, "respond", true, at);
  const reply = r.string(d, "reply", DEFAULT_REPLY, at);
  if (respond && has(d, "reply"))
    r.fail(at + "reply", "a tool's reply is the platform's, for a tool with no response (respond = false)");
  const waits = has(d, "waits") ? r.string(d, "waits", null, at) : null; // (1.15) its argument saying how long
  if (waits !== null) {
    const arg = isDict(props) ? get(props, waits) : undefined;
    const kind = isDict(arg) ? get(arg, "type") : undefined;
    if (kind !== "number" && kind !== "integer")
      r.fail(
        at + "waits",
        `${strRepr(waits)}: a number argument of its input_schema, which says how many seconds it may wait`,
      );
    if (!respond) r.fail(at + "waits", "a tool with no response waits for nothing");
  }
  return {
    name,
    description: r.string(d, "description", null, at),
    input_schema: plain(schema) as Dict,
    handled_by: handledBy,
    respond,
    reply,
    ...(waits !== null ? { waits } : {}),
  };
}

/** An [[events]] table: each property a name (optional, describing) or a table {name, required, identifies}, as ag's
 * Property says them. `description` is for the reader of the manifest. */
export function readEvent(r: Reader, app: string, i: number, d: Dict): EventDef {
  const at = `events[${i}].`;
  known(r, d, at, keysOf(DEFS.event));
  const name = r.string(d, "name", null, at);
  const prefix = `${app}.`;
  if (!name.startsWith(prefix) || !PART.test(name.slice(prefix.length)))
    r.fail(at + "name", `${strRepr(name)}: "${prefix}<what>", <what> lowercase letters, digits and _`);
  r.string(d, "description", "", at);
  const raw = get(d, "properties", []);
  if (!Array.isArray(raw)) r.fail(at + "properties", "a list of names or {name, required, identifies} tables");
  const props: PropertyDef[] = [];
  for (const [j, given] of raw.entries()) {
    const where = `${at}properties[${j}].`;
    const p: unknown = typeof given === "string" ? { name: given } : given;
    if (!isDict(p)) r.fail(at + "properties", "a list of names or {name, required, identifies} tables");
    known(r, p, where, keysOf(DEFS.event.properties.properties.items.oneOf[1]));
    const pname = r.string(p, "name", null, where);
    if (!PROPERTY_NAME.test(pname))
      r.fail(where + "name", `${strRepr(pname)}: letters, digits and _, not starting with a digit`);
    if (HOST_PROPERTY_NAMES.includes(pname))
      r.fail(where + "name", `${strRepr(pname)} is the host's: every app event carries it`);
    props.push({ name: pname, required: r.flag(p, "required", where), identifies: r.flag(p, "identifies", where) });
  }
  if (!unique(props.map((p) => p.name))) r.fail(at + "properties", "a property named twice");
  return { name, properties: props };
}

export function readPoller(r: Reader, i: number, d: Dict, disk: Disk): PollerDef {
  const at = `pollers[${i}].`;
  known(r, d, at, keysOf(DEFS.poller));
  const name = r.string(d, "name", null, at);
  if (!PART.test(name))
    r.fail(at + "name", `${strRepr(name)}: lowercase letters, digits and _, starting with a letter`);
  const cls = r.string(d, "class", null, at);
  let file = (get(d, "file") ?? null) as string | null;
  if (file !== null) {
    file = r.string(d, "file", null, at);
    if (!CLASS_IN_FILE.test(cls)) r.fail(at + "class", `${strRepr(cls)}: the class's name in ${file}`);
    if (disk && !disk.files.isFile(inside(r, disk, file, at + "file")))
      r.fail(at + "file", `${file}: no such file in the app's folder`);
  } else if (!MODULE_CLASS.test(cls))
    r.fail(at + "class", `${strRepr(cls)}: "module:Class", or a class's name with \`file\``);
  const args = get(d, "args", {});
  if (!isDict(args)) r.fail(at + "args", "a table");
  return { name, cls, file, args: plain(args) as Dict };
}

/** [executor] (1.6): a table of no keys, the role alone; absent, none. */
export function readExecutor(r: Reader, data: Dict): boolean {
  if (!has(data, "executor")) return false;
  const d = data.executor;
  if (!isDict(d)) r.fail("executor", "a table (the role alone: no keys)");
  known(r, d, "executor.", keysOf(TOP.executor));
  return true;
}

/** [context_source] (1.5): its keys, and what it asks against the capabilities the app asks. */
export function readContextSource(r: Reader, d: unknown, disk: Disk, data: Dict): ContextSourceDef | null {
  if (d === undefined || d === null) return null;
  const at = "context_source.";
  if (!isDict(d)) r.fail("context_source", "a table");
  known(r, d, at, keysOf(DEFS.context_source));
  const entry = r.string(d, "entry", null, at);
  if (!SOURCE_ENTRY.test(entry))
    r.fail(at + "entry", `${strRepr(entry)}: "module:Class", a ContextSource in the app's folder`);
  if (disk) {
    const module = entry.split(":")[0].replace(/\./g, "/");
    if (![".py", "/__init__.py"].some((x) => disk.files.isFile(join(disk.folder, module + x))))
      r.fail(at + "entry", `${entry}: no module ${entry.split(":")[0]} in the app's folder`);
  }
  const outputs = r.strings(d, "outputs", at),
    watches = r.strings(d, "watches", at);
  const given = get(data, "capabilities"),
    caps = isDict(given) ? given : {};
  const texts = pyTruthy(get(d, "texts", false));
  if (outputs.length && !pyTruthy(get(caps, "context")))
    r.fail(at + "outputs", "events put in agents' context: the app asks the `context` capability");
  if (texts && !pyTruthy(get(caps, "transcript")))
    r.fail(at + "texts", "the conversation's texts: the app asks the `transcript` capability");
  const listed = get(caps, "reads"),
    reads = Array.isArray(listed) ? listed : [];
  for (const [i, t] of watches.entries())
    if (!reads.includes(t)) r.fail(`${at}watches[${i}]`, `${strRepr(t)}: a type its \`reads\` capability names`);
  const otherwise = get(d, "default", "off");
  if (otherwise !== "on" && otherwise !== "off") r.fail(at + "default", `${r.repr(otherwise)}: "on" or "off"`);
  for (const key of ["before_call", "texts"])
    if (has(d, key) && typeof d[key] !== "boolean") r.fail(at + key, "true or false");
  return {
    entry,
    outputs,
    before_call: pyTruthy(get(d, "before_call", true)),
    texts,
    watches,
    default: otherwise as string,
  };
}

export function readHandles(r: Reader, i: number, d: Dict): Handles {
  const at = `handles[${i}].`;
  known(r, d, at, keysOf(DEFS.handles));
  const intent = r.string(d, "intent", null, at);
  if (!has(INTENTS, intent)) r.fail(at + "intent", `${strRepr(intent)}: one of ${Object.keys(INTENTS).join(", ")}`);
  const types = r.strings(d, "types", at);
  if (types.length && intent !== "open-file") r.fail(at + "types", "media types are for open-file only");
  for (const t of types)
    if (!MEDIA_TYPE.test(t)) r.fail(at + "types", `${strRepr(t)}: a media type such as "application/pdf" or "image/*"`);
  return { intent, types };
}

export function readSetting(r: Reader, i: number, d: Dict): Setting {
  const at = `settings[${i}].`;
  known(r, d, at, keysOf(DEFS.setting));
  const name = r.string(d, "name", null, at);
  if (!PART.test(name))
    r.fail(at + "name", `${strRepr(name)}: lowercase letters, digits and _, starting with a letter`);
  const kind = r.string(d, "type", "string", at);
  if (!SETTING_TYPES.includes(kind)) r.fail(at + "type", `${strRepr(kind)}: one of ${SETTING_TYPES.join(", ")}`);
  const choices = r.strings(d, "choices", at);
  if (kind === "choice" && !choices.length) r.fail(at + "choices", "a choice's values, at least one");
  if (kind !== "choice" && choices.length)
    r.fail(at + "choices", `only a setting of type "choice" has them, not ${strRepr(kind)}`);
  const fromConfig = r.string(d, "from_config", "", at);
  if (fromConfig && !CONFIG_KEY.test(fromConfig))
    r.fail(at + "from_config", `${strRepr(fromConfig)}: a key of the home's config.toml, "<section>.<key>"`);
  const label = r.string(d, "label", name, at),
    description = r.string(d, "description", "", at);
  const made: Setting = { name, label, type: kind, default: null, description, choices, from_config: fromConfig };
  let value: unknown = get(d, "default") ?? null;
  if (value === null) value = kind === "boolean" ? false : kind === "choice" ? (choices[0] ?? null) : "";
  try {
    value = settingValue(made, value, r.numbers);
  } catch (e) {
    const said = (e as Error).message;
    r.fail(at + "default", said.includes(": ") ? said.slice(said.indexOf(": ") + 2) : said);
  }
  return { ...made, default: value };
}

function readIcon(r: Reader, d: Dict, at: string): string {
  const icon = r.string(d, "icon", "", at);
  if (icon && !ICON.test(icon))
    r.fail(at + "icon", `${strRepr(icon)}: one of Lighthouse's icons, by name (lowercase letters, digits and -)`);
  return icon;
}

function readTitle(r: Reader, d: Dict, at: string): string {
  const title = pyStrip(r.string(d, "title", null, at));
  if (!title || cpLength(title) > 80) r.fail(at + "title", "what the user reads it as: 1 to 80 characters");
  return title;
}

function readName(r: Reader, d: Dict, at: string): string {
  const name = r.string(d, "name", null, at);
  if (!PART.test(name))
    r.fail(at + "name", `${strRepr(name)}: lowercase letters, digits and _, starting with a letter`);
  return name;
}

/** (1.17) One of its [[agents]]: its name, a template of {app} and {folder}. */
export function readOwnAgent(r: Reader, i: number, d: Dict): OwnAgentDef {
  const at = `agents[${i}].`;
  known(r, d, at, keysOf(DEFS.own_agent));
  return { name: r.string(d, "name", "{app} · {folder}", at) };
}

/** (1.10) One of its [[messages]]: its kind a name, its shape one Chat draws, its line short, its link an ag:// one. */
export function readMessage(r: Reader, i: number, d: Dict): Message {
  const at = `messages[${i}].`;
  known(r, d, at, keysOf(DEFS.message));
  const kind = r.string(d, "kind", null, at);
  if (!PART.test(kind))
    r.fail(at + "kind", `${strRepr(kind)}: lowercase letters, digits and _, starting with a letter`);
  const shapes: readonly string[] = DEFS.message.properties.shape.enum;
  const shape = r.string(d, "shape", null, at);
  if (!shapes.includes(shape)) r.fail(at + "shape", `${strRepr(shape)}: one of ${shapes.join(", ")}`);
  const line = r.string(d, "line", "", at);
  if (cpLength(line) > DEFS.message.properties.line.maxLength) r.fail(at + "line", "at most 200 characters");
  const open = r.string(d, "open", "", at);
  if (open && !open.startsWith("ag://")) r.fail(at + "open", `${strRepr(open)}: an ag:// link`);
  const by_user = r.flag(d, "by_user", at);
  if (shape === "yours" && !by_user) r.fail(at + "by_user", "a yours message carries the user's own words: true");
  const wakes = r.flag(d, "wakes", at);
  // (1.16) what the group's other agents are shown of it, and what its own agent keeps once its turn is over
  const classes: { shared?: string; kept?: string } = {};
  for (const key of ["shared", "kept"] as const) {
    if (!has(d, key)) continue;
    const value = r.string(d, key, null, at);
    const allowed: readonly string[] = DEFS.message.properties[key].enum;
    if (!allowed.includes(value)) r.fail(at + key, `${strRepr(value)}: one of ${allowed.join(", ")}`);
    if (by_user) r.fail(at + key, OWN_WORDS_WHOLE);
    classes[key] = value;
  }
  return { kind, shape, line, open, by_user, wakes, ...classes };
}

/** (1.4) Its [[commands]], [[menus]], [[badges]] and [[status]]: each named once; a menu's command, and a status
 * item's, one of its commands, a menu at a contribution point, its `when` of that point's facts; a command run by its
 * backend, so it has one. */
export function readContributions(r: Reader, data: Dict, backend: Backend): [Command[], Menu[], Badge[], StatusItem[]] {
  const commands: Command[] = [];
  for (const [i, d] of r.tables(data, "commands").entries()) {
    const at = `commands[${i}].`;
    known(r, d, at, keysOf(DEFS.command));
    const name = readName(r, d, at),
      title = readTitle(r, d, at),
      icon = readIcon(r, d, at);
    commands.push({ name, title, icon, palette: r.flagDefault(d, "palette", true, at) });
  }
  if (!unique(commands.map((c) => c.name))) r.fail("commands", "a command named twice");
  if (commands.length && !hasBackend(backend))
    r.fail("commands", "a command runs in its backend (commands.handle), and the app has no [backend]");
  const names = commands.map((c) => c.name);
  const menus: Menu[] = [];
  for (const [i, d] of r.tables(data, "menus").entries()) {
    const at = `menus[${i}].`;
    known(r, d, at, keysOf(DEFS.menu));
    const command = r.string(d, "command", null, at);
    if (!names.includes(command)) r.fail(at + "command", `${strRepr(command)}: one of its [[commands]]`);
    const on = r.string(d, "on", null, at);
    if (!MENU_POINTS.includes(on))
      r.fail(at + "on", `${strRepr(on)}: one of Lighthouse's contribution points (${MENU_POINTS.join(", ")})`);
    const when = r.string(d, "when", "", at);
    const why = whenRefusal(when, on);
    if (why) r.fail(at + "when", why);
    menus.push({ command, on, when: pyStrip(when) });
  }
  if (!unique(menus.map((m) => JSON.stringify([m.command, m.on]))))
    r.fail("menus", "a command offered twice at the same point");
  const badges: Badge[] = [];
  for (const [i, d] of r.tables(data, "badges").entries()) {
    const at = `badges[${i}].`;
    known(r, d, at, keysOf(DEFS.badge));
    const name = readName(r, d, at),
      title = readTitle(r, d, at);
    badges.push({ name, title, icon: readIcon(r, d, at) });
  }
  if (!unique(badges.map((b) => b.name))) r.fail("badges", "a badge named twice");
  const status: StatusItem[] = [];
  for (const [i, d] of r.tables(data, "status").entries()) {
    const at = `status[${i}].`;
    known(r, d, at, keysOf(DEFS.status_item));
    const command = r.string(d, "command", "", at);
    if (command && !names.includes(command)) r.fail(at + "command", `${strRepr(command)}: one of its [[commands]]`);
    const name = readName(r, d, at),
      title = readTitle(r, d, at);
    status.push({ name, title, icon: readIcon(r, d, at), command });
  }
  if (!unique(status.map((x) => x.name))) r.fail("status", "a status item named twice");
  return [commands, menus, badges, status];
}

export function readLink(r: Reader, i: number, d: Dict): Link {
  const at = `links[${i}].`;
  known(r, d, at, keysOf(DEFS.link));
  const form = r.string(d, "form", null, at),
    about = pyStrip(r.string(d, "about", "", at)),
    paths = r.flag(d, "paths", at);
  try {
    return linkForm(form, about, paths);
  } catch (e) {
    return r.fail(at + "form", (e as Error).message);
  }
}

export function readCapabilities(r: Reader, given: unknown): Capabilities {
  known(r, given, "capabilities.", [...Object.keys(CAPABILITIES), ...Object.keys(CAPABILITY_NAMES)]);
  const d: Dict = { ...given };
  for (const [now, before] of Object.entries(CAPABILITY_NAMES)) {
    // (1.24) its name now: read as the key it has had
    if (!(now in d)) continue;
    if (before in d && d[before] !== d[now])
      r.fail(`capabilities.${now}`, `the name now of \`${before}\`, given too and otherwise: give one`);
    d[before] = d[now];
    delete d[now];
  }
  const reads = r.strings(d, "reads", "capabilities.");
  const uses = r.strings(d, "uses", "capabilities."); // (1.32) the other apps of its group it uses as itself
  uses.forEach((name, i) => {
    if (!NAME.test(name)) r.fail(`capabilities.uses[${i}]`, `${strRepr(name)}: an app's name`);
  });
  const flag = (k: string): boolean => r.flag(d, k, "capabilities.");
  const caps: Capabilities = {
    native_view: flag("native_view"),
    reads,
    uses,
    files: flag("files"),
    commands: flag("commands"),
    message_agents: flag("message_agents"),
    transcript: flag("transcript"),
    edit_guard: flag("edit_guard"),
    docs: flag("docs"),
    actors: flag("actors"),
    notify: flag("notify"),
    message_actors: flag("message_actors"),
    context: flag("context"),
    // (1.6) NEWER_FLAGS
    processes: flag("processes"),
    machines: flag("machines"),
    agent_files: flag("agent_files"),
    chat: flag("chat"),
    // the system tier's after `chat` (SYSTEM_TIER_LATER)
    home: flag("home"),
    organize: flag("organize"),
    regroup: flag("regroup"),
    layout: flag("layout"),
    config: flag("config"),
    manage_apps: flag("manage_apps"),
    notifications: flag("notifications"),
    coordinate: flag("coordinate"),
    contributions: flag("contributions"),
  };
  return caps;
}
