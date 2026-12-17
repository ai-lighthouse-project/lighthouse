// The small parts the list's rows and lines are made of (AgentList.tsx): the page's own drawing put in an element of the
// list's, a fold's mark, a group's or a folder's counts, a name's box, a coordinator agent's face, a row's buttons, its
// tab, an actor's face.
import { useLayoutEffect, useRef, type KeyboardEvent, type ReactNode } from "react";
import { plural } from "@lighthouse/ui/format";
import { Html } from "../page/PageNode";
import type { ListHost, PageParts } from "./host";
import type { TabAt } from "./rows";
import { totalsShown } from "./Totals";
import type { States } from "./status";
import type { Actor, Folder, Gatherer } from "./types";

/** An element of the list's whose contents the page builds (`make`, afresh at each draw -- or, `deps` given, only when
 * they change), as it built them: put in it whole, in place of what was. */
export function useFilled<T extends HTMLElement>(make: () => Node[], deps?: unknown[]) {
  const ref = useRef<T>(null);
  useLayoutEffect(() => {
    ref.current?.replaceChildren(...make());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return ref;
}

/** A fold's mark: the chevron every fold shows, turned down while open (its character for its words). */
export const FoldMark = ({ open }: { open: boolean }) => (
  <span className={open ? "caret open" : "caret"} aria-hidden="true">
    {open ? "▾" : "▸"}
  </span>
);

/** A group's or a folder's counts, as the top bar draws its own (Totals.tsx): each state any of its actors is in, a
 * mark and a number -- idle only when nothing else is (`idle` false: never) -- each titled "3 of 5 agents running". */
export function StateChips({ t, of, idle = true }: { t: States; of: number; idle?: boolean }) {
  const all = plural(of, "agent");
  return totalsShown(t, idle).map(([k, cls, what]) => (
    <span key={cls} className={`count ${cls}`} title={cls === "notified" ? `${k} ${what}` : `${k} of ${all} ${what}`}>
      <i aria-hidden="true" />
      {String(k)}
    </span>
  ));
}

/** The box a name is typed in: what was typed kept as it is typed; Enter keeps it, Esc leaves it, leaving it (Tab away)
 * keeps it -- as the page says (`blur`). */
function TypedBox({
  className,
  max,
  value,
  placeholder,
  label,
  boxRef,
  typed,
  end,
  blur,
}: {
  className: string;
  max: number;
  value: string;
  placeholder: string;
  label: string;
  boxRef: (el: HTMLInputElement | null) => void;
  typed: (v: string) => void;
  end: (keep: boolean) => void;
  blur: () => void;
}) {
  const keys = (ev: KeyboardEvent<HTMLInputElement>) => {
    ev.stopPropagation(); // the page's own keys are not this box's
    if (ev.key === "Enter" && !ev.nativeEvent.isComposing) {
      ev.preventDefault();
      end(true);
    } else if (ev.key === "Escape") {
      ev.preventDefault();
      end(false);
    }
  };
  return (
    <input
      ref={boxRef}
      className={className}
      type="text"
      maxLength={max}
      spellCheck="false"
      autoComplete="off"
      placeholder={placeholder}
      aria-label={label}
      defaultValue={value}
      onInput={(ev) => typed(ev.currentTarget.value)}
      onKeyDown={keys}
      onBlur={blur}
    />
  );
}
/** An actor's, a task's, an app's or a gatherer's name, typed in its row. */
export function NameBox({
  host,
}: {
  host: Pick<ListHost, "renaming" | "nameRef" | "nameTyped" | "endRename" | "nameBlur">;
}) {
  const r = host.renaming();
  if (!r) return null;
  return (
    <TypedBox
      className="name-box"
      max={120}
      value={r.value}
      placeholder={r.placeholder}
      label={r.label}
      boxRef={host.nameRef}
      typed={host.nameTyped}
      end={host.endRename}
      blur={host.nameBlur}
    />
  );
}
/** A folder's name, typed in its line. */
export function FolderBox({ host, max }: { host: ListHost; max: number }) {
  const f = host.folderEditing();
  if (!f) return null;
  return (
    <TypedBox
      className="name-box folder-box"
      max={max}
      value={f.value}
      placeholder="Folder name"
      label={f.label}
      boxRef={host.folderRef}
      typed={host.folderTyped}
      end={host.endFolderEdit}
      blur={host.folderBlur}
    />
  );
}

/** A button starting a coordinator agent over a node that has none -- or opening its closed one, never a second: the
 * coordinator agents' icon (a folder's are in its "+" menu). None while it has one open: its row is at the node's top,
 * listed whenever the node is open. */
export function CrewButton({ host, g, node }: { host: ListHost; g: Gatherer | null; node: string }) {
  const c = host.crew(g, node);
  if (!c) return null;
  return (
    <button
      className={"act start crew" + (c.busy ? " busy" : "")}
      type="button"
      disabled={c.disabled || undefined}
      title={c.title}
      aria-label={c.label}
      onClick={(ev) => {
        ev.stopPropagation();
        host.openCoordinator(g, node);
      }}
    >
      <span className="crew-face none" aria-hidden="true">
        <Html node={host.icon("crew", 12)} />
      </span>
    </button>
  );
}

/** A row's own button -- its bookmark, its × -- beside the row's main button, not in it: a press on one does only what
 * it says, not showing the row's item. */
export function RowButton({
  className,
  run,
  children,
  ...attrs
}: {
  className: string;
  run: (button: HTMLElement) => void;
  children: ReactNode;
  title?: string;
  "aria-label"?: string;
  "aria-pressed"?: "true" | "false";
  "data-pop"?: string;
  "aria-haspopup"?: "menu";
  "aria-expanded"?: "true" | "false";
}) {
  return (
    <button
      className={className}
      type="button"
      {...attrs}
      onClick={(ev) => {
        ev.stopPropagation();
        run(ev.currentTarget);
      }}
    >
      {children}
    </button>
  );
}

/** Where a row's task is open in the screen tabs: its tab's number, for a screen reader only. */
export function TabMark({ at }: { at: TabAt | null }) {
  if (!at) return null;
  const said = at.here ? `Open here in tab ${at.n}` : `Open in tab ${at.n} · click to switch to it`;
  return (
    <span className={"tab-no" + (at.here ? " here" : "")} aria-label={said}>
      {String(at.n)}
    </span>
  );
}

/** An actor's face alone, no harness's badge: its avatar, else its harness's mark. */
export function Face({ host, a }: { host: Pick<PageParts, "avatarSrc" | "harnessLogo">; a: Actor }) {
  const src = host.avatarSrc(a);
  if (!src) return <Html node={host.harnessLogo(a.harness)} />;
  return (
    <span className="logo avatar">
      <img src={src} alt="" draggable="false" />
    </span>
  );
}

/** A folder's × asking first, under its line or in its card: what closing it would close, end, take off -- "Close
 * folder", or Cancel (Esc). `focus`: its button now in focus; `out`, the focus gone from it. */
export function AskClose({
  f,
  said,
  where,
  go,
  cancel,
  focus,
  out,
}: {
  f: Folder;
  said: string;
  where: string;
  go: () => void;
  cancel: () => void;
  focus: (which: string) => void;
  out?: (ev: FocusEvent) => void;
}) {
  const button = (which: string, cls: string, text: string, run: () => void) => (
    <button
      type="button"
      className={`pb ${cls}`}
      data-ask={which}
      // the focus kept in the question as the button is pressed: Safari gives a pressed button none, the focus going
      // nowhere -- out of the question, which (in a card) takes it back before the press's click
      onMouseDown={(ev) => ev.preventDefault()}
      onClick={(ev) => {
        ev.stopPropagation();
        run();
      }}
      onFocus={() => focus(which)}
    >
      {text}
    </button>
  );
  return (
    <div
      className="f-ask"
      role="alertdialog"
      aria-label={`Close ${f.name}?`}
      data-key={`folder:${f.id}/ask`}
      onClick={(ev) => ev.stopPropagation()}
      onKeyDown={(ev) => {
        if (ev.key === "Escape") {
          ev.preventDefault();
          ev.stopPropagation();
          cancel();
        }
      }}
      onBlur={out ? (ev) => out(ev.nativeEvent) : undefined}
    >
      <p>
        <b>{`Close ${f.name}?`}</b>
        {` This ${said}. The folder moves to ${where}'s closed line.`}
      </p>
      <div className="f-ask-btns">
        {button("go", "go", "Close folder", go)}
        {button("cancel", "", "Cancel", cancel)}
      </div>
    </div>
  );
}
