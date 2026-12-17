// What the apps add to the shared screen (protocol 1.4; the interface's README, "Contributions"), as the other features
// draw it at the contribution points they own: the list's actor rows (their menu and badges, until the Sidebar is an
// app), the layout's tabs and panels' frames. Filled by features/contributions/ (its provide.ts), which follows them
// (contributions.watch), draws the compositor's own (the top bar's status, the command palette) and runs a command the
// user picks (commands.run).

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

/** (1.4) The type an HTML5 drag of the page's own carries an item as (JSON: {kind, label, ...}, as ui.drag names one) --
 * an actor's row of the list -- for a panel that takes drops to be given it (features/apps/drag.ts). */
export const ITEM_TYPE = "application/x-lighthouse-item";
/** The root's attribute while such a drag goes: the frames of panels that take drops let it through to their boxes. */
export const ITEM_DRAG = "data-item-drag";
