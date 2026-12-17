// Starting groups for the top of the sidebar and its folders.
import { ALONE, startGroupOf, topGroup, type StartHome } from "@lighthouse/ui/home/folder-groups";
import { nodeOf } from "@lighthouse/ui/home/list";
import type { Gatherer, ListCtx } from "./types";

const homeOf = (ctx: ListCtx) => ctx.home as StartHome;
/** A real group (not one on its own) by its name. */
const realNamed = (ctx: ListCtx, name: string): Gatherer | null =>
  ctx.home.gatherers.find((g) => g.name === name && !g.alone) || null;

/** The group the list's top starts things in: the home's start group, where it is a group (else none: on its own). */
export function startOf(ctx: ListCtx): Gatherer | null {
  const name = topGroup(homeOf(ctx));
  return name === ALONE ? null : realNamed(ctx, name);
}

/** The group the latest active of the home's groups: what one on its own runs under, with nothing selected. */
const latestGroup = (ctx: ListCtx): Gatherer | null =>
  [...ctx.home.gatherers.filter((g) => !g.alone)].sort((x, y) => (y.last || 0) - (x.last || 0))[0] || null;

/** The group a "+" in folder `id` (null: the list's top) starts in to begin with -- its folder's (startGroupOf) -- or,
 * on its own there or that group not made yet, the one what starts runs under (the latest active); null: no group. */
export function startsIn(ctx: ListCtx, id: number | null): Gatherer | null {
  const name = startGroupOf(homeOf(ctx), nodeOf(id));
  return (name !== ALONE && realNamed(ctx, name)) || latestGroup(ctx);
}
