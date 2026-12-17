// How Chat shows an artifact -- what an agent made for the user to look at (the agent layer's finders, the view's
// `artifacts`: @lighthouse/turns' artifacts.ts) -- by its kind: what it is called, its icon, and where a click takes the
// user. A kind with no display here is shown by its title, opened by its link where it has one (FALLBACK).
//
//   displayOf(kind)   its display: DISPLAYS', else FALLBACK
//   titleOf(a)        what a card names it: its title, else the display's own words for one with none
//   hrefOf(a)         where a click on its card goes: a link the page opens (Chat's link handler, frame/links.ts: a web
//                     link opens in a Browser in the actor's task), or null -- the display opens it itself (`open`), or
//                     there is nothing to open (deleted, its link gone)
//
// A new kind is one more entry in DISPLAYS, beside its finder in the agent layer.
import { showTurn, talkNow } from "../pull";
import type { Artifact } from "../types";

export interface ArtifactDisplay {
  /** what one is called, as a word on its card */
  word: string;
  /** its icon: a stroke path in a 16x16 box (@lighthouse/ui's StrokeIcon) */
  icon: string;
  /** what a card names one whose source named none */
  untitled: string;
  /** where a click on its card goes: a link the page opens; none, `open` */
  href?(a: Artifact): string | null;
  /** what a click does, where it goes nowhere a link can (an html page: to where its reply draws it), in the
   * conversation of `actor`, the actor whose artifact it is (null: not known where its card is) */
  open?(a: Artifact, actor: string | null): void;
}

/** A page's or a doc's link, where its artifact names one (a web link): the page opens it in a Browser. */
const urlOf = (a: Artifact): string | null => {
  const url = a.show?.url;
  return typeof url === "string" && /^https?:\/\//i.test(url) ? url : null;
};

/** What a card says was done to it, beside its kind's word ("" for made: its kind's word says it). */
export const ACTIONS: Record<string, string> = { made: "", changed: "Updated", deleted: "Deleted" };

const ICON = {
  page: "M4 1.5h5.5L12.5 4.5V14.5H4Z M9.5 1.5V4.5H12.5 M6 8h4.5 M6 10.5h4.5",
  doc: "M3.5 2.5h9 M3.5 5.5h9 M3.5 8.5h9 M3.5 11.5h6",
  chart: "M2 14.5h12.5 M4 12V8 M7 12V4 M10 12V9.5 M13 12V6",
  thing: "M2.5 2.5h11v11h-11Z M2.5 6.5h11",
} as const;

/** Where a live page in the conversation is, by its artifact's key (the agent layer's: "html:" and the first 16 hex of
 * its source's SHA-1): its block, drawn where its reply is shown; null, not drawn now (a turn not loaded, folded). */
export async function liveBlockOf(a: Artifact, root: ParentNode = document): Promise<HTMLElement | null> {
  const want = a.key.replace(/^html:/, "");
  for (const b of root.querySelectorAll<HTMLElement>(".md-html[data-html]")) {
    const source = decodeURIComponent(b.dataset.html || "");
    const hash = await crypto.subtle.digest("SHA-1", new TextEncoder().encode(source));
    const hex = [...new Uint8Array(hash)].map((x) => x.toString(16).padStart(2, "0")).join("");
    if (hex.startsWith(want)) return b;
  }
  return null;
}

/** An html page opened, in actor `actor`'s conversation: scrolled to and flashed, the reply it is in unfolded. Hidden --
 * its turn not drawn (before the latest few), folded, or its message among the earlier ones behind the turn's + -- its
 * turn shown whole first (pull.ts's showTurn), and then, not there yet, its earlier messages too. Not found even so: the
 * turn it was said in, where drawn. */
async function toLivePage(a: Artifact, actor: string | null): Promise<void> {
  const n = a.n ?? null,
    talk = actor ? talkNow(actor) : null;
  let block = await liveBlockOf(a, talk ?? document),
    turn: HTMLElement | null = null;
  for (const all of [false, true]) {
    if (block || !actor || n === null) break;
    turn = await showTurn(actor, n, all);
    if (turn) block = await liveBlockOf(a, turn);
  }
  const at = block ?? turn ?? (n !== null ? (talk ?? document).querySelector<HTMLElement>(`#fl-turn-${n}`) : null);
  if (!at) return;
  for (let d = at.closest("details"); d; d = d.parentElement?.closest("details") ?? null) d.open = true;
  at.scrollIntoView({ block: "center", behavior: "smooth" });
  at.classList.remove("art-flash");
  void at.offsetWidth; // (the flash again, if it was just flashed)
  at.classList.add("art-flash");
}

export const DISPLAYS: Record<string, ArtifactDisplay> = {
  page: { word: "Page", icon: ICON.page, untitled: "A page", href: urlOf },
  doc: { word: "Doc", icon: ICON.doc, untitled: "A doc", href: urlOf },
  html: {
    word: "Visualization",
    icon: ICON.chart,
    untitled: "A visualization",
    open: (a, actor) => void toLivePage(a, actor),
  },
};

export const FALLBACK: ArtifactDisplay = { word: "Artifact", icon: ICON.thing, untitled: "An artifact", href: urlOf };

export const displayOf = (kind: string): ArtifactDisplay => DISPLAYS[kind] ?? FALLBACK;

export const titleOf = (a: Artifact): string => a.title || displayOf(a.kind).untitled;

export function hrefOf(a: Artifact): string | null {
  const d = displayOf(a.kind);
  return d.href ? d.href(a) : null;
}
