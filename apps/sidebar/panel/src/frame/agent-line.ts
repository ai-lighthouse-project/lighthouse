// A NEW AGENT'S LINE of a "+" (step 25): what it offers -- "Agent", with the harness it runs on beside it (list/
// AgentLine.tsx draws it), the default picked to begin with (Settings -> General's), and (step 34b) in its "…" form the
// Lighthouse instance it runs on (This Lighthouse to begin with, then this home's full clients: @galaxia/ui's runsOnOffered)
// and the one its commands run on (where it runs to begin with, then every instance this home uses: instancesOffered),
// each by instance -- and what was picked on it as it was chosen. The list's "+", the hover card's "+ actor" and a task's
// "+" each offer it (frame/starts.ts, list/task-acts.ts). Its face: the avatar the next actor of its group is given (the
// home's `next_avatar`), the picked harness's badge at its corner -- as the list draws an actor -- else the harness's
// mark. And the coordinator agent's line of a group's or a folder's "+" (crewItems): the harness's drop-down alone, the
// next avatar in a coordinator agent's hexagon.
import { ago } from "@galaxia/ui/format";
import { avatarSrc as pictureOf } from "@galaxia/ui/stage/model";
import { LOCAL } from "@galaxia/ui/home/executors";
import { instancesOffered, runsOnOffered, THIS_GALAXIA, type InstanceOffered } from "@galaxia/ui/home/instances";
import type { AgentPicked, AgentPicks, InstancePick } from "../list/card-wire";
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

/** The line, of the harnesses `hs` (startable's: the default first) -- `note` under it; `h`: the harness picked to
 * begin with; `face`, the avatar it shows (nextFace). None: no harness runs here. */
export function agentItems(
  hs: string[],
  note: string | null = null,
  face: string | null = null,
): { h: string; mark: SVGSVGElement; text: string; note?: string; picks: AgentPicks }[] {
  const [first] = hs;
  if (!first) return [];
  const here: InstanceOffered[] = [{ name: LOCAL, label: THIS_GALAXIA, trouble: "", kind: "server" }];
  const picks: AgentPicks = {
    harnesses: hs.map((h) => ({ value: h, label: harnessName(h), html: htmlOf(harnessBadge(h)) })),
    machines: (state.home ? runsOnOffered(state.home, ago) : here).map(instancePick),
    commands: (state.home ? instancesOffered(state.home, ago) : here).map(instancePick),
    harness: first,
    machine: LOCAL,
    ...(face ? { face } : {}),
  };
  return [{ h: first, mark: harnessBadge(first), text: "Agent", ...(note ? { note } : {}), picks }];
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

/** What the line said as it was chosen, or, said nothing: harness `h`, on This Lighthouse, its commands there. */
export const pickedOr = (h: string, picked?: AgentPicked): AgentPicked => ({
  harness: picked?.harness || h,
  machine: picked?.machine || LOCAL,
  ...(picked?.commands ? { commands: picked.commands } : {}),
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
