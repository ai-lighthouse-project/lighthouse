// ------------------------------------------------------------------ apps' actors
// An actor an app started (application_layer/server/app_agents.py: DocWriter's, say) is an ordinary actor -- its Chat, Terminal and
// History -- attached to the app's instance, whose panel is in the row above the panes (features/layout/panes.js). The
// page knows it by its session's role (asked.ts's roleOf) and shows it as the app's manifest says, naming no app: its
// mark on the actor's avatar (`appMark`), and what it was asked, in the list, out of the message the app's page wrote
// (`appAsked`: the manifest's [asked]).
import { avatarSrc } from "@lighthouse/ui/stage/model";
import { SNAPSHOT } from "../../core/page/state";
import { el } from "../../core/page/dom";
import { harnessBadge, harnessLogo } from "../../core/page/harness";
import type { PageActor } from "../../core/page/types";
import { askedFrom, askedOfFrom, roleOf, type AskingApp, type SaidBy } from "./asked";
import * as appHost from "./host";

/** An app as the host lists it, with what of its manifest these read. */
type App = appHost.AppInfo & AskingApp;
const apps = (): App[] => (SNAPSHOT ? [] : (appHost.found() as App[]));

/** The actor's avatar (avatars.ts; in its frame, a coordinator agent's in a hexagon: @lighthouse/ui's `avatarSrc`), its
 * harness's badge small at the corner; an actor with none (no picture to give, or a snapshot from before them) has its
 * harness's mark alone. */
export function actorLogo(a: PageActor): Element {
  const src = avatarSrc(a);
  if (!src) return harnessLogo(a.harness);
  const mark = appMark(a); // an app's actor: its app's mark
  return el(
    "span",
    { class: "logo avatar" + (mark ? " app-agent" : "") },
    el("img", { src, alt: "", draggable: "false" }),
    mark,
    harnessBadge(a.harness),
  );
}
/** The app and instance an actor's role names (all it reads of the actor: its session's role); null for an actor of
 * none. */
export const appRole = (
  info: { session?: { role?: string | null } | null } | null | undefined,
): { app: string; key: string } | null => roleOf(info && info.session && info.session.role);
/** The app an actor's role names, if it is one the page knows (host.ts): its manifest, as /api/apps lists it. */
const appOfActor = (info: PageActor): App | null => {
  const r = appRole(info);
  return r && !SNAPSHOT ? (appHost.named(r.app) as App | undefined) || null : null;
};
/** The app's mark on an actor's avatar: its manifest's `mark`, from the platform's own origin. */
function appMark(info: PageActor): HTMLImageElement | null {
  const app = appOfActor(info);
  if (!app || !app.mark) return null;
  return el("img", {
    class: "app-badge",
    src: `/apps/mark/${encodeURIComponent(app.name)}.svg`,
    alt: app.label,
    title: app.label,
    draggable: "false",
  });
}
/** Who the actor's record says its last message is from (the home's `last_user_by`; step 30), null: none said. */
const byOf = (info: unknown): SaidBy | null => (info as { last_user_by?: SaidBy | null } | null)?.last_user_by ?? null;
/** What in an app a message an app wrote is about (a Notes line): {app, item}; null for none -- by the actor's record
 * (`info`) where it says an app sent it, else as its words say. */
export const appAskedOf = (text: unknown, info?: unknown): { app: string; item: string } | null =>
  askedOfFrom(apps(), text, byOf(info));
/** What an actor was asked, as the list shows it: an app's words in a message it wrote, an app's own message as its
 * kind's line says it -- by the actor's record (`info`), else as its words say -- any other message as it is. */
export const appAsked = (info: unknown, text: string | null | undefined): string | null | undefined =>
  askedFrom(apps(), text, byOf(info));
