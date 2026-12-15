// An app's manifest read: app.toml's data, checked key by key and rule by rule, into a Manifest (manifest.ts) --
// galaxia_interface's manifest.py's `parse` and its readers, in TypeScript, in the same order (the first thing wrong is
// the one refused, as the Python refuses it: `<file>: <key>: <why>`, word for word). Pure: what the Python reads from
// the app's folder -- the files a manifest names -- is read through `Files`, given (@galaxia/protocol/node's for the
// disk).
//
//   parseManifest(data, folder, {where, files, numbers})   the manifest the TOML's `data` says; with `folder`, the files
//                                                         it names are read from there and must exist
import {
  ACCESS,
  FILE,
  GALAXIA_VERSION,
  INSTANCES,
  keysOf,
  NAME,
  OFFERS,
  NO_TASK,
  ON_TASK,
  onTaskDefault,
  RESERVED,
  SCHEMA,
  TooNewError,
  tooNew,
  WAKES_NEED,
  type Manifest,
  type RemoteLinks,
} from "./manifest.ts";
import {
  get,
  has,
  inside,
  isDict,
  known,
  parseJson,
  patternRefusal,
  readText,
  Reader,
  unique,
  hasBackend,
  type Dict,
  type Disk,
  type Files,
} from "./manifest-reader.ts";
import {
  readBackend,
  readDockAction,
  readCapabilities,
  readContextSource,
  readContributions,
  readExecutor,
  readEvent,
  readHandles,
  readLink,
  readMessage,
  readOwnAgent,
  readPanel,
  readPoller,
  readSetting,
  readTool,
} from "./manifest-tables.ts";
import { join, pyStrip, strRepr, type Numbers } from "./py.ts";
import { parseSchedule } from "./schedules.ts";

export type { Files } from "./manifest-reader.ts";

const TOP = SCHEMA.properties;

/** (1.11) A manifest asking a newer protocol than this one speaks refused as that, first: a key or a value only that
 * protocol knows would else be refused in a reader's words ("not a key here"), never as "update Lighthouse". */
function refuseNewer(data: unknown): void {
  if (!isDict(data)) return;
  const text = (v: unknown) => (typeof v === "string" ? v : "");
  const why = tooNew({
    galaxia: text(data.lighthouse) || text(data.galaxia),
    label: text(data.label) || text(data.name) || FILE,
  });
  if (why) throw new TooNewError(why);
}

export interface ParseOptions {
  /** What a refusal names first: the file (default "app.toml"; loadManifest's, its path). */
  where?: string;
  /** How the files it names are read from `folder`: needed with one. */
  files?: Files;
  /** How the data's numbers are told apart, for what a refusal says of one (py.ts): "bigint" for TOML as smol-toml
   * parses it with `integersAsBigInt: true` (as loadManifest does); "number" (the default) for JSON's. */
  numbers?: Numbers;
}

/** The manifest the TOML's `data` says. With `folder`, the files it names are read from there (through
 * `options.files`) and must exist. Throws a ManifestError: `<where>: <key>: <why>` -- or, its `galaxia` asking a newer
 * protocol, a TooNewError in `tooNew`'s words, before anything else of it is read (1.11). */
export function parseManifest(data: unknown, folder: string | null = null, options: ParseOptions = {}): Manifest {
  refuseNewer(data);
  const r = new Reader(options.where ?? FILE, options.numbers ?? "number");
  if (folder !== null && !options.files)
    throw new TypeError("parseManifest: a folder's files are read through `files`");
  const disk: Disk = folder === null ? null : { folder, files: options.files! };
  known(r, data, "", keysOf(SCHEMA));
  const name = r.string(data, "name");
  if (!NAME.test(name))
    r.fail("name", `${strRepr(name)}: lowercase letters, digits and _, starting with a letter, at most 24`);
  if (RESERVED.includes(name))
    r.fail("name", `${strRepr(name)} is the platform's own, for its tools and links (${RESERVED.join(", ")})`);
  const instances = r.string(data, "instances", "one");
  if (!INSTANCES.includes(instances)) r.fail("instances", `${strRepr(instances)}: one of ${INSTANCES.join(", ")}`);

  if (has(data, "access") && has(data, "offer")) r.fail("offer", "the older name of `access`: give one of them");
  let access: string;
  if (has(data, "offer")) {
    const offer = r.string(data, "offer");
    if (!has(OFFERS, offer))
      r.fail("offer", `${strRepr(offer)}: one of ${Object.keys(OFFERS).join(", ")} (the older name of \`access\`)`);
    access = OFFERS[offer];
  } else {
    access = r.string(data, "access", "task");
    if (!ACCESS.includes(access)) r.fail("access", `${strRepr(access)}: one of ${ACCESS.join(", ")}`);
  }
  const onTask = r.string(data, "on_task", onTaskDefault(access));
  if (!ON_TASK.includes(onTask)) r.fail("on_task", `${strRepr(onTask)}: one of ${ON_TASK.join(", ")}`);
  if (onTask === "join" && NO_TASK.includes(access))
    r.fail(
      "on_task",
      `"join": an app every agent ${access === "group" ? "of its group " : ""}may use (access "${access}") is in no ` +
        "task -- folder or no",
    );
  const exact = r.flag(data, "exact_tool_names"); // (1.14) its tools named as written: first party alone
  const agentData = get(data, "agent", {});
  known(r, agentData, "agent.", keysOf(TOP.agent));
  if (has(agentData, "offered") && has(agentData, "start"))
    r.fail("agent.start", "the older name of `agent.offered`: give one of them");
  const offered = r.flag(agentData, has(agentData, "offered") ? "offered" : "start", "agent.");
  const agent = { offered, name: r.string(agentData, "name", "{app} · {folder}", "agent.") };
  const agents = r.tables(data, "agents").map((x, i) => readOwnAgent(r, i, x)); // (1.17)
  const askedData = get(data, "asked", {});
  known(r, askedData, "asked.", keysOf(TOP.asked));
  const when = r.string(askedData, "when", "", "asked."),
    pattern = r.string(askedData, "pattern", "", "asked."),
    otherwise = r.string(askedData, "otherwise", "", "asked.");
  const asked = { when, pattern, otherwise };
  if (pattern) {
    const why = patternRefusal(pattern);
    if (why) r.fail("asked.pattern", `not a regular expression: ${why}`);
  }
  const mark = r.string(data, "mark", "") || null;
  if (mark && disk) {
    inside(r, disk, mark, "mark");
    if (!disk.files.isFile(join(disk.folder, mark))) r.fail("mark", `${mark}: no such file`);
  }
  let instructions = r.string(data, "instructions", "");
  const ifile = r.string(data, "instructions_file", "");
  if (instructions && ifile) r.fail("instructions_file", "give the instructions inline or in a file, not both");
  if (ifile && disk) instructions = readText(r, disk, ifile, "instructions_file");

  const backend = readBackend(r, get(data, "backend", {}));
  const [panel, compact, popups, slot] = readPanel(r, get(data, "panel"), disk);
  const listed: Dict[] = [...r.tables(data, "tools")];
  const tfile = r.string(data, "tools_file", "");
  if (tfile && disk) {
    // tools written by a build: a JSON list of [[tools]]' tables
    let got: unknown;
    try {
      got = parseJson(readText(r, disk, tfile, "tools_file"), r.numbers);
    } catch (e) {
      r.fail("tools_file", `${tfile}: not JSON (${(e as Error).message})`);
    }
    if (!Array.isArray(got) || !got.every(isDict))
      r.fail("tools_file", `${tfile}: a JSON list of tools, each {name, description, input_schema, handled_by}`);
    listed.push(...(got as Dict[]));
  }
  const tools = listed.map((t, i) => readTool(r, name, i, t, exact, access));
  const seen = new Set<string>();
  for (const [i, t] of tools.entries()) {
    if (seen.has(t.name)) r.fail(`tools[${i}].name`, `${strRepr(t.name)} twice`);
    seen.add(t.name);
    if (t.respond && t.handled_by === "backend" && !hasBackend(backend))
      r.fail(`tools[${i}].handled_by`, '"backend", but the app has no [backend]');
    if (t.respond && t.handled_by === "panel" && panel === null)
      r.fail(`tools[${i}].handled_by`, '"panel", but the app has no [panel]');
  }
  const events = r.tables(data, "events").map((e, i) => readEvent(r, name, i, e));
  if (!unique(events.map((e) => e.name))) r.fail("events", "an event type named twice");
  const pollers = r.tables(data, "pollers").map((p, i) => readPoller(r, i, p, disk));
  if (!unique(pollers.map((p) => p.name))) r.fail("pollers", "a poller named twice");
  const source = readContextSource(r, get(data, "context_source"), disk, data);
  const executor = readExecutor(r, data);
  const handles = r.tables(data, "handles").map((h, i) => readHandles(r, i, h));
  if (handles.length && panel === null) r.fail("handles", "an app handles intents in its panel, and it has no [panel]");
  const links = r.tables(data, "links").map((k, i) => readLink(r, i, k));
  if (!unique(links.map((k) => k.form))) r.fail("links", "a form given twice");
  if (links.length && panel === null) r.fail("links", "an app opens links in its panel, and it has no [panel]");
  const remoteLinks = has(data, "remote_links") ? r.string(data, "remote_links") : undefined;
  const remotePolicies: readonly string[] = TOP.remote_links.enum;
  if (remoteLinks !== undefined && !remotePolicies.includes(remoteLinks))
    r.fail("remote_links", `${strRepr(remoteLinks)}: one of ${remotePolicies.join(", ")}`);
  if (remoteLinks === "local-new" && instances !== "many")
    r.fail("remote_links", 'a new instance requires instances = "many"');
  const dockActions = r.tables(data, "dock_actions").map((d, i) => readDockAction(r, i, d, links, instances));
  if (dockActions.length && (panel === null || slot !== "panel"))
    r.fail("dock_actions", "an app needs a regular [panel] to appear in the Dock");
  if (!unique(dockActions.map((action) => action.label))) r.fail("dock_actions", "a label given twice");
  const schedules = r
    .tables(data, "schedules")
    .map((s, i) => parseSchedule(s, i, (key, why) => r.fail(key, why), r.numbers));
  if (!unique(schedules.map((s) => s.name))) r.fail("schedules", "a schedule named twice");
  if (schedules.length && !hasBackend(backend))
    r.fail("schedules", "a schedule runs its backend, and the app has no [backend]");
  const replaces = r.strings(data, "replaces");
  for (const [i, gone] of replaces.entries())
    if (!NAME.test(gone) || gone === name) r.fail(`replaces[${i}]`, `${strRepr(gone)}: another app's name`);
  if (replaces.length && !hasBackend(backend))
    r.fail("replaces", "its backend says which instances it takes over, and the app has no [backend]");
  const named = r.string(data, "galaxia", "");
  if (named && !GALAXIA_VERSION.test(named))
    r.fail("galaxia", `${strRepr(named)}: the protocol version it needs, "<major>.<minor>" ("1.0")`);
  const lighthouse = r.string(data, "lighthouse", ""); // (1.26) the same key, by its name since the rename to Lighthouse
  if (lighthouse && !GALAXIA_VERSION.test(lighthouse))
    r.fail("lighthouse", `${strRepr(lighthouse)}: the protocol version it needs, "<major>.<minor>" ("1.0")`);
  if (lighthouse && named && lighthouse !== named)
    r.fail("lighthouse", `${strRepr(lighthouse)}, and galaxia ${strRepr(named)}: one version, by either key`);
  const galaxia = lighthouse || named;
  const settings = r.tables(data, "settings").map((x, i) => readSetting(r, i, x));
  if (!unique(settings.map((x) => x.name))) r.fail("settings", "a setting named twice");
  const [commands, menus, badges, status] = readContributions(r, data, backend);
  const messages = r.tables(data, "messages").map((x, i) => readMessage(r, i, x));
  if (!unique(messages.map((x) => x.kind))) r.fail("messages", "a message's kind named twice");
  // (what the Python reads as it makes the Manifest, in its order)
  const label = r.string(data, "label", name),
    version = r.string(data, "version", "0"),
    description = r.string(data, "description", "");
  const capabilities = readCapabilities(r, get(data, "capabilities", {}));
  for (const [i, x] of messages.entries())
    if (x.wakes && !capabilities.message_agents) r.fail(`messages[${i}].wakes`, WAKES_NEED);
  const folded = pyStrip(r.string(data, "folded", ""));
  return {
    name,
    label,
    version,
    description,
    instances,
    access,
    on_task: onTask,
    exact_tool_names: exact,
    instructions,
    agent,
    agents,
    asked,
    messages,
    mark,
    backend,
    panel,
    compact,
    popups,
    tools,
    events,
    pollers,
    context_source: source,
    executor,
    handles,
    links,
    ...(remoteLinks === undefined ? {} : { remote_links: remoteLinks as RemoteLinks }),
    dock_actions: dockActions,
    schedules,
    capabilities,
    folder,
    replaces,
    galaxia,
    folded,
    settings,
    slot,
    commands,
    menus,
    badges,
    status,
  };
}
