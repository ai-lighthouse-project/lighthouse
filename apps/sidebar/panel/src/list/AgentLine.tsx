import { peerLaunch } from "@galaxia/ui/home/instances";
// A NEW AGENT'S LINE in a "+" menu: "Agent" -- what starts it, the mark of the harness picked beside it -- and, on the
// same line, the harness it runs on (the default first: Settings -> General's), showing the one picked to begin with,
// and a "…" opening its form (StartMore.tsx: its group, (step 34b) the Lighthouse instance it runs on and the one its
// commands run on), where the form has anything to pick. Choosing "Agent" (or the form's Start) starts it on what they
// say; untouched, as the line's defaults. Drawn alike in the menu's popup page (popup/menu.tsx) and in place in a card
// (Menus.tsx). A line with no harness to pick (step 27.3: an app's) has its own mark and its "…" alone. An instance with
// something wrong in reaching it says so beside its name, as in the executor picker (@galaxia/ui's ExecutorPicker);
// the platform says why, if it can't be used.
import type { ButtonHTMLAttributes } from "react";
import { useState } from "react";
import type { AgentPicked, AgentPicks } from "./card-wire";
import { hasMore, NEW_GROUP, SAME, StartMore } from "./StartMore";

export function AgentLine({
  picks,
  text,
  note,
  button,
  go,
}: {
  picks: AgentPicks;
  text: string;
  note?: string | null;
  /** more for its button (the popup's: its tab stop, the pointer giving it the focus) */
  button?: ButtonHTMLAttributes<HTMLButtonElement>;
  go: (picked: AgentPicked) => void;
}) {
  const [harness, setHarness] = useState(picks.harness);
  const [machine, setMachine] = useState(picks.machine);
  const [commands, setCommands] = useState(SAME); // (step 34b) its commands where it runs, to begin with
  const [more, setMore] = useState(false); // (step 35) its "…" form open
  const [group, setGroup] = useState(picks.group ?? "");
  const [newName, setNewName] = useState("");
  const peer = peerLaunch(machine);
  const picked = (): AgentPicked => ({
    harness,
    machine,
    ...(!peer && commands !== SAME && commands !== machine ? { commands } : {}),
    ...(picks.group !== undefined && group !== picks.group
      ? { group, ...(group === NEW_GROUP ? { newGroup: newName.trim() } : {}) }
      : {}),
  });
  const mark = picks.harnesses.length
    ? (picks.harnesses.find((h) => h.value === harness) || picks.harnesses[0])?.html || ""
    : picks.mark || "";
  const one = !picks.harnesses.length; // (its "…" alone beside it: an app's)
  // the avatar the new agent is given, the harness picked at its corner (as the list draws an actor); else its mark
  const face = picks.face ? (
    <span className="mk nx">
      <img src={picks.face} alt="" draggable="false" />
      <span className="nx-badge" dangerouslySetInnerHTML={{ __html: mark }} />
    </span>
  ) : (
    <span className="mk" style={{ display: "contents" }} dangerouslySetInnerHTML={{ __html: mark }} />
  );
  return (
    <div className={"agent-line" + (one ? " one-pick" : "")} role="group" aria-label={text}>
      <button type="button" role="menuitem" {...button} onClick={() => go(picked())}>
        {face}
        <span className="nm">{text}</span>
      </button>
      {picks.harnesses.length ? (
        <select
          className="pick harness-pick"
          aria-label={picks.harnessLabel || "Harness"}
          title="The harness it runs on"
          value={harness}
          onChange={(ev) => setHarness(ev.target.value)}
        >
          {picks.harnesses.map((h) => (
            <option key={h.value} value={h.value}>
              {h.label}
            </option>
          ))}
        </select>
      ) : null}
      {hasMore(picks) ? (
        <button
          type="button"
          className="more-pick"
          aria-label="More: where it starts"
          aria-expanded={more ? "true" : "false"}
          title={`More: ${[
            picks.groups?.length ? "its group" : "",
            picks.machines.length > 1 ? "where it runs" : "",
            (picks.commands?.length ?? 0) > 1 ? "where its commands run" : "",
          ]
            .filter(Boolean)
            .join(", ")}`}
          onClick={() => setMore(!more)}
        >
          …
        </button>
      ) : null}
      {note ? <span className="at">{note}</span> : null}
      {more ? (
        <StartMore
          picks={peer ? { ...picks, commands: undefined } : picks}
          group={group}
          setGroup={setGroup}
          newName={newName}
          setNewName={setNewName}
          machine={machine}
          setMachine={(next) => {
            setMachine(next);
            if (peerLaunch(next)) setCommands(SAME);
          }}
          commands={commands}
          setCommands={setCommands}
          go={() => go(picked())}
        />
      ) : null}
    </div>
  );
}
