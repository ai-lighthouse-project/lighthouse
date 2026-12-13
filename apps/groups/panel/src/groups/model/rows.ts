// MANAGE GROUPS' ROWS (step 35: the groups alone -- where an actor or a folder is filed is the list's, its group changed
// with "Group…" there; a group has no place in the list): every group but an actor's on its own, by its title, each with
// how many actors and apps it has; a new group's name box first while one is named, a group being renamed with its box
// in place of its name.
import * as H from "./home";
import type { Ctx, Gatherer } from "./types";

export interface MgGroupRow {
  kind: "group";
  key: string;
  g: Gatherer;
  title: string;
  /** "3 actors · 2 apps" (its coordinator agent not counted) */
  says: string;
  /** its title being typed in its box */
  renaming: boolean;
}
export interface MgNamingRow {
  kind: "naming";
  key: "naming";
}
export type MgRow = MgGroupRow | MgNamingRow;

/** What the rows read besides the home: the box being typed in -- a new group's (`g` null), or `rename`'s title. */
export interface ManageView {
  naming: { g: string | null; rename?: string | null } | null;
}

const count = (n: number, one: string) => `${n} ${n === 1 ? one : one + "s"}`;
const byTitle = (x: MgGroupRow, y: MgGroupRow) =>
  x.title.localeCompare(y.title, undefined, { sensitivity: "base" }) || (x.g.name < y.g.name ? -1 : 1);

export function buildManage(ctx: Ctx, mv: ManageView): MgRow[] {
  const groups = ctx.home.gatherers
    .filter((g) => !g.alone)
    .map((g): MgGroupRow => {
      const actors = g.agents.filter((a) => !H.isCoordinator(a)).length,
        apps = ctx.apps(g.name).length;
      return {
        kind: "group",
        key: `g:${g.name}`,
        g,
        title: H.titleOf(g),
        says: [count(actors, "agent"), ...(apps ? [count(apps, "app")] : [])].join(" · "),
        renaming: !!mv.naming && mv.naming.rename === g.name,
      };
    })
    .sort(byTitle);
  const making = !!mv.naming && mv.naming.g === null && !mv.naming.rename;
  return making ? [{ kind: "naming", key: "naming" }, ...groups] : groups;
}
