// THE LIST'S COLUMN'S BUTTONS (side.ts): hide the list, or keep it open -- over the Sidebar's frame's top right corner
// (#list-btns: its fold the Sidebar's own, in its frame) -- and every actor full screen (the Monitor, apps/monitor), or
// back: in the top bar (#top-full), by the logo.
import { flushSync } from "react-dom";
import { StrokeIcon } from "@lighthouse/ui/Icon";
import { mountIn, type Mount } from "../../core/ui/mounts";

/** The paths each button draws. */
const ICONS = {
  full: "M9.75 2.25h4v4M13.75 2.25l-4.5 4.5M6.25 13.75h-4v-4M2.25 13.75l4.5-4.5",
  unfull: "M13.75 2.25l-4.5 4.5M9.25 3v3.75H13M2.25 13.75l4.5-4.5M6.75 13V9.25H3",
  hide: "M2.75 2.75v10.5M11 5L8 8l3 3M8 8h5.25",
  keep: "M2.75 2.75v10.5M8.5 5l3 3-3 3M11.5 8H5.5",
};

/** The list hidden, or kept open. */
function HideButton({ hidden, set }: { hidden: boolean; set: (on: boolean) => void }) {
  return (
    <button
      className="list-btn lb-hide"
      type="button"
      aria-pressed={hidden ? "true" : "false"}
      title={hidden ? "Keep the list open" : "Hide the list · hover the left edge to show it"}
      aria-label={hidden ? "Keep the list open" : "Hide the list"}
      onClick={() => set(!hidden)}
    >
      <StrokeIcon d={hidden ? ICONS.keep : ICONS.hide} />
    </button>
  );
}

/** Every actor over the whole page, or back (Esc too). */
function FullButton({ full, set }: { full: boolean; set: (full: boolean) => void }) {
  return (
    <button
      className="list-btn lb-full"
      type="button"
      aria-pressed={full ? "true" : "false"}
      title={full ? "Back to the list (Esc)" : "Show every agent full screen"}
      aria-label={full ? "Leave full screen" : "Full screen"}
      onClick={() => set(!full)}
    >
      <StrokeIcon d={full ? ICONS.unfull : ICONS.full} />
    </button>
  );
}

const roots = new Map<HTMLElement, Mount>();
function rootOf(box: HTMLElement): Mount {
  let r = roots.get(box);
  if (!r) {
    box.replaceChildren();
    r = mountIn(box);
    roots.set(box, r);
  }
  return r;
}
/** The hide button drawn into `box` (the column's corner), as the list is now. */
export function drawHideButton(box: HTMLElement, hidden: boolean, set: (on: boolean) => void): void {
  flushSync(() => rootOf(box).render(<HideButton hidden={hidden} set={set} />));
}
/** The Monitor's button drawn into `box` (the top bar's). */
export function drawFullButton(box: HTMLElement, full: boolean, set: (full: boolean) => void): void {
  flushSync(() => rootOf(box).render(<FullButton full={full} set={set} />));
}
