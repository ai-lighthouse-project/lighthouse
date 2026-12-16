// WHERE A NEW AGENT WORKS, in one box (the Launcher's "Where" chip, the Sidebar's "+" line): the machine it runs on --
// this Lighthouse first, then each other one the box offers (another Lighthouse of this server, where the agent itself
// runs; a machine its commands alone run on) -- and the folder there, typed, picked from the folders its group's agents
// work in, or walked to with Browse… (FolderBrowser) on the machine picked. Each machine keeps the folder typed for it
// while the box is open: a path of one machine is never put on another; one not typed yet starts at the one the box
// gives it (`dirOn`); a folder Browse… went into on a machine no longer picked (its listing late) is never put on the
// one picked now. What lists a machine's folders is the one that draws it's to give (`listOn`); each one that draws
// it styles it (`.where-box`, and FolderBrowser's `.browse`). Enter in the folder's box is the drawer's (`onEnter`).
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type Ref } from "react";
import { FolderBrowser, type ListFolders } from "./FolderBrowser";

/** A machine the box offers: its value (what the drawer starts it by), how it is said, what is wrong with reaching it
 * now ("" none: one with something wrong is offered, said so, and not to be picked). */
export interface WhereChoice {
  value: string;
  label: string;
  trouble?: string;
}
/** Where it works: the machine picked (a WhereChoice's value) and the folder typed there. */
export interface Where {
  machine: string;
  dir: string;
}

const said = (c: WhereChoice): string => (c.trouble ? `${c.label} · ${c.trouble}` : c.label);
const lastPart = (p: string): string => p.replace(/\/+$/, "").split("/").pop() || p;

export function WhereBox({
  choices,
  value,
  onChange,
  dirOn,
  homeOn,
  listOn,
  picksOn,
  picksLabel = "Where its agents work",
  onEnter,
  inputRef,
  label = "Folder",
  placeholder = "~/projects/my-project",
}: {
  choices: WhereChoice[];
  value: Where;
  onChange: (next: Where) => void;
  /** the folder a machine starts at when picked, nothing typed for it yet */
  dirOn: (machine: string) => string;
  /** Browse…'s home folder on a machine ("": nothing to browse there) */
  homeOn: (machine: string) => string;
  /** what lists a folder's folders on a machine */
  listOn: (machine: string) => ListFolders;
  /** the folders a click away on a machine (none: none) */
  picksOn?: (machine: string) => string[];
  picksLabel?: string;
  onEnter?: () => void;
  inputRef?: Ref<HTMLInputElement>;
  label?: string;
  placeholder?: string;
}) {
  const typed = useRef<Record<string, string>>({});
  const [browsing, setBrowsing] = useState(false);
  const { machine, dir } = value;
  // the machine picked now: a folder Browse… went into on another, its listing late, picks nothing
  const now = useRef(machine);
  useLayoutEffect(() => {
    now.current = machine;
  }, [machine]);
  const home = homeOn(machine);
  const picks = picksOn?.(machine) ?? [];
  const pickMachine = (next: string) => {
    typed.current[machine] = dir;
    setBrowsing(false);
    onChange({ machine: next, dir: typed.current[next] ?? dirOn(next) });
  };
  const keys = (ev: KeyboardEvent<HTMLInputElement>) => {
    if (ev.key !== "Enter" || !onEnter) return;
    ev.preventDefault();
    onEnter();
  };
  return (
    <div className="where-box">
      {choices.length > 1 ? (
        <label className="machine-field">
          Machine
          <select value={machine} aria-label="Machine" onChange={(ev) => pickMachine(ev.target.value)}>
            {choices.map((c) => (
              <option key={c.value} value={c.value} disabled={!!c.trouble && c.value !== machine}>
                {said(c)}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <div className="dir-field">
        <label>
          {label}
          <input
            ref={inputRef}
            type="text"
            value={dir}
            spellCheck={false}
            aria-label={label}
            placeholder={placeholder}
            onChange={(ev) => onChange({ machine, dir: ev.target.value })}
            onKeyDown={keys}
          />
        </label>
        {home ? (
          <button
            type="button"
            className="browse-btn"
            aria-expanded={browsing}
            title={`Pick a folder on ${choices.find((c) => c.value === machine)?.label ?? "this machine"}`}
            onClick={() => setBrowsing(!browsing)}
          >
            Browse…
          </button>
        ) : null}
      </div>
      {browsing && home ? (
        <FolderBrowser
          key={machine}
          from={dir}
          home={home}
          list={listOn(machine)}
          onPick={(d) => {
            if (now.current === machine) onChange({ machine, dir: d });
          }}
        />
      ) : null}
      {picks.length ? (
        <div className="folders">
          <div className="lbl">{picksLabel}</div>
          {picks.map((d) => (
            <button key={d} type="button" title={d} onClick={() => onChange({ machine, dir: d })}>
              <span className="nm">{lastPart(d)}</span>
              <span className="at">{d}</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
