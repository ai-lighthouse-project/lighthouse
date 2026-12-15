// The panes' HEADS: their top row -- each pane's head -- as tall as the tallest of them, so the rule under it runs straight
// across: each says how tall it is by itself (`tops`), and all are given the tallest (--top-h). Not where the page is a
// phone's, its panes one under the other. A head put in its Chat view's bar (the Editor open) is hidden, of no height.
// Each head says whose pane it is (drawWho); a line over the panes for a moment says why nothing opened (paneNote).
import { drawPaneActions } from "./lifecycle";
import { frames } from "./common";
import { layoutState, setLayoutState } from "../../core/store/layout";
import { allPanes } from "./open";
import type { Pane } from "./types";
import * as dom from "../../core/page/dom";
import { createElement, Fragment } from "react";
import { flushSync } from "react-dom";
import { mountIn, type Mount } from "../../core/ui/mounts";
import { Html } from "../../core/ui/PageNode";
import * as harness from "../../core/page/harness";
import * as paneView from "./pane-view";
import * as appOwnActors from "../apps/app-actors";

/** A phone's width: nothing placed, the panes one under another -- in a window of its own too (a whole Lighthouse since
 * 29.3, as the main window is). */
export const NARROW = matchMedia("(max-width: 760px)");
const tops = new Map<unknown, number>();
/** Pane `who`'s head as tall as `height` (null: gone): the top row as tall as the tallest. */
export function topRow(who: unknown, height: number | null): void {
  if (height === null) tops.delete(who);
  else tops.set(who, height);
  const tallest = NARROW.matches ? 0 : Math.ceil(Math.max(0, ...tops.values())) + 1; // and the rule under it
  if (tallest === layoutState().top) return;
  setLayoutState({ top: tallest });
  document.documentElement.style.setProperty("--top-h", `${tallest}px`);
}
/** Pane `who`'s head `node` (this page's own: "here") watched for its height. */
export function watchTop(node: HTMLElement, who: Pane | string): void {
  const watch = new ResizeObserver(() => {
    if (node.isConnected) topRow(who, node.getBoundingClientRect().height);
  });
  watch.observe(node);
  if (typeof who === "object") who.watch = watch;
}
/** At a phone's width and back: the top row measured again. */
export function startHeads(): void {
  NARROW.addEventListener("change", () => {
    setLayoutState({ top: null });
    topRow("here", tops.get("here") || 0);
  });
}

/** A pane's head (none given: every pane's): whose it is, as the list has the actor -- its avatar, its name or what it
 * was last asked. This page's own, alone, has none. */
export function drawWho(p?: Pane): void {
  if (!p) {
    for (const q of allPanes()) drawWho(q);
    return;
  }
  drawPaneActions(p);
  if (p === frames.here && !frames.others.length) return;
  const info = paneView.paneInfo(p);
  const sig = JSON.stringify([
    p.g,
    p.c,
    info && [info.avatar, info.harness, info.last_user_message, info.name && info.name.text],
  ]);
  if (sig === p.drawn.who) return;
  p.drawn.who = sig;
  const named = info?.name?.text;
  // its face and its name, React's (a mount of the page's root in the head's who: let go of with its pane, whoGone)
  let m = whos.get(p.who);
  if (!m) whos.set(p.who, (m = mountIn(p.who)));
  const mount = m;
  const face = info ? appOwnActors.actorLogo(info) : null,
    text = info ? named || info.last_user_message || info.channel : "";
  flushSync(() => mount.render(info ? createElement(Who, { face, text }) : null));
  p.who.title = info
    ? [named, info.last_user_message, `${harness.harnessName(info.harness)} · ${p.g} · ${info.channel}`]
        .filter(Boolean)
        .join("\n")
    : "";
}
const whos = new WeakMap<HTMLElement, Mount>();
/** Pane `p`'s head let go of, as the frame host lets go of its pane: what React drew in its who taken out with it. */
export function whoGone(p: Pane): void {
  whos.get(p.who)?.unmount();
  whos.delete(p.who);
}
/** Whose a pane's head says it is: its actor's face and its name (or what it was last asked, or its channel). */
function Who({ face, text }: { face: Element | null; text: string }) {
  return createElement(
    Fragment,
    null,
    createElement(Html, { node: face }),
    createElement("span", { className: "tx" }, text),
  );
}

/** A line over the panes for a moment: why nothing opened. */
export function paneNote(text: string): void {
  const n = dom.el("div", { class: "pane-note", role: "status", text });
  const appWork = document.querySelector(".work.apps-only");
  (appWork ?? document.getElementById("panes")!).append(n);
  if (appWork) {
    const tabs = appWork.querySelector(".lay-tabs");
    n.style.top = `${(tabs?.getBoundingClientRect().height ?? 0) + 12}px`;
  } else if (document.querySelector(".work.placed")) n.style.top = `${frames.here.node.offsetTop + 12}px`;
  setTimeout(() => n.remove(), 3500);
}
