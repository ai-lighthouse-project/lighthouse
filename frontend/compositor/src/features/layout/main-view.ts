// ------------------------------------------------------------------ an actor's pane, drawn
// A pane's view is its actor's -- Chat's panel draws it (apps/chat: the agent slot's app), in a frame of its own in the
// pane (features/layout/chat-frames.ts): its conversation, its other views, Details, its small form minimized. The page
// draws only where there is no actor yet in it (its home not come) or no Chat to draw it (its app not found: its panel
// not built). The apps' panels are above the panes, in the top row (features/layout/top.ts).
import { SNAPSHOT, state } from "../../core/page/state";
import { el } from "../../core/page/dom";
import type { Pane } from "../../core/page/types";
import { mainSignature } from "./page-data";
import { layout } from "./provide";
import { apps } from "../apps/provide";

/** Pane `p`'s view drawn: Chat's panel told it, or a word of the page's own where there is no panel to draw it. */
export function renderPane(p: Pane): void {
  layout.topMount();
  if (layout.framedPane(p)) return; // drawn by Chat's panel (features/layout/chat-frames.ts)
  // no panel: no actor in it yet (its home not come), or no Chat here to draw it
  p.controls.replaceChildren();
  const why = SNAPSHOT
    ? "A snapshot keeps the list alone: open the platform to see an agent's conversation."
    : !state.home || !apps.readYet()
      ? "Loading…"
      : !p.c
        ? "No agents yet. Run a harness through Lighthouse and it appears here."
        : "Chat isn't here: its panel is not built (node build.mjs, in the repository).";
  const said = p.main.firstElementChild;
  if (p.main.childNodes.length === 1 && said?.className === "empty" && said.textContent === why) return; // (as it is)
  p.main.replaceChildren(el("div", { class: "empty", text: why }));
}
/** A pane drawn again. */
export function drawPane(p: Pane): void {
  renderPane(p);
  p.drawn.main = mainSignature(p);
}
