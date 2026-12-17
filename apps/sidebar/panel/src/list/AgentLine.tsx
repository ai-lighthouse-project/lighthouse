// A NEW AGENT'S LINE in a "+" menu, drawn as a new tab draws its line (apps/launcher): "Agent" -- what starts it, the
// avatar it is given with the harness picked at its corner -- and beside it its choices, each its mark alone (what it
// says on hover, and in its name), a click opening its drop-down under the line: Group (step 35: the group it starts in, its place's to begin with -- marked "this folder's" -- then
// every group by its title, "On its own" and "New group…", a name box), Where (the machine it runs on and the folder
// there, one box: @lighthouse/ui's WhereBox -- this Lighthouse first, then each Lighthouse it may run on (the agent itself
// runs there, in the folder picked there), then each machine its commands alone may run on (`cmd:<name>`: the agent
// stays here, its commands' executor opens in the folder picked there) -- Browse… walking the machine picked), and its
// harness (the default first: Settings -> General's) -- Start at the foot of the one open. Choosing "Agent", Start, or
// Enter in the folder's box
// starts it on what they say -- untouched, as the line's defaults -- never asking again after. A line with no folder
// to pick (an app's, step 27.3: its own mark, its Runs on alone; the coordinator agent's: its harness alone) has those
// chips alone. Drawn alike in the menu's popup page (popup/menu.tsx) and in place in a card (Menus.tsx), each giving
// what lists a machine's folders (`list`: none, no Browse…). An instance with something wrong in reaching it says so
// beside its name, and is not to be picked; the platform says why, if it can't be used.
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { useRef, useState } from "react";
import type { Listed } from "@lighthouse/ui/FolderBrowser";
import { LOCAL } from "@lighthouse/ui/home/executors";
import { peerLaunch } from "@lighthouse/ui/home/instances";
import { StrokeIcon } from "@lighthouse/ui/Icon";
import { WhereBox } from "@lighthouse/ui/WhereBox";
import type { AgentPicked, AgentPicks, InstancePick } from "./card-wire";

export const ALONE = "self:";
export const NEW_GROUP = "new:";
/** (a full client's) "Its commands on"'s first choice: where it runs */
export const SAME = "";
/** A Where choice whose commands alone run there (its value `cmd:<machine>`): the agent itself stays here. */
export const COMMANDS = "cmd:";

/** What lists a folder's folders on `machine` (a machines.listing name: `local`, a machine, another Lighthouse's
 * `lighthouse:<id>` -- that one's for a start in `scope`'s group, as its launch is checked). */
export type ListOn = (dir: string, machine: string, scope?: { group: string; alone?: boolean }) => Promise<Listed>;

const ICON = {
  group:
    "M5.75 3.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 1 1 0-3.5zM10.25 3.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 1 1 0-3.5zM2.5 12.5c0-1.9 1.4-3.25 3.25-3.25S9 10.6 9 12.5M7 12.5c0-1.9 1.4-3.25 3.25-3.25s3.25 1.35 3.25 3.25",
  machine:
    "M2.75 2.75h10.5a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-6.5a1 1 0 0 1 1-1zM5.5 13.75h5M8 11.25v2.5",
  dir: "M2.75 2.75h10.5a1 1 0 0 1 1 1v8.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-8.5a1 1 0 0 1 1-1zM4.75 6.25 6.75 8l-2 1.75M8.5 10h2.75",
};
const Html = ({ html }: { html: string }) => (
  <span className="al-mk" aria-hidden="true" dangerouslySetInnerHTML={{ __html: html }} />
);
/** An instance as a choice says it: what is wrong with reaching it after it. */
const said = (i: InstancePick): string => (i.trouble ? `${i.label} · ${i.trouble}` : i.label);

type Open = "" | "group" | "where" | "runs" | "harness";

/** A choice of the line: its mark alone -- what it is and its value its name, said on hover -- its drop-down a click
 * away (`open`); one with nothing to choose, drawn all the same, a click opening nothing. */
function Chip({
  name,
  value,
  mark,
  open,
  toggle,
}: {
  name: string;
  value: string;
  mark: ReactNode;
  open: boolean | null;
  toggle: () => void;
}) {
  return (
    <button
      type="button"
      className="al-chip"
      aria-label={`${name}: ${value}`}
      aria-expanded={open === null ? undefined : open}
      aria-haspopup={open === null ? undefined : "true"}
      disabled={open === null}
      title={`${name}: ${value}`}
      onClick={toggle}
    >
      {mark}
      <span className="al-val">{value}</span>
    </button>
  );
}

/** A box's choices, one picked (`at`): each a button, the picked one marked. */
function Options({
  label,
  options,
  at,
  pick,
}: {
  label: string;
  options: { value: string; text: string; note?: string; mark?: ReactNode; off?: boolean }[];
  at: string;
  pick: (value: string) => void;
}) {
  return (
    <div className="al-opts" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === at}
          disabled={o.off && o.value !== at}
          className="al-opt"
          onClick={() => pick(o.value)}
        >
          {o.mark ?? null}
          <span className="nm">{o.text}</span>
          {o.note ? <span className="note">{o.note}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function AgentLine({
  picks,
  text,
  note,
  button,
  go,
  list,
}: {
  picks: AgentPicks;
  text: string;
  note?: string | null;
  /** more for its button (the popup's: its tab stop, the pointer giving it the focus) */
  button?: ButtonHTMLAttributes<HTMLButtonElement>;
  go: (picked: AgentPicked) => void;
  /** what lists a machine's folders, for Browse… (none: none) */
  list?: ListOn;
}) {
  const where = picks.where;
  const [harness, setHarness] = useState(picks.harness);
  const [at, setAt] = useState({ machine: where ? LOCAL : picks.machine, dir: where?.dir ?? "" });
  const [group, setGroup] = useState(picks.group ?? "");
  const [commands, setCommands] = useState(SAME); // (a full client's run: its commands where it runs, to begin with)
  const [newName, setNewName] = useState("");
  const [open, setOpen] = useState<Open>("");
  const input = useRef<HTMLInputElement>(null);
  const toggle = (which: Open) => () => setOpen(open === which ? "" : which);

  const cmd = at.machine.startsWith(COMMANDS) ? at.machine.slice(COMMANDS.length) : null;
  // a full client it runs on (neither this Lighthouse, another of its server's, nor its commands alone): its commands
  // where it runs, or (34b) on any instance this home uses -- this Lighthouse, a backend-only client
  const fullClient = !!where && !cmd && at.machine !== LOCAL && !peerLaunch(at.machine);
  const others = fullClient ? (picks.commands ?? []) : [];
  const commandsOn = fullClient && commands !== SAME && commands !== at.machine ? commands : null;
  /** The folder a machine starts at, nothing typed for it: the place's here, else the one the platform would give it
   * there (where.dirs'). */
  const dirOn = (m: string) => (m === LOCAL ? (where?.dir ?? "") : (where?.dirs[m] ?? "~"));
  const dir = at.dir.trim();
  const picked = (): AgentPicked => ({
    harness,
    machine: cmd ? LOCAL : at.machine,
    ...(cmd ? { commands: cmd } : commandsOn ? { commands: commandsOn } : {}),
    // the folder said where it is not the one the start would get anyway (here, the place's; on a full client or a
    // commands machine, the one the platform gives it there) -- always on another Lighthouse, whose start has none
    ...(where && (peerLaunch(at.machine) || dir !== dirOn(at.machine)) ? { dir } : {}),
    ...(picks.group !== undefined && group !== picks.group
      ? { group, ...(group === NEW_GROUP ? { newGroup: newName.trim() } : {}) }
      : {}),
  });
  /** Started on what the line says -- a folder, or a new group's name, still to say: its box open, asking. */
  const start = () => {
    if (where && !dir) {
      setOpen("where");
      requestAnimationFrame(() => input.current?.focus());
      return;
    }
    if (group === NEW_GROUP && !newName.trim()) return setOpen("group");
    go(picked());
  };

  const harnessMark = (h: string) =>
    (picks.harnesses.find((x) => x.value === h) || picks.harnesses[0])?.html || picks.mark || "";
  // the avatar the new agent is given, the harness picked at its corner (as the list draws an actor); else its mark
  const face = picks.face ? (
    <span className="mk nx">
      <img src={picks.face} alt="" draggable="false" />
      <span className="nx-badge" dangerouslySetInnerHTML={{ __html: harnessMark(harness) }} />
    </span>
  ) : (
    <span className="mk" style={{ display: "contents" }} dangerouslySetInnerHTML={{ __html: harnessMark(harness) }} />
  );

  const groups = picks.groups ?? [];
  const groupSaid =
    group === NEW_GROUP
      ? newName.trim() || "New group"
      : (groups.find((g) => g.value === group)?.label ?? (group === ALONE ? "On its own" : group));
  // The group its start goes in, another Lighthouse's folders listed for it as that start's launch is checked: the one
  // picked (its place's to begin with), else -- on its own: picked so, or a line on its own from the first (the list
  // head's) -- the one it runs under, said on its own. A new group: none to list them for, it shares none yet.
  const alone = group === ALONE || (!group && !!where?.alone);
  const scope =
    group === NEW_GROUP
      ? null
      : group && group !== ALONE
        ? { group }
        : { group: where?.under ?? "", ...(alone ? { alone: true } : {}) };
  const browsable = (m: string) => !!list && (!peerLaunch(m) || !!scope);
  const choice = where?.choices.find((c) => c.value === at.machine);
  const runs = !where && picks.machines.length > 1 ? picks.machines : [];
  const run = runs.find((i) => i.value === at.machine);
  const shown = dir || "Choose a folder";
  const hName = picks.harnessLabel || "Harness";
  const hSaid = picks.harnesses.find((h) => h.value === harness)?.label ?? harness;

  return (
    <div className="agent-line" role="group" aria-label={text}>
      <div className="al-row">
        <button type="button" role="menuitem" {...button} onClick={start}>
          {face}
          <span className="nm">{text}</span>
        </button>
        <div className="al-chips">
          {groups.length ? (
            <Chip
              name="Context Group"
              value={groupSaid}
              mark={<StrokeIcon d={ICON.group} size={14} />}
              open={open === "group"}
              toggle={toggle("group")}
            />
          ) : null}
          {where ? (
            <Chip
              name="Where"
              value={
                (at.machine === LOCAL ? shown : `${choice?.label ?? "Unavailable"} · ${shown}`) +
                (commandsOn
                  ? ` · its commands on ${said(others.find((o) => o.value === commandsOn) ?? { value: commandsOn, label: commandsOn, trouble: "" })}`
                  : "")
              }
              mark={<StrokeIcon d={at.machine === LOCAL ? ICON.dir : ICON.machine} size={14} />}
              open={open === "where"}
              toggle={toggle("where")}
            />
          ) : null}
          {runs.length ? (
            <Chip
              name="Runs on"
              value={run ? run.label : at.machine}
              mark={<StrokeIcon d={ICON.machine} size={14} />}
              open={open === "runs"}
              toggle={toggle("runs")}
            />
          ) : null}
          {picks.harnesses.length ? (
            <Chip
              name={hName}
              value={hSaid}
              mark={<Html html={harnessMark(harness)} />}
              open={picks.harnesses.length > 1 ? open === "harness" : null}
              toggle={toggle("harness")}
            />
          ) : null}
        </div>
      </div>
      {note ? <span className="at">{note}</span> : null}
      {open === "group" ? (
        <div className="al-box">
          <div className="al-head">Context Group:</div>
          <Options
            label="Context Group"
            at={group}
            pick={setGroup}
            options={groups.map((g) => ({
              value: g.value,
              text: g.label,
              note: g.value === picks.group ? "this folder's" : undefined,
            }))}
          />
          {group === NEW_GROUP ? (
            <label className="al-name">
              Name
              <input
                aria-label="The new group's name"
                placeholder="New group"
                value={newName}
                spellCheck={false}
                autoFocus
                onChange={(ev) => setNewName(ev.target.value)}
                onKeyDown={(ev) => {
                  if (ev.key !== "Enter") return;
                  ev.preventDefault();
                  start();
                }}
              />
            </label>
          ) : null}
        </div>
      ) : null}
      {open === "where" && where ? (
        <div className="al-box">
          <WhereBox
            choices={where.choices}
            value={at}
            onChange={(next) => {
              if (next.machine !== at.machine) setCommands(SAME); // (a full client's commands: where it runs again)
              setAt(next);
            }}
            dirOn={dirOn}
            homeOn={(m) => (browsable(m) ? (where.homes[m] ?? "") : "")}
            listOn={(m) => (dir) => list!(dir, where.on[m] ?? m, peerLaunch(m) ? (scope ?? undefined) : undefined)}
            picksOn={(m) => (m === LOCAL ? where.picks : [])}
            picksLabel={where.picksLabel}
            onEnter={start}
            inputRef={input}
          />
          {others.length ? (
            <label className="al-name">
              Its commands on
              <select
                aria-label="Its commands on"
                title="Where its commands and edits run"
                value={commands}
                onChange={(ev) => setCommands(ev.target.value)}
              >
                <option value={SAME}>Same as it runs on</option>
                {others.map((i) => (
                  <option key={i.value} value={i.value} disabled={!!i.trouble && i.value !== commands}>
                    {said(i)}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          {choice?.note ? <span className="note">{choice.note}</span> : null}
          {list && peerLaunch(at.machine) && !scope ? (
            <span className="note">
              Browse lists another Lighthouse&apos;s folders for a group it shares: a new group shares none yet. Type
              the folder there, or pick an existing group to browse.
            </span>
          ) : null}
        </div>
      ) : null}
      {open === "runs" ? (
        <div className="al-box">
          <Options
            label="Runs on"
            at={at.machine}
            pick={(m) => setAt({ machine: m, dir: "" })}
            options={runs.map((i) => ({ value: i.value, text: said(i), note: i.note, off: !!i.trouble }))}
          />
        </div>
      ) : null}
      {open === "harness" ? (
        <div className="al-box">
          <Options
            label={hName}
            at={harness}
            pick={(h) => {
              setHarness(h);
              setOpen("");
            }}
            options={picks.harnesses.map((h) => ({ value: h.value, text: h.label, mark: <Html html={h.html} /> }))}
          />
        </div>
      ) : null}
      {open ? (
        <div className="al-foot">
          <button type="button" className="al-go" onClick={start}>
            Start
          </button>
        </div>
      ) : null}
    </div>
  );
}
