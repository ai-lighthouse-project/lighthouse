// MINIMIZED (the page's word: ui.mode "compact"; protocol 1.3's panel modes): the pane drawn as its own small form --
// its message box, right of it the conversation's last two lines (chat/mini/), the actor's avatar small and still, and
// its × -- as tall as the form is (ui.compact_height, as it changes). Minimized by its own button (Controls.tsx: where
// the page says it can be, ui.pane's `minimizable`) or the page's own rules (the bar above or below it dragged, a pane
// beside it minimized: the layout's mins.ts); shown whole again by its avatar, a line pressed, or the page.
// The room between the box and the lines: the line between them dragged, kept in this browser and shared by every
// minimized pane (each panel told by `storage`), as the page's top.ts kept it.
import * as prefs from "../core/prefs";
import { bareAvatar, restDelay } from "../core/page/avatar";
import { el } from "../core/page/dom";
import { doneCheck, ICONS, strokeIcon } from "../core/page/icons";
import type { PageActor, Pane } from "../core/page/types";
import { lighthouse } from "../core/features";
import { miniCard, miniHistory, miniRest } from "../chat/mini-history";
import { statusOf } from "./words";
import { minimizePane } from "./head";
import { frameState } from "./ui";

/** The pane minimized now: its own small form shown. */
export const chatMin = (p: Pane | null | undefined): boolean => !!p && frameState.mode === "compact";
/** It can be minimized where it is (something whole left above or below): the page's word. */
export const canMinimize = (p: Pane | null | undefined): boolean => !!p && !chatMin(p) && frameState.minimizable;
/** It minimized, or whole again, as its button asks: the page's rules decide (ui.set_mode); drawn so as the page tells
 * it its mode. */
export function setChatMin(_p: Pane, on: boolean): void {
  void lighthouse.ui.setMode(on ? "compact" : "whole").catch(() => {});
}
export const MIN_TIP = "Collapse chat";

/** What a minimized pane's footer is drawn with. */
export interface MiniCtx {
  pane: Pane;
  info: PageActor | null;
  running?: boolean;
}
/** The view a minimized pane draws in place of its own (chatCard): no conversation, the message box, and miniFoot. */
export const MINI_VIEW = {
  id: "mini",
  name: "Chat",
  feed: "files",
  mini: true,
  background: false,
  queued: false,
  greets: true,
  render: () => [],
  footer: (ctx: MiniCtx) => miniFoot(ctx),
};
const icon = (name: string, size: number) => strokeIcon(ICONS[name], size);
function miniActions(p: Pane): HTMLElement {
  return el(
    "div",
    { class: "mini-actions" },
    el(
      "button",
      {
        type: "button",
        class: "mini-minimize",
        title: "Minimize pane · remove from the tab",
        "aria-label": "Minimize pane",
        onclick: minimizePane,
      },
      strokeIcon("M4 8h8", 16),
    ),
    frameState.pane?.closeable
      ? el(
          "button",
          {
            type: "button",
            class: "mini-x",
            title: p.close.title,
            "aria-label": p.close.title,
            onclick: () => p.close.click(),
          },
          icon("x", 16),
        )
      : null,
  );
}
// right of the box, the conversation's last two lines, hovered: the whole of it -- pressed, the chat shown again --
// the line between them dragged (miniGrip); none shown (no turn yet, or a pane too narrow for them), the actor's avatar
// alone does that
const miniFoot = (ctx: MiniCtx): Node[] => {
  const lines = miniHistory(ctx as never);
  return [
    lines,
    lines ? miniGrip() : null,
    miniMe(ctx.pane, ctx.info, miniRest(ctx as never)),
    miniActions(ctx.pane),
  ].filter((n) => !!n) as Node[];
};
const MINI_SPLIT_KEY = "ag-platform-mini-split",
  MINI_BOX_MIN = 150,
  MINI_LINES_MIN = 140;
function setMiniSplit(f: number): void {
  const r = document.documentElement.style,
    n = Math.round(f * 1000);
  if (n > 0 && n < 1000) {
    r.setProperty("--mini-box", `${n}fr`);
    r.setProperty("--mini-hist", `${1000 - n}fr`);
  } else {
    r.removeProperty("--mini-box");
    r.removeProperty("--mini-hist");
  }
}
const keptMiniSplit = () => Number(prefs.text(MINI_SPLIT_KEY)) || 0;
const miniGrip = () =>
  el("div", {
    class: "mini-grip",
    "aria-hidden": "true",
    title: "Drag to resize · double-click to reset",
    onpointerdown: miniGripDown,
    ondblclick: () => {
      setMiniSplit(0);
      prefs.drop(MINI_SPLIT_KEY);
    },
  });
function miniGripDown(ev: PointerEvent): void {
  const grip = ev.currentTarget as HTMLElement,
    strip = grip.closest(".chat.mini");
  const box = strip?.querySelector(":scope > :is(.composer, .readonly)"),
    lines = strip?.querySelector(":scope > .mini-hist");
  if (ev.button !== 0 || !box || !lines) return;
  ev.preventDefault();
  miniCard.shut();
  const left = box.getBoundingClientRect().left,
    b = lines.getBoundingClientRect(),
    room = b.right - left,
    from = ev.clientX,
    was = b.left - left;
  const pane = grip.closest<HTMLElement>(".pane"),
    root = document.documentElement;
  let f: number | null = null;
  root.dataset.miniDrag = "on";
  if (pane) pane.dataset.miniDrag = "here";
  const to = (x: number) => {
    const w = Math.max(MINI_BOX_MIN, Math.min(room - MINI_LINES_MIN, was + x - from));
    f = Math.round((w / room) * 1000) / 1000;
    setMiniSplit(f);
  };
  // (the press followed however it ends -- let go where the frame never heard it too: the kit's followPress)
  lighthouse.ui.followPress(grip, ev, {
    move: (e) => to(e.clientX),
    end: (up) => {
      if (f !== null && up) to(up.clientX); // (dragged: where let go)
      delete root.dataset.miniDrag;
      if (pane) delete pane.dataset.miniDrag;
      if (f !== null) prefs.setText(MINI_SPLIT_KEY, String(f));
    },
  });
}
// The actor's avatar, small and still -- a mark at its corner while it asks the reader or stopped on an error, its turn
// over a green check, as Chat's done avatar -- alone right of the box; no avatar, the way back's icon.
export const ME_MARKS: Readonly<Record<string, readonly [string, string]>> = {
  asking: ["ask", "?"],
  error: ["err", "!"],
  failed: ["err", "!"],
};
export const meMark = (m: readonly [string, string] | undefined | null): HTMLElement | null =>
  m ? el("span", { class: "mk " + m[0], text: m[1] }) : null;
function miniMe(p: Pane, info: PageActor | null, rest: { row_id?: number | null } | null): HTMLElement {
  const src = bareAvatar(info),
    [st, word] = info ? statusOf(info) : ["", ""],
    says = `${rest ? "Done" : word}. Show the chat`;
  return el(
    "button",
    {
      type: "button",
      class: "mini-me" + (rest ? " at-rest" : ""),
      title: says,
      "aria-label": says,
      style: rest ? `--r: ${restDelay(info, rest.row_id)}` : null,
      onclick: () => setChatMin(p, false),
    },
    src ? el("img", { src, alt: "", draggable: "false" }) : icon("restore", 14),
    rest ? el("span", { class: "mk ok" }, doneCheck()) : meMark(ME_MARKS[st]),
  );
}

/** The small form's height, told the page as it changes (ui.compact_height): the strip's, as it is drawn -- the frame
 * resized, and the strip itself grown or shrunk in a frame as it was (the box's lines typed, what the agent asks over
 * the box, the line under it): told only as the frame changed, the page kept the frame as tall as before, and the strip,
 * at its foot, lost its top past the frame's edge. */
let toldHeight = 0;
let watch: ResizeObserver | null = null,
  watched: Element | null = null;
// the strip, watched for its size from now (the one the card draws now: the same node from draw to draw)
function strip(): HTMLElement | null {
  const s = document.querySelector<HTMLElement>("#main > .chat.mini");
  if (s && watch && s !== watched) {
    if (watched) watch.unobserve(watched);
    watch.observe(s);
    watched = s;
  }
  return s;
}
export function tellHeight(): void {
  if (frameState.mode !== "compact") return;
  const s = strip();
  if (!s) return;
  const h = Math.ceil(s.getBoundingClientRect().height);
  if (!h || h === toldHeight) return;
  toldHeight = h;
  void lighthouse.ui.compactHeight(h).catch(() => {});
}

/** The room between the box and the lines as kept, and as another panel changes it. */
export function start(): void {
  setMiniSplit(keptMiniSplit());
  window.addEventListener("storage", (ev) => {
    if (ev.key === MINI_SPLIT_KEY || ev.key === null) setMiniSplit(keptMiniSplit());
  });
  watch = new ResizeObserver(() => tellHeight());
  const main = document.getElementById("main");
  if (main) watch.observe(main);
}
