// SETTINGS' LIGHTHOUSES, the folders looked through (DESIGN.md, step 34; the user's, 2026-12-07): each machine's Lighthouse
// folders -- this one's as kept, with this home and its clients' folder always; another's, the defaults where none are
// said -- in one line, and changed (machines.folders). Lighthouses looks through them, reading only; and (the user's) the
// home folders the clients found name for their servers, on every machine, said once under them.
import { useState } from "react";
import { foldersOf, nameOf } from "./model";
import { setFolders, useMachines } from "./store";
import { FOLDERS, LOCAL, type Machine } from "./types";

/** Machine `m`'s Lighthouse folders, in one line, and Change. */
export function Folders({ m }: { m: Machine }) {
  const local = useMachines((s) => s.localFolders);
  const [text, setText] = useState<string | null>(null);
  const folders = m.local ? (local ?? FOLDERS) : (m.folders ?? FOLDERS);
  const name = m.local ? LOCAL : m.name;
  return (
    <div className="mc-folders" data-machine={m.name}>
      {text === null ? (
        <div className="mc-line">
          <span className="mc-facts">
            <b>{nameOf(m)}</b>: {folders.join(", ")}
            {m.local ? ", and this Lighthouse's own" : ""}
          </span>
          <button type="button" className="mc-btn" onClick={() => setText(folders.join(", "))}>
            Change
          </button>
        </div>
      ) : (
        <form
          className="mc-ask"
          aria-label={`Lighthouse folders on ${m.local ? "this machine" : m.name}`}
          onSubmit={(e) => {
            e.preventDefault();
            setText(null);
            void setFolders(name, foldersOf(text));
          }}
        >
          <b>{nameOf(m)}</b>
          <input
            name="folders"
            value={text}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => setText(e.currentTarget.value)}
          />
          <button type="submit" className="mc-btn primary">
            Keep
          </button>
          <button type="button" className="mc-btn" onClick={() => setText(FOLDERS.join(", "))}>
            The defaults
          </button>
          <button type="button" className="mc-btn" onClick={() => setText(null)}>
            Cancel
          </button>
        </form>
      )}
    </div>
  );
}

/** Every machine's Lighthouse folders: this one first, then each listed; then the folders followed (machines.instances'
 * `followed`: the homes found clients name for their servers, searched on every machine too). */
export function FoldersPart({ all }: { all: Machine[] }) {
  const shown = all.filter((m) => m.local || m.listed);
  const found = useMachines((s) => s.found);
  const followed = [...new Set((found ?? []).flatMap((f) => f.followed ?? []))];
  return (
    <section className="mc-looked-in" aria-label="Lighthouse folders searched">
      <h2>Searched</h2>
      {shown.map((m) => (
        <Folders key={m.name} m={m} />
      ))}
      {followed.length ? (
        <div className="mc-facts mc-followed">
          Also searched on each machine, as the clients found name their servers' homes: {followed.join(", ")}
        </div>
      ) : null}
    </section>
  );
}
