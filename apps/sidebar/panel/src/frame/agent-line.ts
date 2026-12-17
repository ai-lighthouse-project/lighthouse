// A NEW AGENT'S LINE of a "+" (step 25): what it offers -- "Agent", with the harness it runs on (list/AgentLine.tsx
// draws it), the default picked to begin with (Settings -> General's), and (2026-12-16) its Where: the machine it works
// on -- This Lighthouse to begin with, then each Lighthouse it may run on (@lighthouse/ui's runsOnOffered: this home's full
// clients, the other Lighthouses of its server), then each machine its commands alone may run on (instancesOffered's) --
// and the folder there, each by instance -- and what was picked on it as it was chosen. The list's "+", the hover card's "+ actor" and a task's
// "+" each offer it (frame/starts.ts, list/task-acts.ts). Its face: the avatar the next actor of its group is given (the
// home's `next_avatar`), the picked harness's badge at its corner -- as the list draws an actor -- else the harness's
// mark. And the coordinator agent's line of a group's or a folder's "+" (crewItems): the harness's drop-down alone, the
// next avatar in a coordinator agent's hexagon.
import { ago } from "@lighthouse/ui/format";
import { tildePath } from "@lighthouse/ui/highlight";
import { avatarSrc as pictureOf } from "@lighthouse/ui/stage/model";
import { folderNamedOn, LOCAL, machineLabel } from "@lighthouse/ui/home/executors";
import {
  instancesOffered,
  peerLaunch,
  runsOnOffered,
  THIS_LIGHTHOUSE,
  type InstanceOffered,
} from "@lighthouse/ui/home/instances";
import { folderPicks, foldersOf, type StartActor } from "@lighthouse/ui/start-rules";
import { COMMANDS } from "../list/AgentLine";
import type { AgentPicked, AgentPicks, InstancePick, WherePicks } from "../list/card-wire";
import type { MenuItem } from "../list/host";
import { L, snap } from "../list/link";
import { crewAt, crewFace, CTX, titleOf as titleOfGroup } from "../list/list";
import { crewShut } from "../list/status";
import type { Gatherer } from "../list/types";
import { htmlOf } from "../list/menu-popup";
import { harnessBadge, harnessName } from "../page/harness";
import { state } from "../page/state";

/** Where the avatar the next actor started in `g` is given is (the home's `next_avatar`), in its frame -- a coordinator
 * agent's (`crew`) in a hexagon; `g` none: one started on its own, in a new group of one (the home's
 * `next_avatar_alone`: the list head's "+", the coordinator agent over everything). Null: none to show (no pictures). */
export function nextFace(g: Gatherer | null | undefined, crew = false): string | null {
  const avatar = g ? g.next_avatar : state.home?.next_avatar_alone;
  return avatar ? pictureOf({ avatar, role: crew ? "coordinator" : null }) : null;
}

/** (2026-12-16) Where a line's new agent works to begin with: the folder here (`cwd`, a full path; "": none known --
 * Where asks), the agents whose folders are a click away (`of`: its group's; on its own, every one's), and the group it
 * starts in (`under`: one on its own runs under it -- `alone`). */
export interface StartAt {
  cwd: string;
  of: { agents: StartActor[] };
  under: string;
  alone?: boolean;
}

/** The line, of the harnesses `hs` (startable's: the default first) -- `note` under it; `h`: the harness picked to
 * begin with; `face`, the avatar it shows (nextFace); `at`, where it works to begin with (its Where; none: no folder to
 * pick, as the coordinator agent's line). None: no harness runs here. */
export function agentItems(
  hs: string[],
  note: string | null = null,
  face: string | null = null,
  at: StartAt | null = null,
): { h: string; mark: SVGSVGElement; text: string; note?: string; picks: AgentPicks }[] {
  const [first] = hs;
  if (!first) return [];
  const here: InstanceOffered[] = [{ name: LOCAL, label: THIS_LIGHTHOUSE, trouble: "", kind: "server" }];
  const picks: AgentPicks = {
    harnesses: hs.map((h) => ({ value: h, label: harnessName(h), html: htmlOf(harnessBadge(h)) })),
    machines: (state.home ? runsOnOffered(state.home, ago) : here).map(instancePick),
    commands: (state.home ? instancesOffered(state.home, ago) : here).map(instancePick),
    harness: first,
    machine: LOCAL,
    ...(face ? { face } : {}),
    ...(at ? { where: wherePicks(at) } : {}),
  };
  return [{ h: first, mark: harnessBadge(first), text: "Agent", ...(note ? { note } : {}), picks }];
}

/** (2026-12-16) A line's Where (card-wire.ts's WherePicks): This Lighthouse, then each Lighthouse it may run on -- the
 * folder there its last part under the home there (a full client's) or the home there (another Lighthouse of this
 * server's) -- then each machine its commands alone may run on, from the home there; Browse… on each (this home's
 * folders from its home folder; any other's from "~" there); the folders `at`'s agents work in a click away here. */
export function wherePicks(at: StartAt): WherePicks {
  const home = state.home;
  const homeDir = home?.home_dir;
  const runs = home ? runsOnOffered(home, ago) : [];
  const commands = home ? instancesOffered(home, ago).filter((i) => i.name !== LOCAL) : [];
  const choices: InstancePick[] = [
    ...(runs.length ? runs : [{ name: LOCAL, label: THIS_LIGHTHOUSE, trouble: "", kind: "server" as const }]).map(
      instancePick,
    ),
    ...commands.map((i) => ({
      value: COMMANDS + i.name,
      label: `${machineLabel(home, i.name)} · commands`,
      trouble: i.trouble,
    })),
  ];
  const dir = at.cwd ? tildePath(at.cwd, homeDir) : "";
  const dirs: Record<string, string> = {},
    homes: Record<string, string> = {},
    on: Record<string, string> = {};
  for (const c of choices) {
    const name = c.value.startsWith(COMMANDS) ? c.value.slice(COMMANDS.length) : c.value;
    on[c.value] = name;
    homes[c.value] = name === LOCAL ? homeDir || "" : "~";
    if (name === LOCAL) continue;
    // (a full client's, or a commands machine's: the one the platform gives it there -- the folder here's last part
    // under the home there; another Lighthouse's: its home there)
    dirs[c.value] = !peerLaunch(name) && at.cwd ? folderNamedOn(at.cwd, name) : "~";
  }
  return {
    choices,
    dir,
    dirs,
    homes,
    on,
    picks: folderPicks(foldersOf(at.of, homeDir), dir),
    picksLabel: at.alone ? "Where agents work" : "Where its agents work",
    under: at.under,
    ...(at.alone ? { alone: true } : {}),
  };
}

/** (step 34b) An instance as a "…" form's row offers it -- a full client's note: where it runs, an agent's tools reach
 * the server through its window; (34c) one that joined with none is not offered, and one whose window has stopped
 * since is refused at start (32.3d1). */
export function instancePick(i: InstanceOffered): InstancePick {
  return {
    value: i.name,
    label: i.label,
    trouble: i.trouble,
    ...(i.kind === "full client"
      ? { note: `Refused at start if ${i.name}'s window onto this Lighthouse has stopped` }
      : {}),
  };
}

/** What the line said as it was chosen, or, said nothing: harness `h`, on This Lighthouse, its commands there, in the
 * place's folder. */
export const pickedOr = (h: string, picked?: AgentPicked): AgentPicked => ({
  harness: picked?.harness || h,
  machine: picked?.machine || LOCAL,
  ...(picked?.commands ? { commands: picked.commands } : {}),
  ...(picked?.dir !== undefined ? { dir: picked.dir } : {}),
});

/** Whether a new agent has something to pick on its line: more than one harness, or (34b) an instance besides this
 * home to run, or run its commands, on. */
export const choices = (hs: string[]): boolean =>
  hs.length > 1 ||
  (!!state.home && Math.max(instancesOffered(state.home).length, runsOnOffered(state.home).length) > 1);

/** The "+" menu's line for the coordinator agent over `node` (a folder, or the list root with `g` none: the list head's
 * "+"), while the node has none open:
 * with none, "Coordinator agent" starting one on the harness picked on its line (it runs here: no machine to pick);
 * closed (saved too), that one opened as a click on its row in the closed line opens it -- never a second. Open, none:
 * its row is at the node's top. */
export function crewItems(g: Gatherer | null, node: string, hs: string[]): MenuItem[] {
  if (snap()) return [];
  const [cg, there] = crewAt(node, g);
  if (cg && there)
    return crewShut(CTX, cg, there)
      ? [
          {
            mark: crewFace(there),
            text: "Coordinator agent",
            note: "closed · opens it",
            run: () => L.panes.openCoordinator(g, node),
          },
        ]
      : [];
  return agentItems(hs, null, nextFace(g, true)).map(({ h, picks, ...it }) => ({
    ...it,
    text: "Coordinator agent",
    picks: { ...picks, machines: [], commands: [], harnessLabel: "Coordinator agent's harness" },
    run: (_b: HTMLElement, picked?: AgentPicked) => L.panes.openCoordinator(g, node, picked?.harness || h),
  }));
}

/** (Step 35) What a line's "…" form offers of groups: every group shown (not on its own) by its title, "On its own"
 * and "New group…" -- and `def`, the group its place gives, picked to begin with. */
export function groupPicks(def: string): Pick<AgentPicks, "groups" | "group"> {
  const gs = (state.home?.gatherers ?? []).filter((g) => !g.alone) as Gatherer[];
  const title = (g: Gatherer) => titleOfGroup(g);
  return {
    groups: [
      ...gs.map((g) => ({ value: g.name, label: title(g) })).sort((a, b) => a.label.localeCompare(b.label)),
      { value: "self:", label: "On its own" },
      { value: "new:", label: "New group…" },
    ],
    group: def,
  };
}
