// The contribution points as the page draws them (protocol 1.4): what is offered at a menu point for what it is on --
// each app's [[menus]] entries there whose `when` holds of its facts -- the palette's commands, the top bar's items; and a command the user picked, run (commands.run: the app's own process runs it, given only what it
// was picked on), the place in the app its answer names opened ({link}: ag://<app>/...), its refusal said.
import { answeredLink, holds } from "@lighthouse/protocol";
import { lighthouse } from "../../core/features";
import { layout } from "../layout/provide";
import type { Offered } from "../../core/features/contributions";
import { said } from "./said";
import { contributed } from "./store";

/** A command picked: run by its app, given `target` -- the place in the app its answer names opened, as a click on
 * that link opens it; a refusal said (the app's words) -> what it answered, or null. */
export async function run(app: string, command: string, target: Record<string, unknown>): Promise<unknown> {
  try {
    const got = await lighthouse.system.commands.run(app, command, target as never);
    const link = answeredLink(app, got);
    if (link) layout.openLink(link);
    return got;
  } catch (e) {
    const label = contributed().commands.find((c) => c.app === app)?.label || app;
    said(`${label}: ${String((e as Error).message || e)}`);
    return null;
  }
}

/** The commands offered at menu point `point` for what it is on (module doc). */
export function offeredAt(
  point: string,
  facts: (app: string) => Record<string, unknown>,
  target: Record<string, unknown>,
): Offered[] {
  const c = contributed();
  const out: Offered[] = [];
  for (const m of c.menus) {
    if (m.on !== point) continue;
    const cmd = c.commands.find((x) => x.app === m.app && x.name === m.command);
    if (!cmd || !holds(m.when, facts(m.app))) continue;
    out.push({
      app: cmd.app,
      label: cmd.label,
      command: cmd.name,
      title: cmd.title,
      icon: cmd.icon,
      run: () => run(cmd.app, cmd.name, { ...target, point }),
    });
  }
  return out;
}

/** Every command the palette lists (its manifest's `palette`), by its title -- and the page's own: the overlay's app
 * opened (1.4's slots: the layout's slots.ts). */
export function paletteCommands(): Offered[] {
  const own: Offered[] = (layout.overlayApps?.() || []).map((a) => ({
    app: a.name,
    label: a.label,
    command: "",
    title: `Open ${a.label}`,
    icon: "",
    run: () => Promise.resolve(layout.openOverlay(a.name)),
  }));
  return own.concat(apps());
}
function apps(): Offered[] {
  return contributed()
    .commands.filter((c) => c.palette)
    .map((c) => ({
      app: c.app,
      label: c.label,
      command: c.name,
      title: c.title,
      icon: c.icon,
      run: () => run(c.app, c.name, { point: "palette" }),
    }));
}
