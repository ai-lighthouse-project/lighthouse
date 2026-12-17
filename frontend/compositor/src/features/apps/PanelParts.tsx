// AN APP'S PANEL'S OWN PARTS OVER ITS FRAME, as React draws them (step 12, phase 6): host.ts's AppPane draws them in
// its pane's element after its frame (the frame host's: PanelPartsIn; none for an agent pane, which draws its own) --
// its menu's "⋯" (shown while apps offer something on it), its minimize button (where the layout lets it be) and its
// × -- and, minimized, its one-line bar: for an app with no small form of its own its mark, its name and its notices'
// count (pressed: shown whole), then the way back and its ×. What each shows is the pane's own store (PanelState); what a
// press does, the pane's (PanelActs). Drawn after the frame, never before it: the frame is never moved.
import { useEffect, useState } from "react";
import { Html } from "../../core/ui/PageNode";
import { Guard } from "../../core/ui/mounts";
import { GlyphIcon, StrokeIcon } from "@lighthouse/ui/Icon";
import type { StoreApi, UseBoundStore } from "zustand";

/** What a panel's parts show. */
export interface PanelState {
  /** its "⋯" shown: apps offer something on it */
  more: boolean;
  /** its minimize button shown */
  min: boolean;
  /** minimized: its one-line bar (none: whole) -- `say`, its mark, name and count first (an app with no small form) */
  mini: null | { say: { mark: string | null; letter: string; name: string; notices: number } | null };
  /** (step 43, I5b-2) another Lighthouse instance of this server that opened it, and runs it, not running now: its name
   * (null: running, or this instance's own) -- said over its frame till it runs again */
  down?: string | null;
}
export type PanelStore = UseBoundStore<StoreApi<PanelState>>;

/** What a press on them does: the pane's. */
export interface PanelActs {
  /** its label, as its buttons say it */
  label: string;
  /** the "⋯"'s mark (the contributions' "list" icon), none: the character */
  moreIcon: Element | null;
  more(button: HTMLElement): void;
  collapse(): void;
  /** the panel taken off its tab: with it, a handle left of its buttons, dragged or right-clicked to move the panel
   * (features/layout/moves.ts) -- a panel among the work area's others */
  minimize?: () => void;
  close(): void;
  whole(): void;
}

/** What the instance's word said (host.ts's `openBase`): its agents attached; and (step 43, I5b-2) whether another
 * Lighthouse instance of this server that opened it, and runs it, is not running -- its name kept for the note over the
 * frame till it runs again. */
export function heard(parts: PanelStore, value: { attached?: unknown; elsewhere?: unknown }): string[] {
  const on = value.elsewhere as { name?: unknown; up?: unknown } | undefined;
  parts.setState({ down: on && on.up === false ? String(on.name || "another instance") : null });
  return Array.isArray(value.attached) ? (value.attached as string[]) : [];
}

export function PanelParts({ parts, acts }: { parts: PanelStore; acts: PanelActs }) {
  const more = parts((s) => s.more);
  const min = parts((s) => s.min);
  const mini = parts((s) => s.mini);
  const down = parts((s) => s.down ?? null);
  const closeSays = `Close ${acts.label}`;
  const minimizeSays = `Minimize ${acts.label}`;
  return (
    <>
      {down ? (
        <div className="app-down" role="status">
          {`${acts.label} runs on ${down}, another Lighthouse of this server, which isn't running now. ` +
            `It comes back here when ${down} runs again.`}
        </div>
      ) : null}
      {acts.minimize && !mini ? (
        <span
          className="app-grip"
          draggable="true"
          role="img"
          title={`Drag or right-click to move ${acts.label}`}
          aria-label={`Move ${acts.label}`}
          style={{ right: `${6 + 32 * (2 + Number(min) + Number(more))}px` }}
        >
          <StrokeIcon d="M6 4.25h.01M10 4.25h.01M6 8h.01M10 8h.01M6 11.75h.01M10 11.75h.01" size={16} />
        </span>
      ) : null}
      <button
        type="button"
        className="app-more"
        title={`Apps' commands for ${acts.label}`}
        aria-label={`Apps' commands for ${acts.label}`}
        hidden={!more}
        onClick={(ev) => {
          ev.stopPropagation();
          acts.more(ev.currentTarget);
        }}
      >
        {acts.moreIcon ? <Html node={acts.moreIcon} /> : "⋯"}
      </button>
      <button
        type="button"
        className="app-min"
        title={`Collapse ${acts.label} to a strip`}
        aria-label={`Collapse ${acts.label}`}
        hidden={!min}
        onClick={(ev) => {
          ev.stopPropagation();
          acts.collapse();
        }}
      >
        <GlyphIcon name="minimize" size={16} />
      </button>
      {acts.minimize ? (
        <button
          type="button"
          className="app-hide"
          title={`${minimizeSays} · remove from the tab`}
          aria-label={minimizeSays}
          onClick={(ev) => {
            ev.stopPropagation();
            acts.minimize?.();
          }}
        >
          <StrokeIcon d="M4 8h8" size={16} />
        </button>
      ) : null}
      <button
        type="button"
        className="app-x"
        title={closeSays}
        aria-label={closeSays}
        onClick={(ev) => {
          ev.stopPropagation();
          acts.close();
        }}
      >
        <GlyphIcon name="x" size={16} />
      </button>
      {mini ? (
        <div className="app-mini">
          {mini.say ? (
            <button type="button" className="app-mini-say" title={`Show ${acts.label} again`} onClick={acts.whole}>
              {mini.say.mark ? (
                <img className="app-mini-mark" src={mini.say.mark} alt="" draggable={false} />
              ) : (
                <span className="app-mini-mark">{mini.say.letter}</span>
              )}
              <span className="app-mini-name">{mini.say.name}</span>
              {mini.say.notices ? (
                <span
                  className="app-mini-count"
                  title={`${mini.say.notices} notification${mini.say.notices === 1 ? "" : "s"}`}
                >
                  {String(mini.say.notices)}
                </span>
              ) : null}
            </button>
          ) : null}
          <button
            type="button"
            className="app-mini-back"
            title={`Show ${acts.label} again`}
            aria-label={`Show ${acts.label} again`}
            onClick={acts.whole}
          >
            <GlyphIcon name="restore" size={14} />
          </button>
          {acts.minimize ? (
            <button
              type="button"
              className="app-mini-hide"
              title={minimizeSays}
              aria-label={minimizeSays}
              onClick={acts.minimize}
            >
              <StrokeIcon d="M4 8h8" size={16} />
            </button>
          ) : null}
          <button type="button" className="app-mini-x" title={closeSays} aria-label={closeSays} onClick={acts.close}>
            <GlyphIcon name="x" size={16} />
          </button>
        </div>
      ) : null}
    </>
  );
}

/** Its parts in its pane's element, after its frame, as the frame host draws it (host.ts): drawn as it is made -- or,
 * `later` (a side's or a corner's, whose parts their slot never shows), with the page's next draw, not before its first
 * -- each change of its store drawn by itself (the element and its frame never drawn again); one that fails draws
 * nothing, and is said as an uncaught error is (mounts.tsx's Guard). */
export function PanelPartsIn({ parts, acts, later }: { parts: PanelStore; acts: PanelActs; later: boolean }) {
  const [drawn, draw] = useState(!later);
  useEffect(() => {
    if (drawn) return;
    const t = setTimeout(() => draw(true)); // (a task after the one it was made in: as a mount drawn but at once was)
    return () => clearTimeout(t);
  }, [drawn]);
  return drawn ? <Guard element={<PanelParts parts={parts} acts={acts} />} /> : null;
}
