// What the apps' host does for the other features: the apps found read (again), whether they have been read once
// (Chat's among them: what draws the agents' panes), the app drawing a place of the screen's own (its `[panel] slot`),
// and (reach.tsx) whether this browser reaches the apps' origins at all.
import { found, inSlot, load, readYet, slotted } from "./host";
import { watchReach } from "./reach";

// (each a call made as it is when called: a module of an import cycle may not have run yet when this one does)
export const apps = {
  load: (gatherer?: string) => load(gatherer),
  readYet: () => readYet(),
  inSlot: (slot: string) => inSlot(slot),
  watchReach: () =>
    void watchReach(() => [...found(), ...slotted()].map((a) => a.origin).filter((o): o is string => !!o)),
};
