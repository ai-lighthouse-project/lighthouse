// THE PANE'S HEAD: whose it is (its actor's avatar and name -- none for the page's own pane alone, whose actor the
// list's selection says), its view's controls (Chat's: Controls.tsx, drawn with the card) and its ×, which closes the
// pane, the actor left open (ui.close: the page closes it).
import { avatarSrc, frameOf } from "@lighthouse/ui/stage/model";
import { lighthouse } from "../core/features";
import { el } from "../core/page/dom";
import { harnessBadge, harnessLogo, harnessName } from "../core/page/harness";
import type { PageActor, Pane } from "../core/page/types";
import { strokeIcon } from "../core/page/icons";
import { paneInfo } from "./pane";
import { saidApp } from "./shim";
import { frameState } from "./ui";

/** The app an actor's role names (app_agents.py's {"app", "key"}, or an app's own older {"<name>": key}). */
function roleApp(info: PageActor): string | null {
  const raw = info.session && (info.session as { role?: string | null }).role;
  if (!raw || raw[0] !== "{") return null;
  try {
    const r = JSON.parse(raw);
    if (r && typeof r.app === "string") return r.app;
    const ks = r ? Object.keys(r) : [];
    return ks.length === 1 ? ks[0] : null;
  } catch {
    return null;
  }
}
/** The actor's avatar (in its frame: a coordinator agent's in a hexagon), its harness's badge small at the corner (an
 * app's actor: its app's mark too); one with none, its harness's mark alone. */
export function actorLogo(a: PageActor): Element {
  const src = avatarSrc(a);
  if (!src) return harnessLogo(a.harness);
  const app = roleApp(a),
    said = app ? saidApp(app) : null;
  const mark =
    said && said.mark
      ? el("img", {
          class: "app-badge",
          src: said.mark,
          alt: said.label,
          title: said.label,
          draggable: "false",
        })
      : null;
  return el(
    "span",
    { class: "logo avatar" + (mark ? " app-agent" : "") },
    el("img", { src, alt: "", draggable: "false" }),
    mark,
    harnessBadge(a.harness),
  );
}

/** The head says whose the pane is -- not the page's own pane alone. */
export function drawWho(p: Pane): void {
  p.close.hidden = !frameState.pane?.closeable;
  const info = frameState.pane?.alone ? null : paneInfo(p);
  const sig = JSON.stringify([
    p.g,
    p.c,
    info && [info.avatar, frameOf(info), info.harness, info.last_user_message, info.name && info.name.text],
  ]);
  if (sig === p.drawn.who) return;
  p.drawn.who = sig;
  const named = info?.name?.text;
  p.who.replaceChildren(
    ...(info
      ? [
          actorLogo(info),
          el("span", {
            class: "tx",
            text: named || info.last_user_message || info.channel,
          }),
        ]
      : []),
  );
  p.who.title = info
    ? [named, info.last_user_message, `${harnessName(info.harness)} · ${p.g} · ${info.channel}`]
        .filter(Boolean)
        .join("\n")
    : "";
}

export const minimizePane = () => void lighthouse.ui.close().catch(() => {});

export function start(p: Pane): void {
  p.close.title = "Close session";
  p.close.setAttribute("aria-label", p.close.title);
  p.close.hidden = true;
  p.close.addEventListener("click", () => {
    if (p.c && frameState.pane?.closeable) void lighthouse.ui.close({ channel: p.c }).catch(() => {});
  });
  const minimize = el(
    "button",
    {
      type: "button",
      class: "pane-minimize",
      title: "Minimize pane · remove from the tab",
      "aria-label": "Minimize pane",
      onclick: minimizePane,
    },
    strokeIcon("M4 8h8", 16),
  );
  p.close.before(minimize);
}
