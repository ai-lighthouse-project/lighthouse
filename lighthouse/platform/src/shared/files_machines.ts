// Which machine a Files instance shows, and the machines it may show instead (definition 1.23: instances.machines and
// instances.move, answered in relationships/access/windows.ts). Files alone: the move is its own instance's, never
// another app's. Every machine this Lighthouse is connected to can show Files -- a full client with a window runs its
// backend there, any other is read through its supervisor (remote_files.ts), one not used as a client of this home too
// (step 34's `used: false`: nothing is placed there, but its files are read as any backend-only machine's) -- so the
// choices are this Lighthouse's own machine first, then each machine listed, its state as the machines service says it
// now. The one shown is listed even where it is gone, so the panel can say where it is.
import { LOCAL, type MachineChoice, type MachinesOffered } from "../interfaces/machines.ts";

export type { MachineChoice } from "../interfaces/machines.ts";

/** The one app whose instance moves between machines (its panel's switcher). */
export const MOVABLE = "files";

/** The machines a Files instance shown on `current` can show (module doc). */
export function filesMachines(machines: MachinesOffered | null, current: string, view?: string): MachineChoice[] {
  const seen = machines?.list() ?? [];
  const choice = (name: string, label: string, why: string | null): MachineChoice => ({
    name,
    label: label || name,
    state: why === null ? "reachable" : "unreachable",
    why,
    current: name === current,
    ...(name === current && view ? { view } : {}),
  });
  const home = seen.find((x) => x.name === LOCAL);
  const out = [choice(LOCAL, home?.label ?? "This Lighthouse", null)];
  for (const x of seen) {
    if (x.name === LOCAL) continue;
    out.push(choice(x.name, x.label, (machines as MachinesOffered).unreachable(x.name)));
  }
  if (!out.some((x) => x.current))
    out.push(choice(current, current, `${current} is not one of this Lighthouse's machines now`));
  return out;
}
