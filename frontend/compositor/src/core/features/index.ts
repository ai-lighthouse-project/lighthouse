// WHAT THE PAGE'S FEATURES SHARE BY TYPE (and the page's connection): the shapes of what one asks another -- what the
// page shows, where things start, a change of groups, the keys of a press, a command offered, a badge -- typed here, in
// the page's own terms (core/page/types.ts). The calls themselves each feature exports, as its provide.ts's part, and
// the others import (features/ is one element of the boundary lint: the compositor's own modules import one another).
// The page's `lighthouse` (./lighthouse.ts) is filled as the page starts (app/start.ts), before any feature starts.

/** `part` filled with `given`, whole. */
export function provide<T extends object>(part: T, given: T): void {
  Object.defineProperties(part, Object.getOwnPropertyDescriptors(given));
}

export type { GroupsChange, GroupApp, Keys } from "./home";
export type { NewTabShown, Shown, StartPlace } from "./layout";
export { lighthouse, type PageLighthouse } from "./lighthouse";
export { ITEM_DRAG, ITEM_TYPE, type Offered, type BadgeShown } from "./contributions";
