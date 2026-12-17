// What the contributions do for the other features: the commands offered in the menu of a point (offeredAt), told
// each time what is contributed changes, a contribution icon as a node.
import { contributionIcon } from "@lighthouse/ui/contribution-icons";
import { offeredAt } from "./points";
import { onChange } from "./store";

// (each a call made as it is when called: a module of an import cycle may not have run yet when this one does)
export const contributions = {
  at: (...a: Parameters<typeof offeredAt>) => offeredAt(...a),
  onChange: (fn: () => void) => onChange(fn),
  icon: (name: string, size?: number): Element | null => contributionIcon(name, size),
};
