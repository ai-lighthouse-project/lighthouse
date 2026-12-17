// The card's own page (card.ts): Chat's popup "lines", this app's page again in a frame the page places above a
// minimized pane's lines. It has no connection of its own: what it draws comes from the panel that opened it, over
// their port (CardWire), and what the reader does in it goes back that way (CardSaid) -- the turn opened, an earlier
// turn's commands asked for, the chat shown again at a turn.
import { flushSync } from "react-dom";
import { createElement } from "react";
import type { Root } from "react-dom/client";
import type { LighthousePopupSelf } from "@lighthouse/kit/lighthouse";
import { replyBlocksFrom, type HarnessBlocks } from "@lighthouse/ui/md";
import type { Command } from "../types";
import { CardBody, type CardData } from "./CardBody";
import type { CardAction, CardWire } from "./card";

/** The card drawn in `node` from what the panel handed it, each time it does; what the reader does handed back. */
export function startPopup(popup: LighthousePopupSelf, root: Root, node: HTMLElement): void {
  // where its body is kept scrolled as the card is sized -- the page sizes its frame to the card after it is drawn,
  // and again as it grows: at its end, or at the user's last message -- till the reader scrolls it: a wheel, a press, a
  // key or a touch in the card, or any scroll of its body that leaves it neither where the card last put it nor where
  // it keeps it now (its scrollbar dragged, the browser's find, assistive tech)
  let harnessBlocks: HarnessBlocks = {};
  replyBlocksFrom(() => harnessBlocks);
  let keep: ((body: HTMLElement) => number) | null = null,
    put = NaN;
  const place = () => {
    const body = node.querySelector<HTMLElement>(".mh-body");
    if (!body || !keep) return;
    body.scrollTop = keep(body);
    put = body.scrollTop;
  };
  const kept = (body: HTMLElement) =>
    !!keep &&
    (Math.abs(body.scrollTop - put) < 1 ||
      Math.abs(body.scrollTop - Math.min(keep(body), body.scrollHeight - body.clientHeight)) < 1);
  const sized = new ResizeObserver(place);
  for (const t of ["wheel", "pointerdown", "keydown", "touchstart"]) node.addEventListener(t, () => (keep = null));
  node.addEventListener(
    "scroll",
    (e) => {
      const body = e.target as HTMLElement;
      if (body.classList?.contains("mh-body") && !kept(body)) keep = null;
    },
    true, // (a scroll of what is in it does not bubble)
  );
  popup.onMessage((m) => {
    const w = m as CardWire;
    harnessBlocks = w.harnessBlocks;
    const say = (m: CardAction) => popup.post({ ...m, scope: w.scope });
    const old = node.querySelector<HTMLElement>(".mh-body");
    const atEnd = !old || old.scrollHeight - old.scrollTop - old.clientHeight < 8,
      top = old ? old.scrollTop : 0;
    const first = old?.querySelector<HTMLElement>(".mh-sep");
    const firstTop = first?.offsetTop ?? 0;
    const d: CardData = {
      ...w,
      opened: new Set(w.opened),
      fetched: new Map<string, readonly Command[] | Promise<unknown>>(
        w.fetched.map(([k, v]) => [k, v === null ? new Promise(() => {}) : v]),
      ),
      loadEarlier: () => say({ loadEarlier: true }),
      toggle: (key, on) => say({ toggle: key, on }),
      fetchTurn: (t) => say({ fetchTurn: t }),
      openAt: (n, side) => say({ openAt: n, side }),
    };
    flushSync(() => root.render(createElement(CardBody, { d })));
    if (w.ink) node.style.setProperty("--mh-ink", w.ink);
    else node.style.removeProperty("--mh-ink");
    if (w.fresh) {
      node.classList.remove("grow");
      void node.offsetWidth;
      node.classList.add("grow");
    }
    const body = node.querySelector<HTMLElement>(".mh-body");
    if (!body) return;
    const toEnd = (b: HTMLElement) => b.scrollHeight;
    if (w.fresh) {
      // at its end; from the user's line, at their last message
      const you = w.kind === "you" ? [...body.querySelectorAll<HTMLElement>(".mh-you")].pop() : undefined;
      keep = you ? () => you.offsetTop - 8 : toEnd;
    } else if (atEnd) keep ??= toEnd;
    else if (!keep) {
      const same = first && body.querySelector<HTMLElement>(`.mh-sep[data-turn="${first.dataset.turn}"]`);
      body.scrollTop = top + (same ? same.offsetTop - firstTop : 0);
    }
    place();
    sized.disconnect();
    sized.observe(body);
    sized.observe(node);
  });
}
