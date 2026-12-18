// A PANE'S CARD (section.chat): its view's frame, then -- for the conversation -- what the agent asks, what runs in the
// background, and the message box with the line under it (or the line saying it cannot be messaged here), and the
// view's footer. React's: a mount of the page's root for each pane (core/ui/mounts.tsx), the section itself, the same
// node from draw to draw -- the page's patch() leaves it where it is (it is the node it put there, and its data-sig
// says so) -- drawn as the page draws the pane (chat.ts's chatCard), at once. A view switched, or the pane minimized,
// draws the same card again: its parts change in place, the message box kept where it is (its focus, its caret).
//
// The parts it draws are React's (the cards, the background, the lines, the box); the frame (a view's own: each a node
// of its own, React's too, kept per actor -- mount.tsx, core/ui/frame.tsx) and what a view of the reader's own makes
// (its message box, its footer, a minimized pane's lines and avatar) are nodes made outside it, put in their places
// among them after each draw: the frame first, a view's own message box before the line under it, the footer last.
import { terminalFont, terminalFontSize } from "@lighthouse/tokens";
import { useLayoutEffect, useRef } from "react";
import { flushSync } from "react-dom";
import { mountIn, type Mount } from "../core/ui/mounts";
import { BackgroundNote } from "./Background";
import { Cards, type CardProps } from "./asking/Cards";
import { ComposerForm, type ComposerProps } from "./Composer";
import type { Pane } from "./link";
import { SendError, type SendErrorProps } from "./SendError";
import type { Actor } from "./types";
import type { ChatStyle } from "@lighthouse/ui/chat-style";

/** What a card is drawn with (chat.ts makes it from the pane's view). */
export interface CardParts {
  /** the pane minimized: the card a strip (.chat.mini) */
  mini: boolean;
  style?: ChatStyle;
  status?: string[];
  /** its name: the actor's harness and group */
  label: string;
  /** the view's frame; none minimized */
  frame: Node | null;
  /** what the agent asks, or the call it stopped on */
  cards: CardProps | null;
  /** what runs in the background, of this actor */
  background: Actor | null;
  /** the line saying the actor cannot be messaged here, and its tooltip (the whole reason); null: none */
  readOnly: string | null;
  /** the message box: the page's own, or a view's own (its nodes) */
  composer: ComposerProps | null;
  ownComposer: Node[] | null;
  /** the line under the box */
  err: SendErrorProps | null;
  /** the view's footer */
  footer: Node[];
  /** whatever the view drew that sends (data-send), off: held by another process (its boxes too), or a send on its way */
  off: { held: boolean; sending: boolean };
}

/** The nodes made outside the card, as put in it: the frame, a view's own message box, the footer. */
export interface Placed {
  frame: Node | null;
  own: Node[];
  footer: Node[];
}
export const NONE_PLACED: Placed = { frame: null, own: [], footer: [] };

/** Each of `now` -- or, where the one put there last (`was`, at its place) is the same, that one: kept, with what the
 * reader did to it (typed in it, hovered it), as the page's patch() kept a node that had not changed. */
const keptOf = (was: readonly Node[], now: readonly Node[]): Node[] =>
  now.map((n, i) => (was[i] && was[i] !== n && was[i].parentNode && was[i].isEqualNode(n) ? was[i] : n));

/** The nodes made outside the card put in their places (see above), those of the last draw no longer in it taken out:
 * what is put now. A node already in its place stays where it is. */
export function place(section: Element, parts: CardParts, errLine: Element | null, was: Placed): Placed {
  const own = keptOf(was.own, parts.ownComposer || []),
    footer = keptOf(was.footer, parts.footer);
  const now = [parts.frame, ...own, ...footer].filter((n): n is Node => !!n);
  for (const n of [was.frame, ...was.own, ...was.footer])
    if (n && !now.includes(n) && n.parentNode === section) section.removeChild(n);
  if (parts.frame && section.firstChild !== parts.frame) section.insertBefore(parts.frame, section.firstChild);
  let before: Node | null = errLine;
  for (const n of [...own].reverse()) {
    if (n.parentNode !== section || n.nextSibling !== before) section.insertBefore(n, before);
    before = n;
  }
  // the footer last: what was drawn after it since (React's, put at the section's end: a box come in place of the line
  // saying it can't be messaged) moved before it, and a node of the footer moved only where out of order -- one moved
  // loses what it held (a minimized pane's grip, dragged: the pointer's capture)
  const mine = new Set<Node>(footer),
    first = [...section.childNodes].find((n) => mine.has(n));
  for (let n = first?.nextSibling ?? null; n;) {
    const next: ChildNode | null = n.nextSibling;
    if (!mine.has(n)) section.insertBefore(n, first!);
    n = next;
  }
  let after: Node | null = null;
  for (const n of [...footer].reverse()) {
    if (n.parentNode !== section || n.nextSibling !== after) section.insertBefore(n, after);
    after = n;
  }
  return { frame: parts.frame, own, footer };
}

function Card({ section, parts }: { section: HTMLElement; parts: CardParts }) {
  const err = useRef<HTMLDivElement>(null),
    placed = useRef<Placed>(NONE_PLACED);
  useLayoutEffect(() => {
    placed.current = place(section, parts, err.current, placed.current);
    const { held, sending } = parts.off;
    if (held || sending)
      for (const n of section.querySelectorAll<HTMLButtonElement | HTMLTextAreaElement>("[data-send], #composer-text"))
        if (held || n.matches("[data-send]")) n.disabled = true;
  });
  return (
    <>
      {parts.cards ? <Cards {...parts.cards} /> : null}
      {parts.background ? <BackgroundNote info={parts.background} /> : null}
      {parts.readOnly !== null ? (
        <div className="readonly" title={parts.readOnly}>
          Read only. Can&apos;t be messaged from here.
        </div>
      ) : null}
      {parts.composer ? <ComposerForm key={parts.composer.actor} {...parts.composer} /> : null}
      {parts.err ? <SendError ref={err} {...parts.err} /> : null}
      {parts.status?.length ? (
        <div className="chat-style-footer">
          {parts.status.map((value, index) => (
            <span key={index}>{value}</span>
          ))}
        </div>
      ) : null}
    </>
  );
}

/** The cards kept drawn off the page (their panes closed), the newest: the others let go of. */
export const CARDS_KEPT = 24;
const cards = new WeakMap<Pane, { node: HTMLElement; root: Mount }>();
let made = 0;

/** Pane `p`'s card, drawn now with `parts`: its node, for the page to put where it goes. */
export function drawCard(p: Pane, parts: CardParts): HTMLElement {
  let card = cards.get(p);
  if (!card) {
    const node = document.createElement("section");
    node.dataset.sig = `card-${++made}`; // the page's patch() keeps it while it is the node there
    card = { node, root: mountIn(node, { kind: "chat card", offPage: CARDS_KEPT }) };
    cards.set(p, card);
  }
  const { node, root } = card;
  node.className = "chat" + (parts.mini ? " mini" : "");
  node.setAttribute("aria-label", parts.label);
  const { style } = parts;
  node.dataset.chatLayout = style?.layout ?? "";
  node.dataset.chatFont = style?.font ?? "";
  node.dataset.chatDensity = style?.density ?? "";
  node.dataset.chatPrompt = style?.prompt ?? (style?.layout === "transcript" ? "›" : "");
  node.toggleAttribute(
    "data-chat-custom",
    !!style &&
      (style.layout === "transcript" ||
        !!style.light ||
        !!style.dark ||
        !!style.prompt ||
        !!style.footer?.length ||
        style.tools === "grouped" ||
        !!style.outputPreview),
  );
  node.toggleAttribute("data-chat-transcript", style?.layout === "transcript");
  node.toggleAttribute("data-chat-divider", style?.turnDivider === true);
  const light = style?.light ?? {};
  const dark = style?.dark ?? {};
  for (const key of Array.from(node.style)) if (key.startsWith("--chat-")) node.style.removeProperty(key);
  if (style?.layout === "transcript" || style?.font === "mono")
    node.style.setProperty("--chat-terminal-font", terminalFont);
  if (style?.layout === "transcript" && style?.font === "mono")
    node.style.setProperty("--chat-terminal-font-size", `${terminalFontSize}px`);
  if (node.dataset.chatPrompt) node.style.setProperty("--chat-prompt-mark", JSON.stringify(node.dataset.chatPrompt));
  for (const key of new Set([...Object.keys(light), ...Object.keys(dark)])) {
    const color = key as keyof typeof light;
    node.style.setProperty(`--chat-light-${key}`, light[color] ?? "");
    node.style.setProperty(`--chat-dark-${key}`, dark[color] ?? "");
  }
  flushSync(() => root.render(<Card section={node} parts={parts} />));
  return node;
}
