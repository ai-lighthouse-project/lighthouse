// What the reader hid in the list (application_layer/server/hiding.py), kept in the platform's own database
// (<home>/lighthouse.db), so every platform on this home -- another port, a restart, another browser -- hides the same:
// the `hidden` of a node of the tree (tree/nodes.ts) -- since S2 of step 35's untie a folder's, a task's or the top's,
// by its node ("folder:<n>", "task:<n>", "all"; "groups:<n>", a folder of groups' before, read as its folder):
//
//     choice    "hidden": hidden by the reader; "shown": kept in view
//
// A group is no place in the list, so none is hidden: its folder was given its mark by the untie (untie.ts). A
// folder's goes with it.
import type { Store } from "../../shared/store.ts";
import { MarkError } from "../errors.ts";
import { kindOf, markedNode, markKey, type Nodes, nodesOf } from "../tree/nodes.ts";

export const CHOICES = ["hidden", "shown"];

export class Hiding {
  private nodes: Nodes;

  constructor(store: Store, now?: () => number) {
    this.nodes = nodesOf(store, now);
  }

  stored(): Record<string, string> {
    const s = this.nodes.read();
    const keyed = [...s.nodes.values()].filter((n) => n.hidden).map((n) => [markKey(s, n.id), n.hidden as string]);
    const found: Record<string, string> = {};
    for (const [k, v] of keyed.sort((x, y) => (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : 0))) found[k] = v;
    return found;
  }

  choose(gatherer: string, choice: string): Record<string, string> {
    if (!gatherer) throw new MarkError("which gatherer?");
    if (choice && !CHOICES.includes(choice)) throw new MarkError(`a choice is one of ${CHOICES.join(", ")}, or empty`);
    this.nodes.change((w) => {
      const id = markedNode(gatherer);
      const kind = kindOf(id);
      if (kind === "group") throw new MarkError(`${gatherer}: a group is no place in the list -- hide a folder`);
      if (kind !== "all" && !w.row(id)) return; // a folder or task no longer there
      w.put(id, { hidden: choice || null });
      w.prune(id);
    });
    return this.stored();
  }
}
