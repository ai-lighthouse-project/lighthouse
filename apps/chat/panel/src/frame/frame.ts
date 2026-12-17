// THE FRAME: the one pane the panel draws, given its agent by the page (ui.pane: ui.ts), drawn and drawn again as what
// it shows changes -- the page's shell, its pane's own share of it (the page's features/page/ and features/layout/'s
// pane: its record, its head, its draws, minimized and whole).
import { lighthouse, provide, shell } from "../core/features";
import { state } from "../core/page/state";
import type { Pane } from "../core/page/types";
import { chatOf, showTurn } from "../chat/actors";
import { showKept } from "../chat/files-view";
import { clearFlips } from "../chat/store";
import { chatToEnd } from "../chat/views";
import { eachTerm, xtermTheme } from "../terminal/term";
import { detailWhen, onDetail, onHarnesses } from "../chat/watch";
import type { AgentCalls } from "../core/page/types";
import { detailCame, loadAgent, loadChat, render, wantsDetail } from "./data";
import { drawWho, start as startHead } from "./head";
import { drawPane, renderPane, start as startMainView } from "./main-view";
import { chatMin, start as startMini, tellHeight } from "./mini";
import { allPanes, makePane, paneInfo, paneKey, paneParts, paneWith, forChat } from "./pane";
import { keepingPlace } from "./place";
import { start as startLinks } from "./links";
import { start as startMove } from "./move";
import { start as startShim } from "./shim";
import { follow, frameState, type PaneSaid } from "./ui";
import { follow as followOffered } from "./offered";
import { start as startPageKeys } from "./keys";

/** What the pane's parts ask of the frame (core/features/shell.ts). */
export function provideShell(): void {
  provide(shell, {
    keepingPlace: (draw, p) => keepingPlace(draw, p),
    render: (now) => render(now),
    allPanes,
    paneKey,
    paneInfo,
    paneWith,
  });
}

/** The pane given its actor (opened, or another actor shown in it): what it shows of the last let go of, its view drawn
 * at once ("Loading…" till what it shows has come), then its actor's calls and view loaded and drawn. */
async function paneGiven(p: Pane): Promise<void> {
  Object.assign(p, {
    agent: null,
    agentVersion: (p.agentVersion || 0) + 1,
    files: null,
    chatSend: async () => false,
  });
  p.drawn.who = null;
  // its calls waited for from now, if wanted (Details open): drawn meanwhile as being loaded, not as none
  const agent = loadAgent(p).catch(() => {
    p.agent = null;
  });
  // shown before: drawn at once as it was (its turn's files and its view, kept), then brought up to date as they come
  if (p.g && p.c) showKept(p.g, p.c, forChat(p));
  drawPane(p);
  drawWho(p);
  const at = [p.g, p.c] as const;
  await Promise.all([agent, loadChat(p)]);
  if (p.g === at[0] && p.c === at[1]) drawPane(p, true);
}

/** Minimized or shown whole again: drawn so -- its counts the latest turn's (Chat's files feed), then, whole again, its
 * view's own feed; whole again, drawn at once with what it has, then again once loaded; minimized, drawn once loaded
 * (its strip drawn at once would grow as its last lines came). */
async function minRedraw(p: Pane): Promise<void> {
  const files = p.files as { key: string } | null;
  if (chatMin(p) && files && chatOf(files.key).picked !== null) showTurn(files.key, null);
  if (!chatMin(p)) drawPane(p);
  await loadChat(p);
  drawPane(p);
  if (!chatMin(p)) chatToEnd(forChat(p));
  tellHeight();
}

/** Where the pane is, as the page says: beside others (its head says whose it is: the panes' box split), in focus. */
function placed(now: PaneSaid | null): void {
  document.getElementById("panes")?.classList.toggle("split", !!now && !now.alone);
  document.getElementById("pane-here")?.classList.toggle("focused", !!now?.focused);
  // the page at a phone's width: the pane's narrow layout, as the page's pane had it (the sheets' :root.page-narrow)
  document.documentElement.classList.toggle("page-narrow", !!now?.narrow);
}

/** The pane made, its parts' listeners started, and what the page tells followed: -> the pane. */
export function start(): Pane {
  Object.defineProperty(state, "home", { get: () => frameState.home(), enumerable: true }); // (the frame's)
  onDetail((actor, detail) => detailCame(actor, detail as AgentCalls | null));
  detailWhen(wantsDetail);
  onHarnesses((h) => {
    frameState.terminals = h.terminals;
  });
  const p = makePane(paneParts());
  startHead(p);
  startLinks();
  startPageKeys(); // (the page's global shortcuts: theirs, not the box's)
  // a press in it: the pane marked in focus at once, as the page marks it -- not once the page's word of it is back (a
  // press anywhere in a pane focuses it: the page's `pressed`, chat-frames.ts)
  window.addEventListener("pointerdown", () => document.getElementById("pane-here")?.classList.add("focused"), true);
  startMove();
  startMini();
  startMainView();
  startShim(() => {
    p.drawn.who = null;
    drawWho(p);
    render(true);
  });
  // the head's top row as the page's was: as tall as the head, and the rule under it (--top-h: the page made it the
  // tallest head's, of all its panes; a frame has its own alone)
  const head = document.getElementById("pane-head");
  if (head)
    new ResizeObserver(() => {
      const h = Math.ceil(head.getBoundingClientRect().height) + 1;
      document.documentElement.style.setProperty("--top-h", `${h}px`);
    }).observe(head);
  // the frame focused (the page gave it the keys: its pane picked, or the panel asked): the message box, if nothing in
  // it has them
  window.addEventListener("focus", () => {
    const box = p.main.querySelector<HTMLTextAreaElement>("textarea#composer-text");
    if (box && !box.disabled && (document.activeElement === document.body || !document.activeElement)) box.focus();
  });
  followOffered(() => render(true)); // (1.4: what apps offer in its menu, as it changes)
  follow({
    pane: (now: PaneSaid | null, was: PaneSaid | null) => {
      const g = now?.group || null,
        c = now?.channel || null;
      const moved = !was || was.group !== g || was.channel !== c;
      // the view the page keeps: taken, but for one told before the page has the view picked here (ui.set_view) -- a
      // press in the pane, told the page first, would undo the pick its click makes
      if (frameState.viewAsked !== null && now?.view === frameState.viewAsked) frameState.viewAsked = null;
      if (now?.view && now.view !== p.view && frameState.viewAsked === null) p.view = now.view;
      if (moved) {
        placed(now);
        state.selected = g && c ? [g, c] : null;
        void paneGiven(p);
        return;
      }
      if (!!was?.alone !== !!now?.alone) p.drawn.who = null;
      placed(now);
      drawWho(p);
      render(true);
    },
    theme: () => {
      for (const t of eachTerm()) t.xterm.options.theme = xtermTheme();
      window.dispatchEvent(new Event("ag-theme"));
      render(true);
    },
    mode: () => void minRedraw(p),
    actors: () => render(),
    chatStyle: () => render(true),
    earlier: () => {
      clearFlips();
      render(true);
    },
  });
  if (!state.selected) renderPane(p);
  void lighthouse; // (the panel's `lighthouse`: core/features/lighthouse.ts)
  return p;
}
