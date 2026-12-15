// Markdown, as the page draws a message: marked (GFM) and DOMPurify, the vendored scripts index.html loads before the
// page (window.marked, window.DOMPurify); raw HTML in a message shown as the agent wrote it, not rendered -- but for a
// few bare tags that only shape text (rawHtml: <br>, <details>, <summary>, <kbd>, <sub>, <sup>); strikethrough only
// between double tildes (a single ~ is "about"); a GitHub alert (`> [!NOTE]`) drawn as a callout; links
// opening apart, a link to something in an app (`ag://<app>/...`, features/apps/links.ts) kept and marked with the app's
// mark (.ag-link: the page opens it there, src/features/layout/pane-links.ts) -- a link to an actor
// (`ag://actors/<id>`), and an actor's id named bare, with the actor's avatar instead (actor-links.ts), a link to a folder
// of the list (`ag://platform/folder/<path>`) with a folder's (FOLDER_MARK); a picture of a
// file an agent wrote, and a path in inline code, drawn from the agent's machine (file-refs.ts); fenced code
// coloured (codeFence) -- a diagram drawn in text kept whole, and a Mermaid one drawn (diagrams.ts); a ```html one
// marked, to be drawn live where an agent's reply asks (html-blocks.ts); LaTeX math drawn
// by KaTeX (tex.ts). And a block a harness's model writes in a reply that its own
// terminal draws apart (harness_kit's `reply_block`), drawn as a card. Without the vendored scripts, the text as it is.
import { ACTOR_LINK, linkActors } from "./actor-links";
import { drawDiagrams, mermaidFence } from "./diagrams";
import { drawFiles } from "./file-refs";
import { htmlFence, isLiveHtml } from "./html-blocks";
import { escapeHtml } from "./html";
import { codeFence, foldKept } from "./highlight/fence";
import { hasTex, loadTex, mathBlock, onTexLoaded, TEX_PURIFY, texExtensions, texLoaded, typeset } from "./tex";

/** As much of marked and DOMPurify as the page uses. */
/** A token as marked's tokenizers make one. */
interface Token {
  type: string;
  raw: string;
  text: string;
  tokens: unknown[];
}
/** What a tokenizer of marked's is called on: its lexer. */
interface Tokenizing {
  lexer: { inlineTokens(src: string): unknown[]; state: { inLink: boolean } };
}
interface Marked {
  use(options: {
    gfm: boolean;
    breaks: boolean;
    renderer: {
      html: (token: { text: string }) => string;
      code: (token: { text: string; lang?: string; raw?: string }) => string;
    };
    tokenizer: { del: (this: Tokenizing, src: string) => Token | undefined };
    extensions: [...typeof texExtensions, typeof bareAppLink];
  }): void;
  parse(text: string, options?: { breaks: boolean }): string;
}
interface Purify {
  sanitize(
    html: string,
    config?: {
      ALLOWED_URI_REGEXP?: RegExp;
      ADD_TAGS?: string[];
      ADD_ATTR?: string[];
      USE_PROFILES?: { svg?: boolean; svgFilters?: boolean; html?: boolean };
    },
  ): string;
  addHook(hook: "afterSanitizeAttributes", run: (node: Element) => void): void;
}
declare global {
  interface Window {
    marked?: Marked;
    DOMPurify?: Purify;
  }
}

// DOMPurify's own list of the links it keeps (its ALLOWED_URI_REGEXP), `ag://` ones (links to things in apps) and
// `file://` ones: a file's, which the page opens in an app as it does a path (src/features/layout/pane-links.ts's openFileLink)
const URIS =
  /^(?:(?:(?:f|ht)tps?|mailto|tel|callto|sms|cid|xmpp|matrix):|ag:\/\/[a-z]|file:\/\/(?:localhost)?\/|[^a-z]|[a-z+.-]+(?:[^a-z+.\-:]|$))/i;
const APP_LINK = /^ag:\/\/([a-z][a-z0-9_]{0,23})(?:[/?#]|$)/;
// A file's path, as an agent writes one (no scheme, not to a host, not an anchor or query alone), or a file:// link:
// marked data-path, for the page to open in an app that shows files (src/features/layout/pane-links.ts's openFileLink; the rules
// it is read by, features/apps/links.ts's filePath) -- not a link the platform draws itself, as /api/image?…
const FILE_LIKE = /^(?:file:\/\/|(?![a-z][a-z0-9+.-]*:|\/\/|[#?~]))./i;

/** What a link to a folder of the list (`ag://platform/folder/<path>`: the platform's own, no app's) is drawn with, in
 * its app's mark's place: a folder, grey enough for either theme. */
export const FOLDER_MARK =
  "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath fill='%238b8f97' " +
  "d='M1.5 4a1.5 1.5 0 0 1 1.5-1.5h3.2l1.6 1.7H13A1.5 1.5 0 0 1 14.5 5.7v6.3a1.5 1.5 0 0 1-1.5 1.5H3A1.5 1.5 0 0 1 " +
  "1.5 12z'/%3E%3C/svg%3E\")";

/** `s` %-decoded, as written where it isn't. */
const decoded = (s: string): string => {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
};

// RAW HTML in a message is shown as written, escaped -- but for these bare tags (no attribute; `open` on <details>),
// which only shape text where markdown has no way: a line break in a table's cell (<br>), a part folded away
// (<details>, <summary>), a key (<kbd>), a subscript or superscript (<sub>, <sup>). DOMPurify still sanitizes them.
const SHAPING = /<(\/?)(br|details|summary|kbd|sub|sup)(\s+open)?\s*\/?>/gi;

/** Raw HTML (an `html` token's text) as a message shows it: escaped, its shaping tags kept (SHAPING). */
export function rawHtml(text: string): string {
  let out = "",
    at = 0;
  for (const m of text.matchAll(SHAPING)) {
    const [whole, close, name, open] = m,
      tag = name.toLowerCase();
    if ((close && (tag === "br" || open)) || (open && tag !== "details")) continue; // (not one: escaped)
    out += escapeHtml(text.slice(at, m.index)) + `<${close}${tag}${open ? " open" : ""}>`;
    at = m.index + whole.length;
  }
  return out + escapeHtml(text.slice(at));
}

// A GITHUB ALERT: a quote whose first line is `[!NOTE]` (TIP, IMPORTANT, WARNING, CAUTION), as GitHub draws one -- a
// callout headed by its kind, `.md-alert.md-alert-<kind>`. Read off marked's HTML: the quote's first paragraph's start.
const ALERT = /<blockquote>\n?<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*(<\/p>|\n|$)/gi;
const ALERT_TITLE: Readonly<Record<string, string>> = {
  note: "Note",
  tip: "Tip",
  important: "Important",
  warning: "Warning",
  caution: "Caution",
};

/** marked's HTML with each GitHub alert drawn as a callout (ALERT). */
export function alerts(html: string): string {
  return html.replace(ALERT, (_m, kind: string, after: string) => {
    const k = kind.toLowerCase();
    const head = `<blockquote class="md-alert md-alert-${k}"><p class="md-alert-title">${ALERT_TITLE[k]}</p>`;
    return after === "</p>" ? head : `${head}<p>`;
  });
}

// STRIKETHROUGH only between double tildes (`~~gone~~`): GFM's single tilde (`~gone~`) left as written, since agents
// write a single ~ for "about" ("~2x faster (~30% less)").
const DEL = /^~~(?=[^\s~])([\s\S]*?[^\s~])~~(?!~)/;
function del(this: Tokenizing, src: string): Token | undefined {
  const m = DEL.exec(src);
  return m ? { type: "del", raw: m[0], text: m[1], tokens: this.lexer.inlineTokens(m[1]) } : undefined;
}

const bareAppLink = {
  name: "bareAppLink",
  level: "inline" as const,
  start(src: string): number | undefined {
    const i = src.search(/(?<![\w/])ag:\/\/[a-z]/);
    return i < 0 ? undefined : i;
  },
  tokenizer(this: Tokenizing, src: string): { type: string; raw: string } | undefined {
    if (this.lexer.state.inLink) return;
    const raw = /^ag:\/\/[^\s<>"'`[\]()]+/.exec(src)?.[0].replace(/[.,;:!?]+$/, "");
    if (raw && APP_LINK.test(raw)) return { type: "bareAppLink", raw };
  },
  renderer({ raw }: { raw: string }): string {
    const escaped = escapeHtml(raw);
    return `<a href="${escaped}">${escaped}</a>`;
  },
};

let ready: boolean | undefined;
/** Where the apps' marks are served: the platform's origin -- "" on its page; a panel of Lighthouse's own, on its app's
 * origin, names the platform's (setMarkOrigin). */
let markOrigin = "";
export function setMarkOrigin(origin: string): void {
  markOrigin = origin.replace(/\/$/, "");
}

/** marked and DOMPurify set up as the page uses them, once: whether they are there. */
function setUp(): boolean {
  if (ready === undefined) {
    const { marked, DOMPurify } = window;
    ready = !!marked && !!DOMPurify;
    if (marked && DOMPurify) {
      marked.use({
        gfm: true,
        breaks: false,
        renderer: {
          html: ({ text }) => rawHtml(text),
          code: ({ text, lang, raw }) =>
            lang === "math"
              ? mathBlock(text)
              : lang === "mermaid"
                ? mermaidFence(text, raw)
                : isLiveHtml(lang)
                  ? htmlFence(text, raw)
                  : codeFence(text, lang),
        },
        tokenizer: { del },
        extensions: [...texExtensions, bareAppLink],
      });
      DOMPurify.addHook("afterSanitizeAttributes", (n) => {
        if (n.tagName === "IMG") {
          // a picture of a file an agent wrote (`![..](/path/shot.png)`, `~/...`, file://): its path kept, never asked
          // of the page's own origin -- drawn from the agent's machine (file-refs.ts's drawFiles)
          const src = n.getAttribute("src") || "";
          if (FILE_LIKE.test(src) || src.startsWith("~/")) {
            n.setAttribute("data-file", src);
            n.removeAttribute("src");
          }
          return;
        }
        if (n.tagName !== "A") return;
        const app = APP_LINK.exec(n.getAttribute("href") || "");
        if (app && (app[1] === "agents" || app[1] === "actors")) {
          // a link to an actor: opened by the page, never by the browser; its avatar before it (linkActors)
          n.classList.add("ag-link", "ag-actor");
          n.setAttribute("data-actor", ACTOR_LINK.exec(decoded(n.getAttribute("href") || ""))?.[1] || "");
          n.removeAttribute("target");
          return;
        }
        if (app && app[1] === "platform") {
          // a link to the platform's own (a folder of the list): opened by the page, never by the browser; a folder
          // before it, no app's mark (no app is called "platform")
          n.classList.add("ag-link", "ag-folder");
          n.setAttribute("style", `--ag-mark: ${FOLDER_MARK}`);
          n.removeAttribute("target");
          return;
        }
        if (app) {
          // a link to something in an app: opened by the page, never by the browser; its app's mark before it
          n.classList.add("ag-link");
          n.setAttribute("data-app", app[1]);
          n.setAttribute("style", `--ag-mark: url("${markOrigin}/apps/mark/${app[1]}.svg")`);
          n.removeAttribute("target");
          return;
        }
        if (FILE_LIKE.test(n.getAttribute("href") || "")) {
          n.setAttribute("data-path", "");
          n.removeAttribute("target");
          return;
        }
        n.setAttribute("target", "_blank");
        n.setAttribute("rel", "noopener noreferrer");
      });
    }
  }
  return ready;
}

// A block a harness's model writes in a reply that its own terminal draws apart (harness_kit's `reply_block`: codex's
// proposed plan, between <proposed_plan> and </proposed_plan>), each tag on a line of its own (the closing one perhaps
// not streamed yet). markdown() draws it as a card headed as the harness heads it. A tag in a sentence is only words.
export interface ReplyBlock {
  open: string;
  close: string;
  title: string;
}
interface Block extends ReplyBlock {
  re: RegExp;
  tags: RegExp;
}
const reEscape = (s: string) => String(s).replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");
let blocksOf: Block[] = [],
  blocksFrom: unknown = null;
/** Each harness, as far as its reply block goes (the home's harness_info: harness_kit's `reply_block`). */
export type HarnessBlocks = Record<string, { reply_block?: ReplyBlock | null } | null | undefined>;
let source: () => HarnessBlocks = () => ({});

/** Where the harnesses' reply blocks are read from, each time a message is drawn: the page's home (its harness_info). */
export function replyBlocksFrom(read: () => HarnessBlocks): void {
  source = read;
}

/** The harnesses' reply blocks, from what `replyBlocksFrom` was given (the page: the home's harness_info). */
export function replyBlocks(): Block[] {
  const info = source() || {};
  if (blocksFrom !== info) {
    blocksFrom = info;
    blocksOf = Object.values(info)
      .map((h) => h?.reply_block)
      .filter((b): b is ReplyBlock => !!(b && b.open && b.close))
      .map((b) => ({
        ...b,
        re: new RegExp(
          `^${reEscape(b.open)}[ \\t]*(?:\\r?\\n|$)([\\s\\S]*?)\\s*(?:^${reEscape(b.close)}[ \\t]*$|(?![\\s\\S]))`,
          "m",
        ),
        tags: new RegExp(`^(?:${reEscape(b.open)}|${reEscape(b.close)})[ \\t]*(?:\\r?\\n|$)`, "gm"),
      }));
  }
  return blocksOf;
}

/** A reply less its blocks' tags: its words, as a summary line shows them. */
export const unplanned = (t: unknown): string => replyBlocks().reduce((s, b) => s.replace(b.tags, ""), String(t ?? ""));

/** A reply with a harness's block in it: what is around the block, its heading, and what is in it. */
export interface Reply {
  before: string;
  title: string;
  inner: string;
  after: string;
}

export function splitReply(text: string): Reply | null {
  const block = typeof text === "string" ? replyBlocks().find((b) => text.includes(b.open)) : null;
  const plan = block ? block.re.exec(text) : null;
  if (!block || !plan) return null;
  return {
    before: text.slice(0, plan.index).trim(),
    title: block.title,
    inner: plan[1],
    after: text.slice(plan.index + plan[0].length).trim(),
  };
}

const mdCache = new Map<string, string>(); // a text's rendered markdown: the same text renders the same

/**
 * `text` as HTML, sanitized: what a message's box holds. `breaks`: each line break kept, for text written as lines
 * rather than as markdown (a subagent's report). null: no marked or DOMPurify, so no markdown. Math in it is typeset
 * once KaTeX is loaded; before then (loading it) it shows as written, and that HTML is not kept: drawn again once it
 * loads (onTexLoaded), the math is typeset.
 */
export function markdownHtml(text: string, breaks = false): string | null {
  if (!setUp()) return null;
  const k = (breaks ? "\u0001" : "") + text;
  let html = mdCache.get(k);
  if (html === undefined) {
    let keep = true;
    try {
      const parsed = alerts(window.marked!.parse(text, breaks ? { breaks: true } : undefined));
      const katex = hasTex(parsed) ? texLoaded() : null;
      if (katex === undefined) {
        keep = false;
        void loadTex();
      }
      html = window.DOMPurify!.sanitize(
        katex ? typeset(parsed, katex) : parsed,
        katex ? { ALLOWED_URI_REGEXP: URIS, ...TEX_PURIFY } : { ALLOWED_URI_REGEXP: URIS },
      );
    } catch {
      html = escapeHtml(text);
    }
    if (!keep) return html;
    if (mdCache.size > 2000) mdCache.clear();
    mdCache.set(k, html);
  }
  return html;
}

/** Whether `html` (markdownHtml's) shows math as written, KaTeX not yet loaded to typeset it. */
export const texWaiting = (html: string) => hasTex(html) && !texLoaded();

const div = (cls: string, ...kids: Node[]) => {
  const n = document.createElement("div");
  n.className = cls;
  n.append(...kids);
  return n;
};

/** `text` drawn as markdown into a box of its own (.md): a harness's block in it as a card (.proposed-plan). */
export function markdown(text: string, breaks = false): HTMLDivElement {
  const reply = splitReply(text);
  if (reply) {
    // a harness's block: what is around it as it is, the block as a card
    const head = div("pp-head");
    head.textContent = reply.title;
    return div(
      "md",
      ...[
        reply.before && markdown(reply.before, breaks),
        div("proposed-plan", head, markdown(reply.inner, breaks)),
        reply.after && markdown(reply.after, breaks),
      ].filter((n): n is HTMLDivElement => !!n),
    );
  }
  const box = div("md");
  const html = markdownHtml(text, breaks);
  if (html === null) {
    box.style.whiteSpace = "pre-wrap";
    box.textContent = text;
    return box;
  }
  box.innerHTML = html; // sanitized by DOMPurify, raw HTML escaped before it
  foldKept(box);
  linkActors(box);
  drawFiles(box);
  drawDiagrams(box);
  if (texWaiting(html)) {
    // its math typeset once KaTeX loads: the box drawn again
    const stop = onTexLoaded(() => {
      stop();
      box.innerHTML = markdownHtml(text, breaks) ?? box.innerHTML;
      foldKept(box);
      linkActors(box);
      drawFiles(box);
      drawDiagrams(box);
    });
  }
  return box;
}
