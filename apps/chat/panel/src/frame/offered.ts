// (1.4) WHAT APPS OFFER IN THE PANE'S MENU -- the contribution point `actor.pane`, which Chat draws (the interface's
// README, "Contributions"): the system tier's contributions.watch over the panel's own connection, followed from its
// start (again a second after the platform ends it: a restart); each app's [[menus]] entry `on` "actor.pane" whose
// `when` holds of the pane's actor -- its status, harness, whether it is a coordinator, whether it is in a task with
// the app (`attached`), as actor.row's facts are -- offered as "⋯" in the pane's head (Controls.tsx) or its files bar
// (PaneActs.tsx); one picked, run by its app (commands.run), given the actor alone: {point, channel, group}; the place
// in the app its answer names ({link}) opened, as a click on that link. Its refusal said (notify.say).
import { answeredLink, holds } from "@lighthouse/protocol";
import type { Offered } from "../chat/link";
import { lighthouse } from "../core/features";
import type { PageActor, Pane } from "../core/page/types";
import { paneInfo } from "./pane";
import { say } from "./shim";
import { frameState } from "./ui";
import { statusOf } from "./words";

export const POINT = "actor.pane";
/** How long after the platform ends the stream it is followed again (ms). */
const AGAIN_MS = 1000;

interface Command {
  app: string;
  label: string;
  name: string;
  title: string;
  icon: string;
}
interface Menu {
  app: string;
  command: string;
  on: string;
  when: string;
}
let commands: Command[] = [],
  menus: Menu[] = [];

/** Followed from now on, `changed` told each time what is offered may be other. */
export function follow(changed: () => void): void {
  const open = () => {
    const s = lighthouse.system.contributions.watch();
    s.on((item) => {
      const c = item as { commands?: Command[]; menus?: Menu[] };
      commands = Array.isArray(c.commands) ? c.commands : [];
      menus = Array.isArray(c.menus) ? c.menus.filter((m) => m.on === POINT) : [];
      changed();
    });
    void s.done.then((error) => {
      if (!error || (error as { kind?: string }).kind === "gone") setTimeout(open, AGAIN_MS); // (refused: not again)
    });
  };
  open();
}

/** A command picked, run by its app -- the place in the app its answer names opened (ui.link); its refusal said. */
async function run(app: string, command: string, target: Record<string, unknown>, label: string): Promise<unknown> {
  try {
    const got = await lighthouse.system.commands.run(app, command, target as never);
    const link = answeredLink(app, got);
    if (link) void lighthouse.ui.link(link).catch((e: Error) => say(e.message));
    return got;
  } catch (e) {
    say(`${label}: ${String((e as Error).message || e)}`);
    return null;
  }
}

/** What apps offer in pane `p`'s menu for its actor as it is now. */
export function offeredIn(p: Pane): Offered[] {
  const info = paneInfo(p) as (PageActor & { role?: string | null }) | null;
  if (!menus.length || !info || !p.g || !p.c) return [];
  const apps = new Set(frameState.pane?.apps || []);
  const facts = {
    status: statusOf(info)[0],
    harness: info.harness || "",
    coordinator: info.role === "coordinator",
  };
  const out: Offered[] = [];
  for (const m of menus) {
    const cmd = commands.find((c) => c.app === m.app && c.name === m.command);
    if (!cmd || !holds(m.when, { ...facts, attached: apps.has(m.app) })) continue;
    const target = { point: POINT, channel: p.c, group: p.g };
    out.push({
      app: cmd.app,
      label: cmd.label,
      command: cmd.name,
      title: cmd.title,
      icon: cmd.icon,
      run: () => run(cmd.app, cmd.name, target, cmd.label),
    });
  }
  return out;
}
