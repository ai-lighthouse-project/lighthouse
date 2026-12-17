// Links to things in apps (DESIGN.md, "5d. Links"): `ag://<app>/<path>[?instance=<id>][#<part>]` -- a page of Notes, a
// message in Slack, a line of a file -- which an agent writes in a reply as markdown, `[its name](ag://notes/page/x)`,
// and the user clicks to open it there. The page opens the app's panel (the instance the link names, else the one the
// agent who wrote it is attached to, else the gatherer's) and hands it the link (the panel kit's
// `lighthouse.links.onOpen`); the panel goes there. A click calls no tool, attaches no agent and is no event: the user only
// opens something. lighthouse_interface's links.py, in TypeScript, rule by rule; the interface's vectors (wire.json's
// "links") pin both (links.test.ts).
//
// An app says which paths it takes in its manifest's [[links]], each a `form` -- segments split by "/", each a word, or
// a `<name>` standing for one segment, or a last `<name...>` for the rest of the path -- and what agents are told of it
// (`about`). An app that shows files takes FILE_FORM; the page opens a file's path an agent writes with no app named (a
// plain `[a.py](src/a.py#L3)`) in one of them -- the one whose FILE_FORM says `paths`, if one does (the Files app's).
// Only a path matching one of its forms is opened; the `<name>` segments are handed to the panel, decoded, as
// `values`. `#<part>` (a line of a page, a line of a file) is the app's to read, and `about` says what it takes.
//
//   Link                         one of an app's forms: `form`, `about`, and matchLink(link, path) -> its values, else
//                                null
//   Href                         an `ag://` link read: app, path (as written, %-encoded), part, instance
//   parseHref(href)              an `ag://` link -> Href, else null (another scheme, or not a link to an app)
//   href(app, path, part, instance)   the link to it
//   linkForm(text, about, paths) a form, its pattern compiled: throws saying what is wrong with it
//   linksTold(manifest)          what agents are told of an app's links, after its own instructions
//
// A LINK TO AN ACTOR, `ag://actors/<id>` -- which an agent writes to point at another one, `[the parser's
// actor](ag://actors/8a8c9673-…)` -- names no app: `actors` is the platform's own (manifest.schema.json's reserved names,
// as its actors_* tools are), and the page opens it as a click on the actor's row in the list does: its Chat. The id is
// the actor's, or its first characters (ACTOR_ID: 8 at least), one segment, no `?instance=`; a #part is read past.
//
//   actorId(href)                the id an `ag://actors/<id>` link names, else null
//   actorHref(id)                the link to that actor
//
// A LINK TO AN APP'S PANE, `ag://<app>?instance=<id>` -- an instance named, no path: that instance shown as it is, asked
// nothing (an app need list no form for it) -- is how an agent points the user to an app, "sign in in this Browser".
// Agents are told it once, for every app (the platform's agents/told.ts), and the instances' answers hand it ready.
//
//   paneHref(app, instance)      the link to that instance's pane
//
// A LINK TO A FOLDER OF THE LIST, `ag://platform/folder/<path>` -- `platform` is the platform's own, as `actors` is --
// names the folder by its path from the list's top, each folder's name a segment, %-encoded (a name holds no "/"). The
// page shows it in the list as a click on it does: opened, with the folders it is in, brought into view.
//
//   folderPath(href)             the names of the folders, from the list's top, such a link names, else null
//   folderHref(path)             the link to the folder at `path` ("Work/Plots": its names from the list's top, by "/")
//
// The page's side is frontend/compositor/src/features/apps/links.ts, the panel's frontend/packages/kit/src/lighthouse.js
// (`lighthouse.links.onOpen`): the same rules.
import { cpLength, parseQs, pyRe, pyRepr, pyStrip, quote, strRepr, unquote } from "./py.ts";

export const SCHEME = "ag";
/** A file, by its absolute path (its first "/" left out); `#L<line>` for a line. */
export const FILE_FORM = "file/<path...>";
/** A form's segments: a word ("page"), a `<name>` (one segment), or a last `<name...>` (the rest of the path). */
export const WORD = pyRe("^[A-Za-z0-9._~-]+$");
export const VALUE = pyRe("^<([a-z][a-z0-9_]{0,31})(\\.\\.\\.)?>$");
const HREF = pyRe("^ag://([a-z][a-z0-9_]{0,23})(?:/([^?#]*))?(?:\\?([^#]*))?(?:#(.*))?$", "s");
export const ABOUT_CHARS = 400;

/** One of an app's [[links]]: its `form` ("page/<id>") and what agents are told of it; `paths`, FILE_FORM only: a
 * file's path written with no app named opens here. Its pattern and its values' names, as `linkForm` compiles them. */
export interface Link {
  readonly form: string;
  readonly about: string;
  readonly paths: boolean;
  readonly pattern: RegExp;
  readonly names: readonly string[];
}

/** The values of a path (as in a link: %-encoded) of this form, decoded; null: not of this form. */
export function matchLink(link: Link, path: string): Record<string, string> | null {
  const m = link.pattern.exec(path || "");
  if (!m) return null;
  const out: Record<string, string> = {};
  for (const [i, name] of link.names.entries()) {
    const v = unquote(m[i + 1]);
    if (!v || v.includes("\u0000")) return null;
    out[name] = v;
  }
  return out;
}

/** re.escape(s), of a word: its characters special to a pattern escaped (no others: Unicode mode refuses them). */
const escape = (s: string): string => s.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

/** The Link of a form, its pattern compiled; throws an Error saying what is wrong with it. */
export function linkForm(text: string, about = "", paths = false): Link {
  if (typeof text !== "string" || text.split("/").includes(""))
    throw new Error(`${pyRepr(text)}: segments split by "/", none empty, no "/" at either end`);
  const parts = text.split("/"),
    names: string[] = [],
    out: string[] = [];
  for (const [i, s] of parts.entries()) {
    const v = VALUE.exec(s);
    if (v) {
      if (names.includes(v[1])) throw new Error(`${strRepr(text)}: <${v[1]}> twice`);
      if (v[2] && i !== parts.length - 1)
        throw new Error(`${strRepr(text)}: <${v[1]}...> takes the rest of the path, so it comes last`);
      names.push(v[1]);
      out.push(v[2] ? "(.+)" : "([^/]+)");
    } else if (WORD.test(s)) out.push(escape(s));
    else throw new Error(`${strRepr(text)}: ${strRepr(s)} is neither a word (letters, digits, . _ ~ -) nor a <name>`);
  }
  if (cpLength(about) > ABOUT_CHARS) throw new Error(`about: at most ${ABOUT_CHARS} characters`);
  if (paths && text !== FILE_FORM)
    throw new Error(`paths: for ${strRepr(FILE_FORM)} only, the form a file's path is opened by`);
  return { form: text, about, paths, pattern: pyRe(`^${out.join("/")}$`, "s"), names };
}

/** An `ag://` link read: the app it names, its path (%-encoded, as written), its #part (decoded) and the instance its
 * `?instance=` names ("": none). */
export interface Href {
  readonly app: string;
  readonly path: string;
  readonly part: string;
  readonly instance: string;
}

/** An `ag://<app>/<path>[?instance=<id>][#<part>]` link, read; null if `text` isn't one. */
export function parseHref(text: string | null | undefined): Href | null {
  const m = HREF.exec(pyStrip(text || ""));
  if (!m) return null;
  const query = parseQs(m[3] || "");
  return { app: m[1], path: m[2] || "", part: unquote(m[4] || ""), instance: (query.instance || [""])[0] };
}

/** The link to `path` (its segments as they are: each %-encoded here) in `app`; with a #part, and the instance. */
export function href(app: string, path: string, part = "", instance = ""): string {
  const segs = String(path)
    .split("/")
    .map((s) => quote(s))
    .join("/");
  const q = instance ? `?instance=${quote(instance)}` : "";
  return `${SCHEME}://${app}/${segs}${q}${part ? `#${quote(part)}` : ""}`;
}

/** Links to agents: `ag://agents/<id>` (no app's: the platform's own) -- and `ag://actors/<id>`, as links were
 * written before the rename (DESIGN.md, "Agent, not actor"), the same. */
export const AGENTS = "agents";
export const ACTORS = "actors";
/** Whether a link's app is the platform's links to agents: `agents`, or `actors` as before. */
export const isAgentsLink = (app: string): boolean => app === AGENTS || app === ACTORS;
/** An actor's id, or its first characters: 8 at least. */
export const ACTOR_ID = /^[A-Za-z0-9._~-]{8,128}$/;

/** The id (or first characters of one) an `ag://agents/<id>` link (or `ag://actors/<id>`) names; null if `text`
 * isn't such a link. */
export function actorId(text: string | null | undefined): string | null {
  const h = parseHref(text);
  if (!h || !isAgentsLink(h.app) || h.instance) return null;
  const v = unquote(h.path);
  return ACTOR_ID.test(v) ? v : null;
}

/** The link to the agent `id` names (its id, or its first characters). */
export function actorHref(id: string): string {
  return href(AGENTS, id);
}

/** The link to the pane of `app`'s instance `instance`: shown as it is, asked nothing. */
export function paneHref(app: string, instance: string): string {
  return `${SCHEME}://${app}?instance=${quote(instance)}`;
}

/** Links to the platform's own places: `ag://platform/folder/<path>` (no app's). */
export const PLATFORM = "platform";
export const FOLDER = "folder";

/** The names of the folders, from the list's top, an `ag://platform/folder/<path>` link names (each decoded); null if
 * `text` isn't such a link -- or names no folder: a name empty, or holding "/" or NUL. */
export function folderPath(text: string | null | undefined): string[] | null {
  const h = parseHref(text);
  if (!h || h.app !== PLATFORM || h.instance) return null;
  const segs = h.path.split("/");
  if (segs.length < 2 || segs[0] !== FOLDER) return null;
  const names = segs.slice(1).map((s) => unquote(s));
  return names.some((n) => !n || n.includes("/") || n.includes("\u0000")) ? null : names;
}

/** The link to the folder at `path`: its names from the list's top, by "/" ("Work/Plots"). */
export function folderHref(path: string): string {
  return href(PLATFORM, `${FOLDER}/${String(path).replace(/^\/+|\/+$/g, "")}`);
}

/** What `linksTold` reads of a manifest. */
export interface Linked {
  readonly name: string;
  readonly label: string;
  readonly instances: string;
  readonly links: readonly Link[];
}

/** What agents are told of a manifest's links (after its instructions): how to write one in a reply, and its forms.
 * "": it takes none. */
export function linksTold(m: Linked): string {
  if (!m.links.length) return "";
  const lines = [
    `Links: whenever you refer to one of these in a reply (or in another app), link it -- ` +
      `\`[its name](ag://${m.name}/${m.links[0].form}?instance=<its id>)\`, in one of these forms -- so the user ` +
      `opens it in ${m.label} with a click, rather than looking for it:`,
    ...m.links.map((k) => `- \`ag://${m.name}/${k.form}\`` + (k.about ? `: ${k.about}` : "")),
  ];
  const unit = ({ "per-folder": "folder", "per-checkout": "checkout", "per-repository": "repository" } as const)[
    m.instances as "per-folder" | "per-checkout" | "per-repository"
  ] as string | undefined;
  const machine = "`local` (where you run), or a Lighthouse or machine by its name";
  const fresh =
    m.instances === "many"
      ? ` For a new ${m.label} instead, \`?new=1&machine=<machine>\`: ${machine}.`
      : unit
        ? ` For one on a machine instead, \`?new=1&machine=<machine>\`: ${machine} -- a new ${m.label}, or the one ` +
          `open there for that ${unit} (${m.label} keeps one per ${unit}).`
        : "";
  lines.push(
    `Each link names its ${m.label}: \`?instance=<its id>\` before any #, the id apps_mine gives.${fresh} ` +
      `A link that names neither opens nothing.`,
  );
  return lines.join("\n");
}
