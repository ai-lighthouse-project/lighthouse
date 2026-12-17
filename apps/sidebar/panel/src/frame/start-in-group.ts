// (Step 35) A new actor from a "+" started in another group than its place gives -- the line's "…" form's Group: another
// group, on its own, or a new group made first -- filed where the "+" was all the same (the list's startIn: starts.ts's
// startSession files it), whatever group it is in.
import { nodeOf } from "@lighthouse/ui/home/list";
import { everyActor, startCwd } from "@lighthouse/ui/start-rules";
import { peerLaunch } from "@lighthouse/ui/home/instances";
import { as } from "../list/calls";
import type { AgentPicked } from "../list/card-wire";
import { L } from "../list/link";
import type { MenuItem } from "../list/host";
import type { Folder, Gatherer } from "../list/types";
import { ALONE, startGroupOf } from "@lighthouse/ui/home/folder-groups";
import { folderById, startIn } from "../list/folders";
import { crewItems, groupPicks, pickedOr, type agentItems } from "./agent-line";
import { state } from "../page/state";
import { lighthouse } from "./features";
import { pickedStart } from "./start-where";
import { openPop, railNewBox, startSession } from "./starts";

const said = (e: unknown): string => String((e as Error)?.message || e);
const say = (text: string) => void lighthouse.system.notify.say(text).catch(() => {});
const sys = () => lighthouse.system;

/** (Step 35) A new actor from a "+" (in `folder`; none: the list's top) started in another group than its place gives --
 * `group` ("self:" on its own; "new:" a new group named `named`, made first) -- in the folder its Where says (none
 * said: `g`'s latest directory), filed where the "+" was. */
export async function startInGroup(g: Gatherer, p: AgentPicked, group: string, named = "") {
  const { cwd, where } = pickedStart(p, startCwd(g)); // (the folder its Where says, else `g`'s latest)
  try {
    let into = group;
    if (group === "new:") {
      if (!named.trim()) throw new Error("name the new group");
      const made = as<{ made: string }>(await sys().tree.make(named.trim(), { kind: "group" })).made;
      into = made.slice("group:".length);
    }
    const alone = into === "self:";
    await startSession(alone ? g.name : into, cwd, p.harness, null, alone, where);
    void L.data.loadHome();
  } catch (e) {
    say(`Not started: ${said(e)}`);
  }
}

/** A "+" line (in `folder`; none: the list's top; `g` the group it starts in to begin with) given its "…" form's Group --
 * the place's group picked to begin with -- and what it starts: there as before (`there`), or in the group picked
 * (startInGroup). */
export function inGroupLine(
  { h, picks, ...it }: ReturnType<typeof agentItems>[number],
  g: Gatherer,
  folder: Folder | null,
  there: (p: AgentPicked) => unknown,
): MenuItem {
  const node = nodeOf(folder ? folder.id : null);
  const home = state.home as unknown as Parameters<typeof startGroupOf>[0];
  const def = startGroupOf(home, node);
  return {
    ...it,
    picks: { ...picks, ...groupPicks(def) },
    run: (_b: HTMLElement, picked?: AgentPicked) => {
      const p = pickedOr(h, picked);
      // (the place's own group not `g` -- on its own there, or one not made yet: started in it all the same)
      const into = picked?.group ?? (def !== g.name ? def : null);
      void (into ? startInGroup(g, p, into, picked?.newGroup) : there(p));
    },
  };
}

/** The coordinator for the folder or for the list's root. */
export function crewLines(g: Gatherer, folder: Folder | null, over: "all" | null, hs: string[]): MenuItem[] {
  if (over) return crewItems(null, over, hs);
  return folder ? crewItems(g, nodeOf(folder.id), hs) : [];
}

/** Where something started in group `gname` (on its own: `alone`) is kept as started in (@lighthouse/ui/start-rules'
 * Place): the folder aimed at (the list's startIn), else the list's top -- and its group, where it is not the one that
 * folder gives. */
export function placeKept(gname: string, alone: boolean): Record<string, unknown> {
  const folder = folderById(startIn.folder) ? startIn.folder : null;
  const group = alone ? ALONE : gname;
  return group === startGroupOf(state.home as unknown as Parameters<typeof startGroupOf>[0], nodeOf(folder))
    ? { folder }
    : { folder, group };
}
/** This browser's start pick set (the page's: layout.set_start). */

/** The list head's "+" Agent line, for an actor on its own run under `under`: started as the line says (`p`: its
 * harness, where it runs and runs its commands, the folder its Where says; none said: the latest active actor's of any)
 * -- the box, hung from `button`, asking only where there is no folder to start in or starting there failed. */
export function aloneStart(under: Gatherer, hs: string[], p: AgentPicked, key: string, button: HTMLElement): void {
  const { cwd, where } = pickedStart(
    p,
    startCwd(everyActor(state.home as unknown as Parameters<typeof everyActor>[0])),
  );
  const box = (dir: string, why = "") => openPop(key, button, railNewBox(under, hs, p.harness, dir, why, true, where));
  if (peerLaunch(where.machine) && p.dir === undefined) return box("~");
  if (!cwd) return box("");
  startSession(under.name, cwd, p.harness, null, true, where).catch((e: unknown) => {
    if (button.isConnected) box(cwd, said(e));
    else say(`Not started: ${said(e)}`);
  });
}
