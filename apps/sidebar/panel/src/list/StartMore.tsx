// (Step 35) THE "…" FORM of a "+" line (list/AgentLine.tsx): what a start may be told besides its line's picks -- one
// form, its rows hidden where there is nothing to choose. Group: the group it starts in, its place's to begin with
// (marked "this folder's"), then every group by its title, "On its own" and "New group…" (a name box). (Step 34b) Runs
// on: the Lighthouse instance it runs on -- This Lighthouse to begin with, then what its line offers (a new agent: this home's
// full clients; an app: machinesFor's), a full client's note under it ("refused if it has no window"). Its commands on
// (a new agent's alone): "Same as it runs on" to begin with, then every instance this home uses, backend-only ones too.
import type { AgentPicks, InstancePick } from "./card-wire";

export const ALONE = "self:";
export const NEW_GROUP = "new:";
/** (step 34b) "Its commands on"'s first choice: where it runs */
export const SAME = "";

/** Whether line `picks` has anything for its "…" form: a group to pick, or a second instance to run, or run its
 * commands, on. */
export const hasMore = (picks: AgentPicks): boolean =>
  !!picks.groups?.length || picks.machines.length > 1 || (picks.commands?.length ?? 0) > 1;

/** An instance as its row's drop-down says it: what is wrong with reaching it after it. */
const said = (i: InstancePick): string => (i.trouble ? `${i.label} · ${i.trouble}` : i.label);

export function StartMore({
  picks,
  group,
  setGroup,
  newName,
  setNewName,
  machine,
  setMachine,
  commands,
  setCommands,
  go,
}: {
  picks: AgentPicks;
  group: string;
  setGroup: (g: string) => void;
  newName: string;
  setNewName: (n: string) => void;
  /** (step 34b) the instance it runs on, and the one its commands run on (SAME: there) */
  machine: string;
  setMachine: (m: string) => void;
  commands: string;
  setCommands: (m: string) => void;
  /** Start, with what the form says */
  go: () => void;
}) {
  const groups = picks.groups ?? [];
  const runs = picks.machines.length > 1 ? picks.machines : [];
  const others = (picks.commands?.length ?? 0) > 1 ? (picks.commands as InstancePick[]) : [];
  const note = runs.find((i) => i.value === machine)?.note;
  return (
    <div className="start-more" role="group" aria-label="Start with">
      {groups.length ? (
        <label className="sm-row">
          <span className="sm-lbl">Group</span>
          <select
            className="pick group-pick"
            aria-label="Group"
            title="The group it starts in: the agents of a group share context"
            value={group}
            onChange={(ev) => setGroup(ev.target.value)}
          >
            {groups.map((g) => (
              <option key={g.value} value={g.value}>
                {g.value === picks.group ? `${g.label} (this folder's)` : g.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {group === NEW_GROUP ? (
        <label className="sm-row">
          <span className="sm-lbl">Name</span>
          <input
            className="sm-name"
            aria-label="The new group's name"
            placeholder="New group"
            value={newName}
            spellCheck={false}
            onChange={(ev) => setNewName(ev.target.value)}
            onKeyDown={(ev) => {
              if (ev.key === "Enter") {
                ev.preventDefault();
                go();
              }
            }}
          />
        </label>
      ) : null}
      {runs.length ? (
        <label className="sm-row">
          <span className="sm-lbl">Runs on</span>
          <select
            className="pick runs-pick"
            aria-label="Runs on"
            title="The Lighthouse client it runs on: each by its alias, then its machine"
            value={machine}
            onChange={(ev) => setMachine(ev.target.value)}
          >
            {runs.map((i) => (
              <option key={i.value} value={i.value}>
                {said(i)}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {note ? <span className="sm-note">{note}</span> : null}
      {others.length ? (
        <label className="sm-row">
          <span className="sm-lbl">Its commands on</span>
          <select
            className="pick commands-pick"
            aria-label="Its commands on"
            title="The Lighthouse its commands and edits run on: where it runs, or any Lighthouse this one uses"
            value={commands}
            onChange={(ev) => setCommands(ev.target.value)}
          >
            <option value={SAME}>Same as it runs on</option>
            {others.map((i) => (
              <option key={i.value} value={i.value}>
                {said(i)}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <div className="sm-row sm-go">
        <button type="button" className="go" disabled={group === NEW_GROUP && !newName.trim()} onClick={go}>
          Start
        </button>
      </div>
    </div>
  );
}
