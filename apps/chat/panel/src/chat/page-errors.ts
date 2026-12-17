// A LIVE PAGE'S ERRORS in an agent's reply (@lighthouse/ui's html-blocks.ts shows each under its page), and the agent
// told of them:
//
// TOLD, ON ITS OWN: a page of the latest turn -- the replies since the user's last message -- that fails is told to its
// agent once: a note its next model call carries (the platform's agents.send with `said` and `note`: the message
// Chat's own, kind "page_error" -- never the user's, never typed, never waking the agent), stored once per page and
// error (its `cid` made of them: any number of windows tell it once); "the agent was told" said beside the error then.
// An earlier turn's page -- one scrolled to, reading back -- is not told: the agent drew it long ago.
//
// "ASK TO FIX", ON A CLICK, beside each error: the error sent to the agent as the user's own message, by its pane's
// message box's send (chat.ts's chatSend), so it is shown, and pending, as one typed there. Offered only where the pane
// can send (its chatSend the actor's: a pane with a message box).
//
// Either way the page's words are quoted, as what the page reported, never as words of the user's or orders.
import type { ErrorBlock, LiveOptions, PageError } from "@lighthouse/ui/html-blocks";
import { lighthouse } from "../core/features";
import { parse } from "../core/model/keys";
import { P, paneActor } from "./link";

/** Whose reply a block is in: the actor's own, or a subagent's it started (shown under the actor's turn). */
export type Whose = "reply" | "subagent";

/** The most of a block's first line a message names it by. */
const START_CHARS = 80;

const kept = new Map<string, LiveOptions>();

/** What is done with the errors of the pages in `actor`'s replies -- one object for each, as Markdown's `live` asks:
 * `latest`, its replies since the user's last message (the latest turn's), whose pages' errors its agent is told of. */
export function livePages(actor: string, whose: Whose = "reply", latest = false): LiveOptions {
  const k = `${whose}\u0000${latest ? 1 : 0}\u0000${actor}`;
  let o = kept.get(k);
  if (!o) {
    o = {
      onError: (err, block) => {
        if (latest) void tell(actor, err, block, whose);
        return canSend(actor)
          ? {
              label: "Ask to fix",
              title: "Send this error to the agent, as your message, for it to fix the page",
              done: "Asked",
              run: () => ask(actor, fixMessage(err, block.html, whose)),
            }
          : null;
      },
    };
    kept.set(k, o);
  }
  return o;
}

const paneOf = (actor: string) =>
  P()
    .panes()
    .find((p) => P().paneKey(p) === actor) ?? null;

/** Whether the pane showing `actor` has a message box that sends to it. */
const canSend = (actor: string): boolean =>
  (paneOf(actor)?.chatSend as { draft?: unknown } | undefined)?.draft === actor;

function ask(actor: string, text: string): Promise<boolean> | false {
  const p = paneOf(actor);
  return p ? (p.chatSend(text) as Promise<boolean>) : false;
}

/** The notes told, by their ids (`noteId`): stored, or on their way. */
const told = new Map<string, Promise<boolean>>();

/** The note's id: of the actor, the page and the error -- the same from every window, so it is stored once. */
export function noteId(actor: string, err: PageError, html: string): string {
  const of = `${actor}\u0000${html}\u0000${err.kind}\u0000${err.message}`;
  let a = 0x811c9dc5,
    b = 0x01000193 ^ of.length;
  for (let i = 0; i < of.length; i++) {
    a = Math.imul(a ^ of.charCodeAt(i), 0x01000193);
    b = Math.imul(b ^ of.charCodeAt(i), 0x5bd1e995);
  }
  return `page-error:${(a >>> 0).toString(16).padStart(8, "0")}${(b >>> 0).toString(16).padStart(8, "0")}`;
}

/** The agent told of a page's error (module doc, TOLD): once per note; "the agent was told" beside it once stored. */
function tell(actor: string, err: PageError, block: ErrorBlock, whose: Whose): Promise<boolean> {
  const id = noteId(actor, err, block.html);
  let got = told.get(id);
  if (!got) {
    const info = paneActor(paneOf(actor));
    const { group, id: channel } = parse(actor);
    const s = info?.session;
    got = lighthouse.system.agents
      .send(s ? s.session_id : channel, noteText(err, block.html, whose), {
        said: { kind: "page_error", fields: noteFields(err, block.html), by_user: false },
        note: true,
        cid: id,
        ...(s ? {} : { group }),
      })
      .then(
        () => true,
        () => (told.delete(id), false), // (not told: the error still shown, Ask to fix still there)
      );
    told.set(id, got);
  }
  void got.then((ok) => ok && block.mark("the agent was told"));
  return got;
}

/** The note's fields, as Chat's [[messages]] page_error names them: the error, its line, its block's first line. */
const noteFields = (err: PageError, html: string) => ({ error: err.message, line: err.line, block: startOf(html) });

/** The note the agent is told: which page failed, the error the page reported, quoted as the page's. */
export function noteText(err: PageError, html: string, whose: Whose): string {
  const where = whose === "subagent" ? "your subagent's reply" : "your reply";
  const start = startOf(html);
  const at = err.kind === "error" && err.line ? ` (line ${err.line} of its block)` : "";
  return [
    `The HTML page in ${where}${start ? ` (its block starts with ${inline(start)})` : ""} failed when Chat drew it. ` +
      `The page reported this error${at}, quoted as the page gave it:`,
    "",
    "> " + err.message.replace(/\s*\n\s*/g, " "),
    "",
    "The user sees it under the page.",
  ].join("\n");
}

/** A block's first line, cut to START_CHARS. */
function startOf(html: string): string {
  const first = (html.split("\n").find((l) => l.trim()) || "").trim();
  return first.length > START_CHARS ? first.slice(0, START_CHARS - 1) + "…" : first;
}

/** `s` as inline code, whatever backticks it holds. */
const inline = (s: string): string => (s.includes("`") ? "`` " + s + " ``" : "`" + s + "`");

/** The message "Ask to fix" sends: which page (its block's first line), the error the page reported, quoted. */
export function fixMessage(err: PageError, html: string, whose: Whose): string {
  const where = whose === "subagent" ? "your subagent's reply" : "your reply";
  const start = startOf(html);
  const at = err.kind === "error" && err.line ? ` (line ${err.line} of its block)` : "";
  return [
    `The HTML page in ${where} didn't work in Chat. The page reported this error${at}:`,
    "",
    "> " + err.message.replace(/\s*\n\s*/g, " "),
    "",
    ...(start ? [`Its block starts with ${inline(start)}.`] : []),
    "Please fix it.",
  ].join("\n");
}
