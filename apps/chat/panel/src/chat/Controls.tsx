// The controls of the actor's view, in its pane's head (#controls): the view's own tools -- Chat's, the bar of what its
// conversation shows (Tools.tsx) and "Latest", back to the latest turn from one picked; another view's, the nodes it
// makes (filters, switches) -- the switch between the views offered (those on the bar, and the one shown if it is
// another), and Minimize and Details. React's (a mount of the page's root: core/ui/mounts.tsx), in a box of its own in
// the head (display: contents, so they lay out as the head's own), drawn as the page draws (`drawControls`); what does
// not change stays as it is under the pointer.
import { useLayoutEffect, useRef } from "react";
import { flushSync } from "react-dom";
import { StrokeIcon } from "@lighthouse/ui/Icon";
import { mountIn, type Mount } from "../core/ui/mounts";
import { useActorChat } from "./actors";
import type { Offered } from "./link";
import { PaneMenu } from "./PaneMenu";
import { Tools } from "./Tools";

/** The minimize button's words. */
export const MIN_TIP = "Collapse chat";

export interface ViewChoice {
  id: string;
  name: string;
  description?: string;
  icon?: string;
}

export interface ControlsProps {
  /** the actor shown: Chat's own tools are of it */
  actor: string;
  /** Chat's own tools: what its conversation shows, and "Latest" while a turn is picked; else none */
  chat: boolean;
  /** another view's tools, as it makes them (null: none) */
  tools: Node[] | null;
  /** the views on the switch, and the one shown */
  views: ViewChoice[];
  current: string;
  /** Details open */
  details: boolean;
  /** the chat can be minimized: its button */
  minimize: { title: string } | null;
  detailsTitle: string;
  icons: Record<string, string>;
  show(id: string): unknown;
  toggleDetails(): unknown;
  doMinimize(): unknown;
  /** back to the latest turn */
  latest(): unknown;
  /** (1.4) what apps offer in the pane's menu (the contribution point actor.pane), and a contribution's icon */
  offered?: Offered[];
  contributionIcon?(name: string, size?: number): SVGSVGElement | null;
}

/** Nodes another view made, put in its box as they are -- made again at each of its draws, as they were. */
function Made({ nodes }: { nodes: Node[] }) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    box.current?.replaceChildren(...nodes);
  }, [nodes]);
  return <div ref={box} className="chat-tools" />;
}

/** Chat's own tools: the bar of what its conversation shows, taking the head's room left of the view's switch -- and,
 * a turn picked, "Latest". */
function ChatTools({ actor, latest }: { actor: string; latest: () => unknown }) {
  const picked = useActorChat(actor).picked;
  return (
    <div className="chat-tools">
      <Tools actor={actor} />
      {picked === null ? null : (
        <button
          type="button"
          className="fl-latest"
          title="Show the latest turn"
          aria-label="Latest"
          onClick={() => latest()}
        >
          <StrokeIcon d="M8 2.5v8m-3-3 3 3 3-3M4 13.5h8" size={14} />
          <span>Latest</span>
        </button>
      )}
    </div>
  );
}

export function Controls(p: ControlsProps) {
  return (
    <>
      {p.chat ? (
        <ChatTools key="chat" actor={p.actor} latest={p.latest} />
      ) : p.tools?.length ? (
        <Made key="made" nodes={p.tools} />
      ) : null}
      {p.views.length >= 2 ? (
        <div className="views" role="group" aria-label="View">
          {p.views.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={v.id === p.current}
              title={v.description || v.name}
              aria-label={v.name}
              onClick={() => p.show(v.id)}
            >
              {v.icon ? <StrokeIcon d={v.icon} /> : null}
              <span className="lbl">{v.name}</span>
            </button>
          ))}
        </div>
      ) : null}
      <div className="side-btns">
        <PaneMenu
          items={p.offered || []}
          icon={(name, size) => p.contributionIcon?.(name, size) || null}
          more={<StrokeIcon d={p.icons.more} size={16} />}
          className="details-btn"
        />
        {p.minimize ? (
          <button
            type="button"
            className="details-btn"
            aria-label="Collapse chat"
            title={p.minimize.title}
            onClick={() => p.doMinimize()}
          >
            <StrokeIcon d={p.icons.minimize} size={16} />
          </button>
        ) : null}
        <button
          type="button"
          className="details-btn"
          aria-expanded={p.details}
          aria-label="Details"
          title={p.detailsTitle}
          onClick={() => p.toggleDetails()}
        >
          <StrokeIcon d={p.icons.info} size={16} />
        </button>
      </div>
    </>
  );
}

/** The heads' controls kept drawn off the page (their panes closed), the newest: the others let go of. */
export const HEADS_KEPT = 24;
const heads = new WeakMap<HTMLElement, { node: HTMLDivElement; root: Mount }>();

/** The controls drawn now as `props` say, in their box in `controls` (a pane's head: each its own): put back there if
 * the page put something else in its place (a shell's controls) since. */
export function drawControls(controls: HTMLElement, props: ControlsProps): void {
  let head = heads.get(controls);
  if (!head) {
    const node = document.createElement("div");
    node.style.display = "contents";
    head = { node, root: mountIn(node, { kind: "pane controls", offPage: HEADS_KEPT }) };
    heads.set(controls, head);
  }
  const { node, root } = head;
  if (controls.firstChild !== node || controls.childNodes.length !== 1) controls.replaceChildren(node);
  flushSync(() => root.render(<Controls {...props} />));
}
