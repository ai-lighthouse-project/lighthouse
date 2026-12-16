// THE LIST HEAD'S "+" (step 35's untie: the list's top starts things in the home's start group), and what a change of
// groups made elsewhere said to show open. No drop in the list changes anyone's group: an agent's changes in its Chat's
// Details (its Group row), a folder's setting and a group's merge in Manage groups (Groups).
import { aimStart, folderById, showFolder } from "./folders";
import type { AgentPicked } from "./card-wire";
import { ALONE_APP_NEW, ALONE_NEW } from "./Head";
import type { MenuItem, StartMenu, StartSection } from "./host";
import { L, S, inPane, snap } from "./link";
import { CTX, renderAgents } from "./list";
import { startOf } from "./folder-groups";
import type { Gatherer } from "./types";

/** What a change of groups made elsewhere -- Manage groups' (Groups: the system tier's layout.follow, which the page
 * follows) -- or a link to a folder the reader clicked (`ag://platform/folder/<path>`: the page's pane-links.ts) said to
 * show open: its folders `open`, each with those it is in -- the last of them brought into view, and marked a moment. */
export function openFollowed(_group: string, open: number[]): void {
  for (const id of open)
    for (let f = folderById(id), n = 0; f && n < 500; f = folderById(f.parent), n++) showFolder(f.id, true);
  if (!open.length) return;
  renderAgents();
  inView(open[open.length - 1]);
}

/** Folder `id`'s line brought into view in the list, once drawn (the list draws a moment after: looked for each frame,
 * a second at most), and marked a moment (data-revealed: an attribute the list's own drawing never sets, so a draw
 * meanwhile keeps it). Not in the list (the rail, a hidden folder's): nothing. */
function inView(id: number, tries = 60): void {
  requestAnimationFrame(() => {
    const row = document.querySelector<HTMLElement>(`#agents .folder-line[data-key="folder:${id}"]`);
    if (!row) {
      if (tries > 0) inView(id, tries - 1);
      return;
    }
    row.scrollIntoView({ block: "nearest" });
    row.removeAttribute("data-revealed");
    void row.offsetWidth; // (marked again: its animation from its start)
    row.setAttribute("data-revealed", "");
    setTimeout(() => row.removeAttribute("data-revealed"), 1600);
  });
}

// ---- an actor on its own from its start (groups.py's `start_alone`), where the start group is on its own: the list
// head's "+" beside its folder button, a folder's "+" in look and use (Menus.tsx's StartPlus): its menu's "Agent" line
// starts it as the line says -- the harness, the machine and the folder its Where picked (the latest active actor's to
// start with) -- the box (frame/starts.ts's railNewBox, `alone`) asking only where it can't (frame/starts.ts's
// aloneStart). It runs under a group of the home's (ag runs every session in
// one): the shown actor's, else the latest active -- and shares with no one. Only on the home's one database, as every
// group of one.
// its pop-up's key (Head.tsx's ALONE_NEW), and what `state.starting` names while it starts: no group's (a name holds no
// ":", a group of one's ends in an id)
export { ALONE_NEW };
export const everyActor = (): { agents: Gatherer["agents"] } => ({
  agents: S().home!.gatherers.flatMap((g) => g.agents),
});
export function aloneUnder(): Gatherer | null {
  const state = S(),
    real = state.home!.gatherers.filter((g) => !g.alone);
  const shown = state.selected && real.find((g) => g.name === state.selected![0]);
  return shown || [...real].sort((x, y) => (y.last || 0) - (x.last || 0))[0] || null;
}
/** What starts from the Apps or Agents heading, in the start group or on its own. */
export function aloneMenu(section: StartSection): StartMenu | null {
  const state = S();
  if (snap() || inPane() || !state.home!.merged) return null;
  const start = startOf(CTX);
  if (start) return L.panes.startMenu(start, null, section, section === "Agents" ? "all" : null);
  const P = L.panes,
    hs = P.startable(),
    under = aloneUnder();
  const apps = section === "Apps";
  const key = apps ? ALONE_APP_NEW : ALONE_NEW;
  const label = apps ? "New app" : "New agent";
  const head = `${label} outside every group`;
  const lone: MenuItem[] =
    !apps && under
      ? P.agentItems(hs, "Shares context with no group.", P.nextFace(null), {
          cwd: P.startCwd(everyActor()),
          of: everyActor(),
          under: under.name,
          alone: true,
        }).map(({ h, ...it }) => ({
          ...it,
          run: (button: HTMLElement, picked?: AgentPicked) =>
            P.aloneStart(
              under,
              hs,
              { ...picked, harness: picked?.harness || h, machine: picked?.machine || "local" },
              key,
              button,
            ),
        }))
      : [];
  const items = apps ? (under ? P.aloneStarts(under, hs) : []) : [...lone, ...P.crewItems(null, "all", hs)];
  const starting = state.starting;
  const busy =
    !!starting && (starting.gatherer === key || (!apps && starting.harness === "crew" && starting.node === "all"));
  return {
    key,
    busy,
    off: !!starting,
    title: items.length ? head : !under ? "Make a group first" : apps ? "No apps available" : P.noHarness(),
    label,
    head,
    items,
  };
}
/** Its "+" pressed: any drop-down or box of the page's open, closed; what it starts filed at the list's top. */
export const aloneOpening = (): void => {
  L.panes.closePops();
  aimStart(null);
};
