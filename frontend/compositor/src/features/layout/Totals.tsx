// THE TOP BAR'S COUNTS (#top-totals), beside its logo: every shown group's actors open, counted by what they do --
// waiting for the reader, stopped on an error, apps notified, running (Lighthouse's working mark, three meteors orbiting
// a sun, as on a list row), running only in the background, finished and not yet seen -- each a mark and a number, none
// for a state no actor is in.
// Idle actors need nothing, so they are counted only in the bar's one tooltip, which names every count; shown only when
// nothing else is (the bar keeps something to point at, which slides a hidden list out).
import { flushSync } from "react-dom";
import type { Totals } from "@lighthouse/ui/home/groups";
import { mountIn, type Mount } from "../../core/ui/mounts";

/** Each count with any: [how many, its class, what they do]. */
export function totalsSaid(t: Totals): [number, string, string][] {
  const told = t.notified;
  const counts: [number, string, string][] = [
    [t.asking, "asking", "waiting for you"],
    [t.error, "error", "stopped on an error"],
    [
      told,
      "notified",
      told === 1 ? "app with a notification you haven't seen" : "apps with a notification you haven't seen",
    ],
    [t.running, "running", "running"],
    [t.background, "background", "running in the background"],
    [t.finished, "finished", "finished, not yet seen"],
    [t.idle, "idle", "idle"],
  ];
  return counts.filter(([k]) => k);
}

function Count({ k, cls }: { k: number; cls: string }) {
  return (
    <span className={`count ${cls}`}>
      <i aria-hidden="true" />
      {String(k)}
    </span>
  );
}

export function TotalsChips({ t }: { t: Totals }) {
  const counts = totalsSaid(t);
  const needs = counts.filter(([, cls]) => cls !== "idle");
  return (needs.length ? needs : counts).map(([k, cls]) => <Count key={cls} k={k} cls={cls} />);
}

let root: Mount | null = null;
/** The counts drawn into `box` at once, its title naming every count. */
export function drawTotals(box: HTMLElement, t: Totals): void {
  if (!root) {
    box.replaceChildren();
    root = mountIn(box);
  }
  const r = root;
  flushSync(() => r.render(<TotalsChips t={t} />));
  const said = totalsSaid(t).map(([k, , what]) => `${k} ${what}`);
  if (said.length) {
    box.title = said.join(" · ");
    box.setAttribute("aria-label", `Every group's agents: ${said.join(", ")}`);
  } else {
    box.removeAttribute("title");
    box.removeAttribute("aria-label");
  }
}
