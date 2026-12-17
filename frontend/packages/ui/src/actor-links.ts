// LINKS TO ACTORS in a message drawn (md.ts's box): an agent's `[words](ag://actors/<id>)` -- md.ts marks it
// .ag-link.ag-actor, its id in data-actor -- and an actor's id its words name bare (a whole id, or its first 8 or more
// characters, as `lighthouse actors` and the actors_* tools name actors), made such a link where it names one actor the
// panel knows, and not in a block of code. Each drawn with the actor's avatar before its words (the mark an app's link
// has: --ag-mark) and its name, id, group and status on hover; words that are only the actor's id -- a bare id, a span
// of inline code that is only one, a link's words -- show its name instead (an id in a longer span of code, a command
// say, or in a link's longer words, is kept as written: copied, it still says the id). The page opens one as a click
// on the actor's row in the list does (the compositor's features/layout/pane-links.ts, openActorLink).
//
// What a panel knows of the actors it is told (setActors: the panel's ui.all_actors), and drawn again when they change
// (actorsChanged; onActors and actorsVersion for a view to follow): linkActors, on a box drawn, after its HTML is set.
import { avatarSrc } from "./stage/model";

/** What a link to an agent starts with (the protocol's links.ts: `ag://agents/<id>`). */
export const ACTORS_SCHEME = "ag://agents/";
/** A link to an agent: its id, as written (an id, or its first characters: 8 at least, one segment) -- `ag://agents/`,
 * or `ag://actors/` as written before the rename. */
export const ACTOR_LINK = /^ag:\/\/(?:agents|actors)\/([A-Za-z0-9._~-]{8,128})(?:[#]|$)/;

/** An actor as a link to it is drawn: its id (channel), name, avatar, group and status, as the panel is told them. */
export interface KnownActor {
  channel: string;
  name?: string | null;
  avatar?: string | null;
  group?: string | null;
  status?: string | null;
  /** its role: a coordinator agent's ("coordinator") avatar drawn in its hexagon, as every view draws it (avatarSrc) */
  role?: string | null;
}

let known: () => readonly KnownActor[] = () => [];
let version = 0;
const listeners = new Set<() => void>();

/** Where the actors are read from, from now (a panel's: ui.all_actors'); its links drawn again. */
export function setActors(read: () => readonly KnownActor[]): void {
  known = read;
  actorsChanged();
}
/** The actors changed: every view following them told (onActors) to draw its links again. */
export function actorsChanged(): void {
  version++;
  for (const l of [...listeners]) l();
}
/** `l` called each time the actors change, from now; what it returns stops that. */
export function onActors(l: () => void): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}
/** How many times the actors have changed: a view's snapshot of them (useSyncExternalStore's). */
export const actorsVersion = (): number => version;

/** The actor an id names: the one whose id it is, else the one alone whose id starts with it. Case is not read. */
export function actorNamed(id: string): KnownActor | null {
  const want = id.toLowerCase();
  let start: KnownActor | null = null,
    starts = 0;
  for (const a of known()) {
    const c = String(a.channel || "").toLowerCase();
    if (c === want) return a;
    if (want.length >= 8 && c.startsWith(want) && start?.channel !== a.channel) {
      start = a;
      starts++;
    }
  }
  return starts === 1 ? start : null;
}

// An actor's id as its words name it bare: a whole one (a UUID) or its first characters (hex, 8 at least), not part
// of a longer word.
const BARE = /(?<![\w-])(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{8,32})(?![\w-])/gi;
const HAS_BARE = new RegExp(BARE.source, "i"); // (BARE's own .test would move its lastIndex)
// Where a bare id is left as words: in a link already, a block of code, math.
const NOT_IN = "a, pre, .katex, .proposed-plan .pp-head, script, style";

/** The links to actors in `box` (a message drawn) drawn: each bare id of an actor known made a link to it first. */
export function linkActors(box: HTMLElement): void {
  if (known().length) linkBare(box);
  for (const a of box.querySelectorAll<HTMLAnchorElement>("a.ag-actor")) drawLink(a);
}

function linkBare(box: HTMLElement): void {
  const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) =>
      n.parentElement?.closest(NOT_IN) || !HAS_BARE.test(n.nodeValue || "")
        ? NodeFilter.FILTER_REJECT
        : NodeFilter.FILTER_ACCEPT,
  });
  const texts: Text[] = [];
  for (let n = walk.nextNode(); n; n = walk.nextNode()) texts.push(n as Text);
  for (const t of texts) {
    const s = t.nodeValue || "",
      out: Node[] = [];
    let at = 0,
      any = false;
    for (const m of s.matchAll(BARE)) {
      const who = actorNamed(m[0]);
      if (!who) continue;
      const a = bareLink(m[0]);
      const code = t.parentElement;
      if (code?.tagName === "CODE" && code.childNodes.length === 1 && s.trim() === m[0]) {
        code.replaceWith(a); // inline code that is only the id: the link in its place, its name read as the words are
        break;
      }
      if (m.index > at) out.push(document.createTextNode(s.slice(at, m.index)));
      out.push(a);
      at = m.index + m[0].length;
      any = true;
    }
    if (!any) continue;
    if (at < s.length) out.push(document.createTextNode(s.slice(at)));
    t.replaceWith(...out);
  }
}

function bareLink(id: string): HTMLAnchorElement {
  const a = document.createElement("a");
  a.href = `${ACTORS_SCHEME}${id}`;
  a.className = "ag-link ag-actor ag-bare";
  a.dataset.actor = id;
  a.textContent = id;
  return a;
}

// A link named: its words as written, put back before it is drawn again (the actor renamed, or no longer known).
const written = new WeakMap<HTMLAnchorElement, Node[]>();

/** One link to an actor drawn as the actor is now: its avatar, its name, id, group and status on hover, its name for
 * words that are only its id (not in a longer span of code); an actor not known, its words as written. */
function drawLink(a: HTMLAnchorElement): void {
  const id = a.dataset.actor || ACTOR_LINK.exec(a.getAttribute("href") || "")?.[1] || "";
  const who = id ? actorNamed(id) : null;
  const words = written.get(a);
  if (words) {
    a.replaceChildren(...words);
    written.delete(a);
  }
  a.classList.toggle("ag-unknown", !who);
  a.classList.toggle("ag-no-mark", !who || !avatarSrc(who));
  if (!who) {
    a.style.removeProperty("--ag-mark");
    a.title = `No agent ${id} here`;
    return;
  }
  const src = avatarSrc(who); // (in its frame: a coordinator agent's hexagon)
  if (src) a.style.setProperty("--ag-mark", `url("${src}")`);
  else a.style.removeProperty("--ag-mark");
  const name = (who.name || "").trim();
  a.title = [
    name ? `${name} · ${who.channel.slice(0, 8)}` : who.channel,
    who.group ? `in ${who.group}` : "",
    who.status || "",
  ]
    .filter(Boolean)
    .join(" · ");
  const said = (a.textContent || "").trim();
  const onlyId = said.length >= 8 && who.channel.toLowerCase().startsWith(said.toLowerCase());
  const code = a.closest("code");
  if (name && onlyId && !(code && (code.textContent || "").trim() !== said)) {
    written.set(a, [...a.childNodes]);
    a.textContent = name;
  }
}
