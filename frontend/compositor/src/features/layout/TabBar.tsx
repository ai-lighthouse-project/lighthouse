// THE SCREEN TABS' BAR, as React draws it (step 12, phase 6): tabs.ts's Tabs draws it in its place -- the top bar's
// #tab-slot; a test's bare page's work area -- a mount of the page's root, over the bar's own store (BarState, which
// Tabs sets as it draws): each tab -- its map of its panels (TabMap), its name (typed in place once double-clicked), its
// × at its right end -- the "New tab" a task dragged over the bar may go to, and "+". What a press, a drag or a
// right-click on it does is the Tabs' own (BarActs). Each tab is drawn by its id, so a tab drawn again is the same
// element: a tab dragged along the bar keeps the slide bar-drag.ts gives it.
import { GlyphIcon, StrokeIcon } from "@lighthouse/ui/Icon";
import { useLayoutEffect, useRef, type CSSProperties, type DragEvent, type MouseEvent } from "react";
import type { StoreApi, UseBoundStore } from "zustand";
import type { TabLook } from "./tab-look";
import { corners, FACE, FACE_LEAST, type Drawn } from "./tab-map";

/** What the bar shows: the tabs as they look, and what a drag or a name typed shows over them. */
export interface BarState {
  looks: TabLook[];
  /** more than one tab: each its × */
  many: boolean;
  /** the tab whose name is being typed in place (its id) */
  naming: string | null;
  /** "New tab", while a task that can go to another tab is dragged */
  ghost: boolean;
  /** where a task dragged over the bar would go: a tab (its id), "new", or nowhere */
  into: string | null;
  /** the tab dragged along the bar (its id): dimmed, the others sliding */
  lifted: string | null;
}
export type BarStore = UseBoundStore<StoreApi<BarState>>;
export const BAR: BarState = { looks: [], many: false, naming: null, ghost: false, into: null, lifted: null };

/** What the bar's parts do: the Tabs' (tabs.ts). */
export interface BarActs {
  show(id: string): void;
  minimize(id: string): void;
  close(id: string): void;
  blank(): void;
  /** its name typed: kept (`name`), or left as it was (null) */
  named(id: string, name: string | null): void;
  naming(id: string): void;
  dragStart(id: string, ev: DragEvent, chip: HTMLElement): void;
  /** a tab's drag over: let go (where: `ev`'s), or given up */
  dragEnd(ev: DragEvent): void;
  /** what is dragged over the bar, on its way and let go */
  over(ev: DragEvent): void;
  leave(ev: DragEvent): void;
  drop(ev: DragEvent): void;
  /** a tab right-clicked: its menu opened -> whether one opened (none: the browser's own) */
  menu(id: string, chip: HTMLElement): boolean;
}

export function TabBar({ bar, acts }: { bar: BarStore; acts: BarActs }) {
  const looks = bar((s) => s.looks);
  const lifted = bar((s) => s.lifted);
  const ghost = bar((s) => s.ghost);
  const into = bar((s) => s.into);
  return (
    <div
      className="lay-tabs"
      onDragEnter={(ev) => acts.over(ev)}
      onDragOver={(ev) => acts.over(ev)}
      onDragLeave={(ev) => acts.leave(ev)}
      onDrop={(ev) => acts.drop(ev)}
    >
      <div className={"lay-tab-list" + (lifted ? " lay-sorting" : "")} role="tablist" aria-label="Screen tabs">
        {looks.map((look) => (
          <TabChip key={look.id} look={look} bar={bar} acts={acts} />
        ))}
      </div>
      <div className={"lay-tab-ghost" + (into === "new" ? " lay-into" : "")} hidden={!ghost}>
        New tab
      </div>
      <button type="button" className="lay-tab-add" title="New tab" aria-label="New tab" onClick={() => acts.blank()}>
        <GlyphIcon name="plus" size={16} />
      </button>
    </div>
  );
}

function TabChip({ look, bar, acts }: { look: TabLook; bar: BarStore; acts: BarActs }) {
  const many = bar((s) => s.many);
  const naming = bar((s) => s.naming === look.id);
  const lifted = bar((s) => s.lifted === look.id);
  const into = bar((s) => s.into === look.id);
  return (
    <div
      className={"lay-tab" + (lifted ? " lay-lifted" : "") + (into ? " lay-into" : "")}
      role="tab"
      aria-selected={look.on ? "true" : "false"}
      draggable
      data-id={look.id}
      title={[`${look.name}${look.given ? "" : " · double-click to name it"}`, ...look.says].join("\n")}
      onClick={() => acts.show(look.id)}
      onDragStart={(ev) => acts.dragStart(look.id, ev, ev.currentTarget)}
      onDragEnd={(ev) => acts.dragEnd(ev)}
      onContextMenu={(ev) => {
        if (acts.menu(look.id, ev.currentTarget)) ev.preventDefault();
      }}
    >
      <TabMap cells={look.map} page={!!look.page} />
      {naming ? (
        <NameBox was={look.given ? look.name : ""} done={(name) => acts.named(look.id, name)} />
      ) : (
        <span
          className="lay-name"
          onDoubleClick={(ev: MouseEvent) => {
            ev.stopPropagation();
            acts.naming(look.id);
          }}
        >
          {look.name}
        </span>
      )}
      {many || look.occupied ? (
        <div className="lay-tab-actions">
          {look.occupied ? (
            <button
              type="button"
              className="lay-minimize"
              title="Minimize tab · keep its apps and agents open"
              aria-label="Minimize tab"
              onClick={(ev) => {
                ev.stopPropagation();
                acts.minimize(look.id);
              }}
            >
              <StrokeIcon d="M4 8h8" size={13} />
            </button>
          ) : null}
          <button
            type="button"
            className="lay-close"
            title={look.occupied ? "Close tab and its apps and agents" : "Close tab"}
            aria-label="Close tab"
            onClick={(ev) => {
              ev.stopPropagation();
              acts.close(look.id);
            }}
          >
            <GlyphIcon name="x" size={13} />
          </button>
        </div>
      ) : null}
    </div>
  );
}

/** A tab's name typed in place: Enter or leaving the box keeps it, Esc leaves it as it was. */
function NameBox({ was, done }: { was: string; done: (name: string | null) => void }) {
  const box = useRef<HTMLInputElement>(null);
  const over = useRef(false);
  useLayoutEffect(() => {
    box.current?.focus();
    box.current?.select();
  }, []);
  const stop = (keep: boolean) => {
    if (over.current) return;
    over.current = true;
    done(keep ? (box.current?.value ?? "") : null);
  };
  return (
    <input
      ref={box}
      className="lay-naming"
      defaultValue={was}
      placeholder="Name this tab"
      onKeyDown={(ev) => {
        ev.stopPropagation();
        if (ev.key === "Enter") stop(true);
        else if (ev.key === "Escape") stop(false);
      }}
      onBlur={() => stop(true)}
      onClick={(ev) => ev.stopPropagation()}
    />
  );
}

/** A tab's map (tab-map.ts): each box where it is, a hair apart from the next; its face (or mark) in it if there is
 * room; its task's state marked at its corner -- and a page's tab, the page's mark where its panels would be. */
export function TabMap({ cells, page }: { cells: Drawn[]; page: boolean }) {
  return (
    <span className="lay-map">
      {cells.map((c, i) => (
        <MapBox key={i} c={c} />
      ))}
      {page ? <PageMark /> : null}
    </span>
  );
}

function MapBox({ c }: { c: Drawn }) {
  const [x0, y0, x1, y1] = corners(c);
  const w = Math.max(2, x1 - x0 - 1),
    h = Math.max(2, y1 - y0 - 1);
  const size = Math.min(FACE, Math.min(w, h) - 2);
  const style: CSSProperties & Record<string, string> = {
    left: `${1 + x0}px`,
    top: `${1 + y0}px`,
    width: `${w}px`,
    height: `${h}px`,
  };
  if (c.hue) style["--hue"] = c.hue;
  return (
    <span className={c.app ? "lay-mcell app" : "lay-mcell"} style={style} title={c.title || undefined}>
      {c.src && size >= FACE_LEAST ? (
        <img src={c.src} alt="" draggable={false} style={{ width: `${size}px`, height: `${size}px` }} />
      ) : null}
      {c.mark ? <Dot key={c.mark} mark={c.mark} /> : null}
    </span>
  );
}

/** A state's mark: a dot in its colour -- at work, the list's working mark, three meteors orbiting a sun (a dot of
 * its own for each state). */
function Dot({ mark }: { mark: string }) {
  return <i className="lay-dot" data-status={mark} aria-hidden="true" />;
}

/** A page's mark in its tab's map (tabs.ts's `page`): the Apps page's, four squares, one a "+". */
function PageMark() {
  return (
    <svg viewBox="0 0 16 16" className="lay-page" aria-hidden="true">
      <rect x="2" y="2" width="5" height="5" rx="1.2" />
      <rect x="9" y="2" width="5" height="5" rx="1.2" />
      <rect x="2" y="9" width="5" height="5" rx="1.2" />
      <path d="M11.5 9v5M9 11.5h5" />
    </svg>
  );
}
