// THE PANE DRAWN (the page's features/page/main-view.ts, for the panel's one pane): its view is its actor's
// conversation (Chat's card) -- all of it, the message box under it where the actor can be messaged here -- or another
// of its views; what it is, what ag saw and did for it, the details panel beside it (opened from the head's ⓘ).
// Minimized (the page's word: ui.mode), its own small form (mini.ts): the message box, the last lines, the avatar.
import { lighthouse } from "../core/features";
import { key, parse as parseKey } from "../core/model/keys";
import { el } from "../core/page/dom";
import { useShown } from "../core/model/items";
import type { PageActor, Pane } from "../core/page/types";
import { chatCard, chatAtEnd, chatToEnd } from "../chat/chat";
import { linesDue, interrupt } from "../chat/files-view";
import { CHAT_VIEWS, chatView, setChatView } from "../chat/views";
import { viewOf } from "../chat/data";
import { drawDetails } from "../details/mount";
import { useNotes } from "../transcript/TranscriptView";
import { chatMin } from "./mini";
import { agentLoading, loadAgent, mainSignature, render } from "./data";
import { patch } from "./patch";
import { keepingPlace } from "./place";
import { allPanes, drawingIn, paneAt, paneInfo, paneKey, forChat } from "./pane";
import { say } from "./shim";
import { frameState } from "./ui";
import { tellOpened } from "./opened";

/** The pane's view drawn: its actor's chat card (and Details), or no actor yet. */
export function renderPane(p: Pane): void {
  const main = p.main,
    c = p.c;
  if (!c) {
    // no actor in it yet: the page has not said which, or knows none yet (its home not come) -- a pane the page shows
    // has an actor, and one with none it puts out of sight (its tab's new-tab page)
    p.controls.replaceChildren();
    patch(main, [el("div", { class: "empty", text: "Loading…" })]);
    return;
  }
  drawingIn(p, () => {
    if (chatMin(p) && linesDue(forChat(p))) {
      // minimized, its last lines not come (its files and view not loaded yet): its "Loading…" kept till they have,
      // not its strip drawn without them -- which would grow as they came
      patch(main, [el("div", { class: "empty", text: "Loading…" })]);
      return;
    }
    const info = paneInfo(p) || {};
    const kids = [chatCard(forChat(p), info as never), ...(p.details && !chatMin(p) ? [detailsPanel(p, info)] : [])];
    const open = new Set([...main.querySelectorAll<HTMLDetailsElement>("details[open][id]")].map((d) => d.id));
    for (const k of kids)
      if (k instanceof Element)
        for (const d of k.querySelectorAll<HTMLDetailsElement>("details[id]")) if (open.has(d.id)) d.open = true;
    patch(main, kids);
  });
}
/** The pane drawn again, where the reader left it (keepingPlace), its view's ends followed (`end`: kept at its end if
 * it was). */
export function drawPane(p: Pane, end = false): void {
  const atEnd = end && chatAtEnd(forChat(p));
  keepingPlace(() => renderPane(p), p);
  p.drawn.main = mainSignature(p);
  if (atEnd) chatToEnd(forChat(p));
  tellOpened(p); // (its actor's turn opened before ag stored it: the page's list shows it running)
}
export const drawPanes = (): void => {
  for (const p of allPanes()) drawPane(p);
};

/** The pane's Details opened or closed; `part` (actor, context, gatherer): opened at that part of it. */
export function setDetails(p: Pane, open: boolean, part?: string): void {
  p.details = open;
  // its actor's calls followed only while wanted (frame/data.ts's wantsDetail): waited for from now, "Loading…" till
  // they come, then drawn again with them
  const loaded = open && !p.agent ? loadAgent(p) : null;
  drawPane(p);
  const toPart = () => {
    const body = p.details && part && p.main.querySelector<HTMLElement>(".drawer-body"),
      at = body && body.querySelector<HTMLElement>(`#details-${part}`);
    if (body && at) body.scrollTop = at.offsetTop - body.offsetTop;
  };
  toPart();
  // (the part asked for there once they came: Context, Gatherer, drawn with them)
  if (loaded)
    void loaded.then(
      () => {
        render();
        toPart();
      },
      () => render(),
    );
}
// The platform's own commands, typed in the message box: done here, not sent to the agent. Any other "/" goes to the
// agent as written.
//   /context   ag's context for the actor -- what the model was really sent -- in the details panel, at its Context
const PLATFORM_COMMANDS: Record<string, (p: Pane) => void> = {
  "/context": (p) => setDetails(p, true, "context"),
};
/** A command of the platform's own, typed in the pane's box: done there; whether it was one. */
export function platformCommand(text: unknown, p: Pane): boolean {
  const run =
    PLATFORM_COMMANDS[
      String(text ?? "")
        .trim()
        .toLowerCase()
    ];
  if (run) run(p);
  return !!run;
}
/** An Esc from outside the message box, for the pane's actor: in Chat, its turn interrupted (or what it asks
 * dismissed), as from the box. */
export function escapeShown(p: Pane | null): boolean {
  const info = paneInfo(p);
  return (
    !!p && !!p.c && !p.details && chatView(forChat(p)).id === "files" && !!info && interrupt(forChat(p), info as never)
  );
}
export const DETAILS_TIP = "Details";
// All of it in one panel (features/details/: React's, the same node from draw to draw): the agent's own section (its
// harness, its executor, the apps given to it), the history's other views and the actor's facts, then its calls
// (Actor), what the model was sent (Context), and what ag did for it (Gatherer).
const detailsHost = (p: Pane) => ({
  showView: (id: string) => {
    setDetails(p, false);
    void setChatView(forChat(p), id);
  },
  // (step 25.4) its executor moved (agents.executor: the system tier's, capability `chat`), and an app given to it shown
  // (ui.link: a link naming its instance, no path -- the page shows that instance)
  switchHarness: (harness: string) => {
    const { group, id } = parseKey(paneKey(p));
    return lighthouse.system.agents.switchHarness(group, id, harness);
  },
  moveExecutor: (machine: string, folder: string) => {
    const { group, id } = parseKey(paneKey(p));
    return lighthouse.system.agents.executor(group, id, machine, folder);
  },
  openApp: (app: string, id: string) => {
    lighthouse.ui.link(`ag://${app}?instance=${encodeURIComponent(id)}`).catch((e: Error) => say(e.message));
  },
  // (step 35) its group changed, where it is filed still (tree.regroup: the system tier's, capability `regroup`, the one
  // tree.* call Chat may make), what was done said
  regroup: async (to: string) => {
    const { id } = parseKey(paneKey(p));
    await lighthouse.system.tree.regroup(to, { items: [id] });
    say(to === "self:" ? "It is on its own" : "Its group is changed");
  },
});
/** What the page says of pane `p`'s agent's own (ui.pane's `own`), where what it said is of that agent. */
function ownOf(p: Pane) {
  const said = frameState.pane;
  return said && said.group && said.channel && key(said.group, said.channel) === paneKey(p) ? said.own || null : null;
}
function detailsPanel(p: Pane, info: PageActor | Record<string, never>): HTMLElement {
  const views = [...CHAT_VIEWS.values()]
    .filter((v) => v.more)
    .map(({ id, name, description, icon }) => ({
      id,
      name,
      description,
      icon,
    }));
  return drawDetails(
    {
      key: paneKey(p),
      info,
      own: ownOf(p),
      agent: p.agent,
      loading: agentLoading(p),
      home: frameState.home(),
      snapshot: false,
      views,
      current: chatView(forChat(p)).id,
      now: Date.now() / 1000,
      artifacts: (paneKey(p) && viewOf(paneKey(p)!)?.artifacts) || [],
    } as Parameters<typeof drawDetails>[0],
    detailsHost(p),
  );
}
/** What the context's and size cards are drawn for, as nodes (the reader's own views): the pane's actor, and what ag
 * recorded of its calls. */
export const callsNow = () => {
  const p = allPanes()[0],
    actor = paneKey(p);
  return {
    actor,
    gatherer: actor ? parseKey(actor).group : "",
    agent: p ? p.agent : null,
    snapshot: false,
  };
};

/** The pane's keys and the views' switches, followed: what the page's main-view did as its script ran. */
export function start(): void {
  // the types the lists show, picked (Details' chips), and the Transcript's notes shown: the pane drawn again
  useShown.subscribe((now, was) => {
    if (now.types !== was.types) drawPanes();
  });
  useNotes.subscribe((now, was) => {
    if (now.on !== was.on) drawPanes();
  });
  // Esc in the message box interrupts the agent's turn (and dismisses what it asks), as in its terminal; so does it from
  // anywhere else in the pane that nothing else takes it -- not typed in another box or a terminal, and nothing open
  // that the Esc is for (a menu, a dialog). Before the rest (capture), as the page had it.
  document.addEventListener(
    "keydown",
    (ev) => {
      if (ev.key !== "Escape" || ev.defaultPrevented || ev.isComposing) return;
      const n = ev.target as HTMLElement | null;
      if (n && n.id === "composer-text") {
        const p = paneAt(n);
        if (p && p.c && interrupt(forChat(p), paneInfo(p) as never)) ev.preventDefault();
        return;
      }
      if (
        (n && n.closest && n.closest("input, textarea, select, [contenteditable], .xterm")) ||
        document.querySelector("[role=menu]:not([hidden]), [role=dialog]:not([hidden]), dialog[open]")
      )
        return;
      if (escapeShown(allPanes()[0] || null)) ev.preventDefault();
    },
    true,
  );
  // and Details closed by it
  document.addEventListener("keydown", (ev) => {
    const t = ev.target as HTMLElement | null;
    const p = allPanes()[0];
    if (ev.key === "Escape" && p && p.details && !ev.defaultPrevented && !(t && t.id === "composer-text"))
      setDetails(p, false);
  });
}

export { patch };
