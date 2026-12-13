// THE LIST'S OTHER SHAPES, as the page around them draws them (modes.ts): the top bar's counts, the rail, the list's
// own buttons over the rail and in the top bar (the Monitor's, every actor full screen:
// apps/monitor; Manage groups Groups', apps/groups) -- each drawn into its box at once, from its view-model, so what the
// page does next (its place measured) finds it drawn.
//
// The rail is a chunk of its own (its modules, and what they alone import), loaded once the list is first drawn
// (main.tsx), or at once where the panel starts folded (its first draw) -- not with the panel's script, which the first
// draw waits on: drawn once loaded (railReady; its caller draws again then). The hover card is a popup's page's
// (popup/card.tsx), a chunk of its own too.
import { flushSync } from "react-dom";
import { mountIn, type Mount } from "../page/mounts";
import type { Totals } from "./groups";
import type { RailHost } from "./Rail";
import type { RailModel } from "./rail-model";
import { TotalsChips, totalsSaid } from "./Totals";
import type { ListButtonsInfo } from "./host";
import { FullButton, ListButtons, type ButtonsHost } from "./ListButtons";

let railMod: typeof import("./Rail") | null = null;
let railLoading: Promise<unknown> | null = null;
/** The rail's chunk, loaded (once). */
export const loadRail = (): Promise<unknown> => (railLoading ??= import("./Rail").then((m) => (railMod = m)));
export const railReady = (): boolean => !!railMod;

const roots = new Map<HTMLElement, Mount>();
/** `render` drawn at once. */
const draw = (render: () => void): void => flushSync(render);
function rootOf(box: HTMLElement): Mount {
  let r = roots.get(box);
  if (!r) {
    box.replaceChildren();
    r = mountIn(box);
    roots.set(box, r);
  }
  return r;
}

/** The top bar's counts drawn into `box`, its title naming every count. */
export function drawTotals(box: HTMLElement, t: Totals): void {
  draw(() => rootOf(box).render(<TotalsChips t={t} />));
  const said = totalsSaid(t).map(([k, , what]) => `${k} ${what}`);
  if (said.length) {
    box.title = said.join(" · ");
    box.setAttribute("aria-label", `Every group's agents: ${said.join(", ")}`);
  } else {
    box.removeAttribute("title");
    box.removeAttribute("aria-label");
  }
}

/** The rail drawn into `box`, by now (its chunk loaded: railReady). */
export function drawRail(box: HTMLElement, m: RailModel, host: RailHost): void {
  const { Rail } = railMod!;
  draw(() => rootOf(box).render(<Rail m={m} host={host} />));
}

/** The list's own buttons drawn into `box` (over the rail), as its shape is now. */
export function drawListButtons(box: HTMLElement, info: ListButtonsInfo, host: ButtonsHost): void {
  draw(() => rootOf(box).render(<ListButtons info={info} host={host} />));
}
/** Every actor over the whole page, or back: its button drawn into `box` (the top bar's). */
export function drawFullButton(box: HTMLElement, full: boolean, set: (full: boolean) => void): void {
  draw(() => rootOf(box).render(<FullButton full={full} set={set} />));
}

/** What is drawn in `box` gone: left, nothing of it kept but what the page read. */
export function forget(box: HTMLElement): void {
  roots.get(box)?.unmount();
  roots.delete(box);
  box.replaceChildren();
}
