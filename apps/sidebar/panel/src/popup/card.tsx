// The hover card's own page (list/card-popup.ts): the Sidebar's popup "card", this app's page again in a frame the page
// places beside the list's column. It has no connection of its own: what it draws comes from the panel that opened it,
// over their port (CardWire: the home as the card reads it, and the answers to what it asks of the panel), drawn by the
// list's own card (Card.tsx) -- and what the reader does in it goes back that way (CardSaid): a press, a name typed,
// the pointer on it or off it, the focus in it or out, its menu open.
import type { LighthousePopupSelf } from "@lighthouse/kit/lighthouse";
import { tildePath } from "@lighthouse/ui/highlight";
import { executorOf } from "@lighthouse/ui/home/executors";
import { folderById } from "@lighthouse/ui/home/tree";
import { startsIn } from "../list/folder-groups";
import { createElement } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { appNamed, takeApps } from "../frame/apps";
import { Card } from "../list/Card";
import type { CardSaid, CardWire, Keys } from "../list/card-wire";
import type { CardHost, CardWhat } from "../list/CardParts";
import { L } from "../list/link";
import { LIST_HOST } from "../list/list-host";
import { taskById } from "../list/tasks";
import type { AnyEvent } from "../list/host";
import type { ListCtx } from "../list/types";
import { setPopupPage } from "../list/where";
import { askingKeys, takeKeys } from "./keys";
import { state } from "../page/state";

const keysOf = (ev: AnyEvent | null | undefined): Keys => {
  const e = (ev || {}) as { altKey?: boolean; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean };
  return { alt: !!e.altKey, shift: !!e.shiftKey, ctrl: !!e.ctrlKey, meta: !!e.metaKey };
};
/** Markup the panel made (a mark, an icon) as a node again. */
export function nodeOf(html: string | undefined): Node {
  const t = document.createElement("template");
  t.innerHTML = html || "";
  return t.content;
}

/** The card drawn in a node of its own from what the panel hands it, each time it does; what the reader does handed
 * back. */
export function startCard(popup: LighthousePopupSelf): void {
  const node = document.createElement("div");
  node.className = "actor-card popup";
  node.id = "actor-card";
  document.body.prepend(node);
  const root = createRoot(node);
  const say = (m: CardSaid) => popup.post(m);
  const act = (name: string, ...args: unknown[]) => say({ act: name, args });
  let drawing = 0,
    focused = false,
    hovered = false,
    asked = ""; // (the box or question the keys were last asked for)
  const focusSaid = () => {
    const now = document.hasFocus() && node.contains(document.activeElement);
    if (now !== focused) say({ focus: (focused = now) });
  };
  node.addEventListener("pointerenter", () => hovered || say({ hover: (hovered = true) }));
  node.addEventListener("pointerleave", () => hovered && say({ hover: (hovered = false) }));
  document.addEventListener("focusin", focusSaid);
  document.addEventListener("focusout", () => setTimeout(focusSaid, 0));
  window.addEventListener("blur", () => setTimeout(focusSaid, 0));
  setPopupPage((open) => {
    say({ menu: open });
    if (open) takeKeys(() => node.querySelector<HTMLElement>(".br-menu.here [role=menuitem]"));
  });

  popup.onMessage((m) => {
    const w = m as CardWire;
    state.home = w.home; // (what the list's modules read of it: the harnesses, the home's directory)
    takeApps(w.found);
    const opened = new Set(w.opened);
    const ctx: ListCtx = {
      home: w.home,
      snapshot: w.snapshot,
      now: () => Date.now() / 1000,
      seenAt: w.seenAt,
      opened: (a) => !!a.key && opened.has(a.key),
      apps: (gname) => (gname === w.g ? w.apps : []),
    };
    const what = whatOf(w, ctx);
    if (!what) {
      root.render(null);
      return;
    }
    const P = LIST_HOST;
    const host: CardHost = {
      snapshot: w.snapshot,
      hovers: () => true,
      besideKey: w.besideKey,
      harnessName: P.harnessName,
      ago: P.ago,
      avatarSrc: P.avatarSrc,
      harnessLogo: P.harnessLogo,
      appFace: P.appFace,
      appMark: P.appMark,
      icon: P.icon,
      saveIcon: P.saveIcon,
      hideIcon: P.hideIcon,
      closeIcon: P.closeIcon,
      ctx,
      nameNote: () => w.nameNote,
      tabAt: (k) => w.tabs[k] ?? null,
      cwdOf: (a) => a.cwd || a.session?.cwd || "",
      tilde: (p) => tildePath(p, w.home.home_dir || ""),
      actorLogo: (a) => L.appActors.actorLogo(a),
      pick: (g, c, ev) => act("pick", g, c, keysOf(ev)),
      selectApp: (g, o, ev) => act("selectApp", g, o.id, keysOf(ev)),
      appPanelMenu: (g, o, ev) => {
        // (the page's menu of the app's panel, where the press was: the panel's to ask, the card gone as it opens)
        const e = ev as MouseEvent;
        e.preventDefault();
        e.stopPropagation();
        act("appPanelMenu", g, o.id, e.clientX, e.clientY);
      },
      closeApp: (g, o) => act("closeApp", g, o.id),
      setSaved: (g, a, on) => act("setSaved", g, a.channel, on),
      closeActor: (g, a, how) => act("closeActor", g.name, a.channel, how),
      togglePick: (g, a) => act("togglePick", g.name, a.channel),
      dragEnd: () => {},
      dropLeave: () => {},
      // put away once what the press does has gone to the panel (a row's click hides the card, then shows its item):
      // the hide first, the panel has the page close the card, and is told so -- its end of their port closed, what
      // came after the hide on it dropped -- on the page's own way, which may beat the port's messages (Firefox's)
      cardHide: () => queueMicrotask(() => act("cardHide")),
      openNotice: (g, id, n) => act("openNotice", g, id, n),
      dismissNotice: (g, id, n) => act("dismissNotice", g, id, n),
      startInfo: () => w.start,
      startPress: (g, f) => act("startPress", g.name, f ? f.id : null),
      executor: (g, a) => executorOf(ctx, g.name, a, (app) => !!appNamed(app)?.executor),
      executorPress: (g, a) => act("executorPress", g.name, a.channel),
      editIn: (e) => act("editIn", e),
      editTyped: (v) => act("editTyped", v),
      editEnd: (keep) => act("editEnd", keep),
      // the reader leaving it -- not a draw taking it away, nor the window going to the back (it comes back focused),
      // nor the page focusing this frame as the keys are asked of it
      editBlur: (e) => {
        if (!drawing && !askingKeys() && document.hasFocus()) act("editBlur", e.n);
      },
      deleteFolder: (id) => act("deleteFolder", id),
      reopenFolder: (id) => act("reopenFolder", id),
      pressClose: (f) => act("pressClose", f.id),
      setHidden: (id, hide) => act("setHidden", id, hide),
      railDrill: (at) => act("railDrill", at),
      openInRail: (id) => act("openInRail", id),
      treeToggle: (id) => act("treeToggle", id),
      closeAsk: () => w.closeAsk || { said: "", where: "" },
      closeGo: (f) => act("closeGo", f.id),
      closeCancel: () => act("closeCancel"),
      askFocus: (which) => act("askFocus", which),
      askOut: (ev) => {
        if (drawing || askingKeys() || (ev.relatedTarget && node.contains(ev.relatedTarget as Node))) return;
        setTimeout(focusSaid, 0);
        act("askOut");
      },
    };
    node.classList.toggle("live", w.live);
    node.setAttribute("role", w.live ? "group" : "tooltip");
    if (w.label) node.setAttribute("aria-label", w.label);
    else node.removeAttribute("aria-label");
    drawing++;
    try {
      flushSync(() => root.render(createElement(Card, { m: { what, edit: w.edit }, host })));
    } finally {
      drawing--;
    }
    // a name box opened, or a folder's × asking (Cancel in focus, as the list's question has it): the keys asked of
    // the page for it
    const ask = w.edit ? `edit ${w.edit.n}` : w.closeAsk ? "ask" : "";
    if (ask && ask !== asked)
      takeKeys(() => node.querySelector<HTMLElement>(w.edit ? "input.c-box" : '.f-ask [data-ask="cancel"]'));
    asked = ask;
  });
}

/** Which card the panel asked for, found in what it handed over (none: gone meanwhile). */
function whatOf(w: CardWire, ctx: ListCtx): CardWhat | null {
  const v = w.what;
  if (v.kind === "folder") {
    const f = folderById(ctx, v.f);
    return f
      ? {
          kind: "folder",
          g: startsIn(ctx, f.id),
          f,
          live: v.live,
          opened: new Set(v.opened),
          asking: v.asking,
          here: v.here,
        }
      : null;
  }
  const g = w.home.gatherers.find((x) => x.name === w.g);
  if (!g) return null;
  switch (v.kind) {
    case "actor": {
      const a = g.agents.find((x) => x.channel === v.a);
      return a ? { kind: "actor", g, a, shown: v.shown } : null;
    }
    case "task": {
      const t = taskById(ctx, v.t);
      return t ? { kind: "task", g, t } : null;
    }
    case "app": {
      const o = w.apps.find((x) => x.id === v.o);
      return o ? { kind: "app", g, o } : null;
    }
  }
}
