// WHAT THE LIST'S MODULES TAKE OF WHAT IS AROUND THEM (the page's core/features was theirs), in the Sidebar's frame:
//
//   lighthouse        the panel's own (the panel kit's, first party: its system tier as `lighthouse.system`; its docs: a start
//                  box's folders browsed), set as it boots
//   contributions  what apps add to an actor's row -- its menu's commands (the point actor.row) and its badges -- and to
//                  a task's (task), followed (contributions.watch), a command picked run (commands.run), the place in
//                  its app its answer names opened (ui.link), a refusal said (notify.say)
//   apps           the apps found read again (apps.list: their manifests; frame/apps.ts)
//   layout         the page's overlay, Monitor's -- not the Sidebar's to open (the top bar's button): none here
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import { answeredLink, holds } from "@lighthouse/protocol";
import { contributionIcon } from "@lighthouse/ui/contribution-icons";
import type { BadgeShown, Offered } from "./contributions";

let g: LighthouseFirstParty | null = null;
/** The panel's lighthouse, as it connected. */
export function setLighthouse(x: LighthouseFirstParty): void {
  g = x;
}
export const lighthouse = {
  get system() {
    return g!.system;
  },
  get ui() {
    return g!.ui;
  },
  get docs() {
    return g!.docs;
  },
  get origin() {
    return (g as unknown as { origin?: string }).origin || "";
  },
} as unknown as LighthouseFirstParty & { readonly origin: string };

interface Contributed {
  commands: { app: string; label: string; name: string; title: string; icon: string }[];
  menus: { app: string; command: string; on: string; when: string }[];
  badges: (BadgeShown & { group: string; channel: string })[];
}
let now: Contributed = { commands: [], menus: [], badges: [] };
const told = new Set<() => void>();

/** What apps contribute, followed from now on: again a second after it ends. */
export function followContributions(): void {
  const open = () => {
    let s;
    try {
      s = g!.system.contributions.watch((item) => {
        now = { commands: [], menus: [], badges: [], ...(item as unknown as Partial<Contributed>) };
        for (const fn of [...told]) fn();
      });
    } catch {
      setTimeout(open, 1000);
      return;
    }
    void s.done.then(() => setTimeout(open, 1000));
  };
  open();
}

export const contributions = {
  at(point: string, facts: (app: string) => Record<string, unknown>, target: Record<string, unknown>): Offered[] {
    const out: Offered[] = [];
    for (const m of now.menus) {
      if (m.on !== point) continue;
      const cmd = now.commands.find((x) => x.app === m.app && x.name === m.command);
      if (!cmd || !holds(m.when, facts(m.app))) continue;
      out.push({
        app: cmd.app,
        label: cmd.label,
        command: cmd.name,
        title: cmd.title,
        icon: cmd.icon,
        run: () =>
          g!.system.commands
            .run(cmd.app, cmd.name, { ...target, point } as never)
            .then((got: unknown) => {
              // an answer naming a place in the app ({link}: ag://<app>/...): opened there, as a click on that link
              const link = answeredLink(cmd.app, got);
              if (link) void g!.ui.link(link);
              return got;
            })
            .catch((e: unknown) => {
              void g!.system.notify.say(`${cmd.label}: ${String((e as Error).message || e)}`).catch(() => {});
              return null;
            }),
      });
    }
    return out;
  },
  badges(group: string, channel: string): BadgeShown[] {
    return now.badges
      .filter((b) => b.group === group && b.channel === channel)
      .map(({ app, label, badge, title, icon, value, tip }) => ({ app, label, badge, title, icon, value, tip }));
  },
  onChange(fn: () => void): () => void {
    told.add(fn);
    return () => told.delete(fn);
  },
  icon: (name: string, size = 14): Element | null => contributionIcon(name, size),
};

export const apps = {
  load: (): Promise<void> => import("./apps").then((m) => m.readApps()),
};

export const layout = {
  overlayShown: (): string | null => null,
  openOverlay: (): boolean => false,
  closeOverlay: (): void => {},
  placeSlots: (): Promise<void> => Promise.resolve(),
};
