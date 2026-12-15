// THE EXECUTOR PICKER (DESIGN.md, step 25.3; 25.4): where an agent runs its commands -- (34c) the Lighthouse
// instances, this one first,
// the one picked marked (each its state, and "now" where its executor is), then the folder there -- offered per
// machine, as typed kept per machine -- then Move (Enter too); none typed, it asks which. Drawn by the Sidebar's start
// box popup (an agent's hover card's executor pressed) and by Chat's Details (its agent section's Change...), each in a
// box of its own with its own styles: what it offers is home/executors.ts's `executorChoices`, and the move picked goes
// back to the one that drew it, which calls agents.executor and tells it how that went (`told`).
import { useRef, useState } from "react";
import type { ExecutorChoices } from "./home/executors";

/** What the one that drew the picker says of the move asked: under way (`busy`), or why it was not made. */
export interface PickerTold {
  busy: boolean;
  error: string;
}
/** What the reader did in the picker: a machine and a folder there, moved to. */
export type ExecutorPicked = { move: { machine: string; folder: string } };

/** The picker, as `w` offers it: its head, the machines, the folder, Move; `told`'s error said under it until the
 * reader changes something. */
export function ExecutorPicker({
  w,
  told,
  go,
}: {
  w: ExecutorChoices;
  told: PickerTold;
  go: (said: ExecutorPicked) => void;
}) {
  const [machine, setMachine] = useState(w.machine);
  const [folders, setFolders] = useState<Record<string, string>>(() =>
    Object.fromEntries(w.machines.map((m) => [m.name, m.folder])),
  );
  const [asked, setAsked] = useState("");
  const [cleared, setCleared] = useState<PickerTold | null>(null);
  const err = asked || (cleared === told ? "" : told.error);
  const setErr = (why: string) => {
    setAsked(why);
    setCleared(told);
  };
  const input = useRef<HTMLInputElement>(null);
  const on = w.machines.find((m) => m.name === machine);
  const folder = folders[machine] ?? "";
  const move = () => {
    if (!folder.trim()) {
      setErr(`Which folder on ${on?.label || machine}?`);
      input.current?.focus();
      return;
    }
    go({ move: { machine, folder: folder.trim() } });
  };
  return (
    <>
      <div className="head">{w.title}</div>
      <div className="folders machines" role="radiogroup" aria-label="Lighthouse">
        <div className="lbl">Lighthouse</div>
        {w.machines.map((m) => (
          <button
            key={m.name}
            type="button"
            role="radio"
            aria-checked={m.name === machine}
            data-machine={m.name}
            onClick={() => {
              setMachine(m.name);
              setErr("");
              input.current?.focus();
            }}
          >
            <span className="nm">{m.label}</span>
            <span className="at">{[m.now ? "now" : "", m.trouble].filter(Boolean).join(" · ")}</span>
          </button>
        ))}
      </div>
      <label>
        {`Folder on ${on?.label || machine}`}
        <input
          ref={input}
          type="text"
          value={folder}
          spellCheck={false}
          aria-label="Folder"
          placeholder="/a/full/path, or ~/a/folder"
          onChange={(ev) => {
            setFolders({ ...folders, [machine]: ev.target.value });
            setErr("");
          }}
          onKeyDown={(ev) => {
            if (ev.key !== "Enter") return;
            ev.preventDefault();
            move();
          }}
        />
      </label>
      <div className="on">
        <button type="button" className="go move" disabled={told.busy} onClick={move}>
          {told.busy ? "Moving…" : "Move"}
        </button>
      </div>
      <div className="err" role="alert">
        {err}
      </div>
    </>
  );
}
