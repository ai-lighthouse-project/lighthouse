// What apps add to the list's rows (protocol 1.4; the interface's README, "Contributions"): an actor's menu ("⋯": the
// point actor.row) and its badges -- the Sidebar's to draw, as Lighthouse's own points' owner. Followed by frame/features.ts
// (contributions.watch), a command picked run there (commands.run).

/** A command offered at a point: the app's, its title and icon, and how it is run, given what it was picked on. */
export interface Offered {
  app: string;
  label: string;
  command: string;
  title: string;
  icon: string;
  run(): Promise<unknown>;
}
/** A badge an app set on an actor. */
export interface BadgeShown {
  app: string;
  label: string;
  badge: string;
  title: string;
  icon: string;
  value: string;
  tip: string;
}
/** (1.4) The type an HTML5 drag of a row carries its item as (JSON: {kind, label, ...}, as ui.drag names one). */
export const ITEM_TYPE = "application/x-lighthouse-item";
/** The root's attribute while such a drag goes. */
export const ITEM_DRAG = "data-item-drag";
