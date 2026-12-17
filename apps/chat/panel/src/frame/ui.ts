// WHAT THE PAGE TELLS THE PANEL, followed: the agent pane it draws (the system tier's ui.pane: its agent, the view picked
// for it, whether it can be minimized now), every group's actors (ui.all_actors: whom a message between actors names),
// the theme (ui.theme: its mode, colours and how an actor at work is drawn), the panel's mode (ui.mode: whole, or
// minimized to its own small form), and Chat's own setting (settings.get: how its earlier turns start). Each kept in
// `frameState`; a change handed to what draws with it (`told`). The actors are also what a link to one in a message is
// drawn with (@lighthouse/ui's actor-links.ts: its avatar, its name): those links drawn again as they change.
import { actorsChanged, setActors, type KnownActor } from "@lighthouse/ui/actor-links";
import { lighthouse } from "../core/features";
import type { PageGatherer, PageHome } from "../core/page/types";
import type { AgentOwn } from "../details/types";
import { harnessesOf } from "../chat/data";
import { setChatStyle } from "../chat/style";

/** The agent pane as the page has it (ui.pane's item). */
export interface PaneSaid {
  group: string | null;
  channel: string | null;
  view: string | null;
  minimizable: boolean;
  closeable?: boolean;
  /** the page's own pane with no other beside it: its head names no one */
  alone?: boolean;
  /** the pane in focus */
  focused?: boolean;
  /** an app's panel open above the panes: the head in Chat's files bar */
  top?: boolean;
  /** the apps of the task its actor is in (what contributes to its menu says of them: `attached`) */
  apps?: string[];
  /** the page at a phone's width: its narrow layout (the pane's too) */
  narrow?: boolean;
  /** (step 25.4) what its agent is made of and given, read off the home: its executor, the machines it can be moved to,
   * the other apps given to it (Details' agent section); null: none to tell */
  own?: AgentOwn | null;
}
/** Every group's actors (ui.all_actors' item). */
interface AllActors {
  gatherers: { name: string; agents: Record<string, unknown>[] }[];
  harnesses?: unknown[];
  home_dir?: string;
  cwd?: string;
}
interface ThemeSaid {
  mode: "light" | "dark";
  vars?: Record<string, string>;
  avatar?: string;
}

/** What the frame has of the page around it, as last told. */
export const frameState = {
  /** ui.pane has said which agent (or none) */
  told: false,
  pane: null as PaneSaid | null,
  /** the view picked here and told the page (ui.set_view), till the page tells it back: its own word on the view */
  viewAsked: null as string | null,
  minimizable: false,
  /** "whole", or "compact": minimized, its own small form shown */
  mode: "whole",
  actors: null as AllActors | null,
  /** the look: how an actor at work is drawn */
  avatar: "simple",
  /** Chat's earlier turns: "messages" or "whole" (its setting) */
  earlier: "messages",
  /** what the terminals' view reads of the home: whether the platform runs terminals here */
  terminals: true as boolean | undefined,
  /** the home as the pane's parts read it: the harnesses' facts (Chat's stream's) and every group's actors */
  home(): PageHome | null {
    const h = harnessesOf();
    const gatherers = (this.actors?.gatherers || []) as unknown as PageGatherer[];
    return {
      gatherers,
      harness_info: h ? h.harness_info : {},
      harness_default: h ? h.harness_default : "",
      harnesses: h?.harnesses,
      terminals: this.terminals,
      home_dir: this.actors?.home_dir,
      cwd: this.actors?.cwd,
    } as unknown as PageHome;
  },
};

/** What follows a change: the pane given another agent or view, the theme, the mode, the actors, the setting. */
export interface Told {
  pane(now: PaneSaid | null, was: PaneSaid | null): void;
  theme(t: ThemeSaid): void;
  mode(mode: string): void;
  actors(): void;
  earlier(): void;
  chatStyle?(): void;
}

/** An actor as a link to it is drawn: its id, its name (else what it was asked first), avatar, group, status and role
 * (a coordinator agent's avatar in its hexagon). */
function knownActor(group: string, a: Record<string, unknown>): KnownActor {
  const name = a.name as { text?: string } | string | null | undefined,
    status = a.status as readonly string[] | null | undefined;
  return {
    channel: String(a.channel || ""),
    name: (typeof name === "string" ? name : name?.text) || String(a.last_user_message || "").split("\n")[0] || null,
    avatar: (a.avatar as string | null) || null,
    group,
    status: Array.isArray(status) ? status[1] || null : null,
    role: (a.role as string | null) || null,
  };
}
let linked: { from: AllActors | null; list: KnownActor[] } = { from: null, list: [] };
/** Every group's actors as links to them are drawn: read again only when the page has told new ones. */
function knownActors(): KnownActor[] {
  const all = frameState.actors;
  if (linked.from !== all)
    linked = { from: all, list: (all?.gatherers || []).flatMap((g) => g.agents.map((a) => knownActor(g.name, a))) };
  return linked.list;
}

/** Each followed, from now: what is now first, then each change. */
export function follow(told: Told): void {
  setActors(knownActors);
  lighthouse.system.ui.pane((item) => {
    const was = frameState.pane,
      now = (item as unknown as PaneSaid | null) || null;
    frameState.told = true;
    frameState.pane = now;
    frameState.minimizable = !!now?.minimizable;
    told.pane(now, was);
  });
  lighthouse.system.ui.allActors((item) => {
    frameState.actors = (item as unknown as AllActors | null) || null;
    told.actors();
    actorsChanged(); // (the links to them drawn again)
  });
  lighthouse.system.ui.theme((item) => {
    const t = item as unknown as ThemeSaid;
    if (!t) return;
    document.documentElement.dataset.theme = t.mode;
    frameState.avatar = t.avatar === "acting" ? "acting" : "simple";
    told.theme(t);
  });
  lighthouse.ui.mode((mode) => {
    frameState.mode = String(mode || "whole");
    told.mode(frameState.mode);
  });
  const earlier = (s: Record<string, unknown>) => {
    const next = s.earlier_turns === "whole" ? "whole" : "messages";
    const styleChanged = setChatStyle(s.chat_style, s.terminal_background_light, s.terminal_background_dark);
    if (frameState.earlier !== next) {
      frameState.earlier = next;
      told.earlier();
    } else if (styleChanged) {
      told.chatStyle?.();
    }
  };
  lighthouse.settings.get().then(earlier, () => {});
  lighthouse.settings.onChange((s) => earlier(s as Record<string, unknown>));
}
