// What Chat's React parts call of the card around them (types.ts's TurnsHost), made from Chat's host (link.ts) and Chat's
// own: how the actor at work is drawn, an actor's face, a Browser's message, a message's words as matched, the icons;
// the pane showing an actor -- its turn picked, its files and commands folded or shown, its view switched, its head in
// the files' bar; a permission's call and words as the cards show them, and what follows an answer (asking/Cards.tsx).
import { minimizePane } from "../frame/head";
import { frameState } from "../frame/ui";
import { MIN_TIP } from "./Controls";
import { setFilesTurn } from "./files-view";
import { P, type Pane } from "./link";
import { readOnce } from "./watch";
import type { Ask } from "./asking/ask";
import { permissionVerb as permissionVerbOf } from "@lighthouse/ui/words";
import type { TurnsHost } from "./types";
import { chatView, offeredViews, setChatView } from "./views";

/** A message as the user typed it, to match what was sent with what is stored (the server gives the user's words as
 * typed: harness_kit's): "!echo hi" the same as "! echo hi". */
export const typedAs = (text: unknown): string =>
  String(text ?? "")
    .trim()
    .replace(/^!\s*/, "! ");

/** Whether two say the same: their start, as a stored message is clipped. */
export const sameWords = (a: unknown, b: unknown): boolean => typedAs(a).slice(0, 200) === typedAs(b).slice(0, 200);

/** What a permission is for, after "asks to": by the call's shape (@lighthouse/ui's words), else its call as Chat titles
 * it. */
export const permissionVerb = (ask: Ask): string => permissionVerbOf(ask, P().callTitle(ask));

const nav = (typeof navigator === "undefined" ? {} : navigator) as Partial<Navigator> & {
  userAgentData?: { platform?: string };
};
/** The key that opens beside: ⌘ on a Mac (or an iPhone or iPad), else Ctrl -- as the page's (core/page/dom.ts). */
export const BESIDE_KEY = /mac|iphone|ipad/i.test(nav.userAgentData?.platform || nav.platform || "") ? "⌘" : "Ctrl";

/** The pane showing the actor keyed `actor`. */
export const paneKeyed = (actor: string): Pane | null =>
  P()
    .panes()
    .find((p) => P().paneKey(p) === actor) || null;

/** The pane's head, for the bar on top of the conversation (Tools.tsx, side/PaneActs.tsx): with a panel open above the
 * panes, not in a snapshot. */
function paneActs(actor: string): ReturnType<TurnsHost["paneActs"]> {
  const page = P(),
    p = paneKeyed(actor);
  if (page.snapshot || !page.topShown() || !p) return null;
  const now = chatView(p).id;
  return {
    views: offeredViews(p)
      .filter((v) => !v.more || v.id === now)
      .map(({ id, name, description, icon }) => ({ id, name, description, icon })),
    current: now,
    details: !!p.details,
    detailsTitle: page.detailsTip,
    minimize: page.canMinimize(p) ? MIN_TIP : null,
    closeTitle: frameState.pane?.closeable ? p.close.title : null,
    minimizePane,
    show: (id) => setChatView(p, id),
    toggleDetails: () => page.setDetails(p, !p.details),
    doMinimize: () => page.setChatMin(p, true),
    close: () => p.close.click(),
    offered: page.offered(p),
    contributionIcon: (name, size) => page.contributionIcon(name, size),
  };
}

const host: TurnsHost = {
  avatarMode: () => P().avatarMode(),
  actors: (group) => P().actors(group),
  typedAs,
  sameWords,
  get icons() {
    return P().icons as Record<string, string>;
  },
  beside: BESIDE_KEY,
  crewFace: (a) => P().crewFace(a),
  appWords: (text) => P().appWords(text),
  appNotice: (sender) => P().appNotice(sender),
  appMessage: (sender) => P().appMessage(sender),
  // a turn picked, the view switched, the head: the pane's showing the actor
  setFilesTurn: (actor, n) => {
    const p = paneKeyed(actor);
    return p ? setFilesTurn(p, n) : Promise.resolve();
  },
  setChatView: (id, channel) => {
    const p = P().paneWith(channel);
    return p ? setChatView(p, id) : undefined;
  },
  paneActs,
  permissionVerb,
  get PermissionCall() {
    return P().PermissionCall;
  },
  // an answer sent: what it changed comes on the actor's stream; the page paused, the actor read once
  answered: (channel) => {
    const k = P().paneKey(P().paneWith(channel));
    return k && !P().live() && !P().snapshot ? readOnce(k).then(() => P().redraw()) : Promise.resolve();
  },
};
export const CHAT_HOST: TurnsHost = Object.freeze(host);
