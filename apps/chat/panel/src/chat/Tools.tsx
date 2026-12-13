// The bar of what the Chat view's conversation shows of each turn: the agent's messages (and which types of them:
// persistent messages, progress updates, untyped), its thoughts, its commands (and which kinds of them) -- each switch
// with kinds a list of them opened by the caret beside it, its box ticked while every kind shows, partly while some do,
// not while none does -- the messages to and from other agents, the notices of apps and watches -- each a box ticked or
// not (shown.ts), in the page's own greys; and, beside them, every turn folded or shown whole at once ("Collapse all",
// "Expand all": store.ts), two icons. All of them shown while the pointer is on the bar (or a key on one of them).
// In the pane's head, left of the switch between the views (Controls.tsx's ChatTools); with a panel open above the
// panes, the head hidden, a row on top of the conversation instead, the head's own controls at its other end as small
// icons (`acts`: PaneActs.tsx), its room the chat's.
// The switches on one line, never two: where they don't fit (the room left beside the view's switch or the head's icons,
// a narrow pane), folded into one button, "Show" and the marks of those on, that opens them as a list (ShownMenu; the CSS
// picks which shows, by the room the switches and the two icons have: container "shown").
import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { StrokeIcon } from "@galaxia/ui/Icon";
import { CMD_KINDS, MSG_KINDS, SHOWN, useShown, type ShownState, type Shown } from "./shown";
import { foldsOf } from "./store";

/** Two chevrons turned in, or out: every turn folded, or shown whole. */
const COLLAPSE = "M4.5 2.75 8 6.25l3.5-3.5M4.5 13.25 8 9.75l3.5 3.5",
  EXPAND = "M4.5 6.25 8 2.75l3.5 3.5M4.5 9.75 8 13.25l3.5-3.5",
  CARET = "M4.5 6.25 8 9.75l3.5-3.5";
/** Each switch's mark: a speech bubble, a thought's cloud, a terminal, other agents, a notice's bell. */
const MARKS: Record<Shown, string> = {
  messages:
    "M2.5 4a1.5 1.5 0 0 1 1.5-1.5h8A1.5 1.5 0 0 1 13.5 4v5.5A1.5 1.5 0 0 1 12 11H7l-3 2.5V11a1.5 1.5 0 0 1-1.5-1.5z",
  thoughts: "M5 10.5a3 3 0 1 1 1-5.8 3.2 3.2 0 0 1 6 1.3 2.3 2.3 0 0 1-.5 4.5zM4.25 13.25h.01M2.75 12h.01",
  commands:
    "M3.25 2.75h9.5a1.5 1.5 0 0 1 1.5 1.5v7.5a1.5 1.5 0 0 1-1.5 1.5h-9.5a1.5 1.5 0 0 1-1.5-1.5v-7.5a1.5 1.5 0 0 1 1.5-1.5zM4.5 6.25l2 1.75-2 1.75M8.25 10.25h3.25",
  agents:
    "M5.5 3a2 2 0 1 1 0 4a2 2 0 1 1 0-4zM1.75 13c.3-2.2 1.8-3.5 3.75-3.5s3.45 1.3 3.75 3.5M11 4a1.6 1.6 0 1 1 0 3.2a1.6 1.6 0 1 1 0-3.2zM10.5 9.6c1.9-.3 3.4.9 3.75 3.15",
  notices: "M4.25 11V7.5a3.75 3.75 0 0 1 7.5 0V11l1 1.25h-9.5zM6.75 13.75h2.5",
};

/** A switch's kinds, where it has them (Commands', Messages'): the kinds, those left out, how one is set, and how the
 * list is named. */
interface KindsOf {
  kinds: readonly (readonly [string, string])[];
  hidden: ReadonlySet<string>;
  setKind: (k: string, on: boolean) => void;
  which: string;
  named: string;
}

function kindsOf(k: Shown, st: ShownState): KindsOf | null {
  if (k === "commands")
    return {
      kinds: CMD_KINDS,
      hidden: st.hiddenCmds,
      setKind: (x, on) => st.setCmd(x as Parameters<ShownState["setCmd"]>[0], on),
      which: "commands",
      named: "Kinds of command",
    };
  if (k === "messages")
    return {
      kinds: MSG_KINDS,
      hidden: st.hiddenMsgs,
      setKind: (x, on) => st.setMsg(x as Parameters<ShownState["setMsg"]>[0], on),
      which: "messages",
      named: "Types of message",
    };
  return null;
}

/** The same turn actions are available in the Show menu when its toolbar is too narrow. */
function FoldButtons({ actor }: { actor: string }) {
  const folds = () => foldsOf(actor).getState();
  return (
    <span className="fl-alls">
      <button
        type="button"
        className="fl-all"
        data-all="collapsed"
        title="Collapse all: every earlier turn folded to your message"
        aria-label="Collapse all"
        onClick={() => folds().collapseAll()}
      >
        <StrokeIcon d={COLLAPSE} size={14} />
      </button>
      <button
        type="button"
        className="fl-all"
        data-all="expanded"
        title="Expand all: every turn shown whole, with all its messages"
        aria-label="Expand all"
        onClick={() => folds().expandAll()}
      >
        <StrokeIcon d={EXPAND} size={14} />
      </button>
    </span>
  );
}

/** A switch's box: ticked, and partly so -- one with kinds by them: ticked while every kind shows, partly while some do
 * (a click on it then showing every kind, as one on a box not ticked does). */
function ticks(k: Shown, st: ShownState) {
  const of = kindsOf(k, st);
  return of
    ? { checked: st.on[k] && of.hidden.size === 0, partly: st.on[k] && of.hidden.size > 0 }
    : { checked: st.on[k], partly: false };
}

/** The bar: in the pane's head (no `acts`), or on top of the conversation with the head's controls at its end (`acts`). */
export function Tools({ actor, acts = null }: { actor: string; acts?: ReactNode }) {
  const st = useShown();
  const { set } = st;
  return (
    <div
      className={"fl-tools " + (acts ? "with-acts" : "in-head")}
      role="toolbar"
      aria-label="What the conversation shows"
    >
      <span className="fl-shown-at">
        <span className="fl-shown" role="group" aria-label="Show">
          {SHOWN.map(([k, words, what]) => {
            const t = ticks(k, st),
              of = kindsOf(k, st);
            return (
              <span key={k} className="fl-show-at" data-shown={k}>
                <label className="fl-show" title={`${t.checked ? "Hide" : "Show"} ${what}`}>
                  <Box checked={t.checked} partly={t.partly} onChange={(v) => set(k, v)} />
                  <StrokeIcon d={MARKS[k]} size={13} />
                  <span className="w">{words}</span>
                </label>
                {of ? <Kinds on={st.on[k]} of={of} /> : null}
              </span>
            );
          })}
        </span>
        <ShownMenu actor={actor} />
        <FoldButtons actor={actor} />
      </span>
      {acts}
    </div>
  );
}

/** A switch's box: ticked or not; `partly`, its kinds not all shown (the box's mixed state). */
function Box({ checked, partly, onChange }: { checked: boolean; partly: boolean; onChange: (v: boolean) => void }) {
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (box.current) box.current.indeterminate = partly;
  }, [partly]);
  return <input ref={box} type="checkbox" checked={checked} onChange={(ev) => onChange(ev.currentTarget.checked)} />;
}

/** A list opened by a button: open or not, closed by a press outside `at` -- or outside what holds it (`within`, a
 * selector: the switch it belongs to, its box pressed seen changing the list) -- or Esc. */
function usePopup(within?: string) {
  const [open, setOpen] = useState(false);
  const at = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (ev: PointerEvent) => {
      const inside = within ? at.current?.closest(within) : at.current;
      if (!inside?.contains(ev.target as Node)) setOpen(false);
    };
    const esc = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("keydown", esc);
    };
  }, [open, within]);
  return { open, setOpen, at };
}

/** A switch's kinds, each a box ticked or not -- none while the switch is off (`on`): one ticked then, the switch on
 * with it. */
function KindBoxes({ on, of }: { on: boolean; of: KindsOf }) {
  return of.kinds.map(([k, words]) => (
    <label key={k} className="fl-kind" data-kind={k}>
      <input
        type="checkbox"
        checked={on && !of.hidden.has(k)}
        onChange={(ev) => of.setKind(k, ev.currentTarget.checked)}
      />
      {words}
    </label>
  ));
}

/** The caret beside a switch with kinds (Commands, Messages): a list of them, each ticked or not -- closed by a click
 * elsewhere or Esc. */
function Kinds({ on, of }: { on: boolean; of: KindsOf }) {
  const { open, setOpen, at } = usePopup(".fl-show-at"); // (its box pressed: the list kept open, following it)
  const all = of.kinds.length,
    shown = on ? all - of.hidden.size : 0;
  return (
    <span className="fl-kinds-at" ref={at}>
      <button
        type="button"
        className="fl-caret"
        aria-expanded={open ? "true" : "false"}
        aria-haspopup="true"
        title={`Which ${of.which}: ${shown === all ? "every kind" : shown ? `${shown} of ${all} kinds` : "none"}`}
        aria-label={`Which ${of.named.toLowerCase()}`}
        onClick={() => setOpen(!open)}
      >
        <StrokeIcon d={CARET} size={12} />
      </button>
      {open ? (
        <span className="fl-pop fl-kinds-pop" role="group" aria-label={of.named}>
          <KindBoxes on={on} of={of} />
        </span>
      ) : null}
    </span>
  );
}

/** The switches folded, where they don't fit on one line: a button, "Show" and the marks of those on, opening them as a
 * list -- each one's kinds under it (Commands', Messages'), set apart. */
function ShownMenu({ actor }: { actor: string }) {
  const st = useShown();
  const { on, set } = st;
  const { open, setOpen, at } = usePopup();
  const menu = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const anchor = at.current;
    const popup = menu.current;
    if (!open || !anchor || !popup) return;
    const fit = () => {
      const width = document.documentElement.clientWidth;
      const left = anchor.getBoundingClientRect().left;
      // (its width as drawn, a fraction of a pixel and all, rounded up: offsetWidth rounds to the nearest, and a menu
      // 190.4px wide placed for 190 ends past the frame's right edge)
      const wide = Math.ceil(popup.getBoundingClientRect().width);
      popup.style.left = `${Math.max(0, Math.min(left, width - wide)) - left}px`;
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [at, open]);
  const now = SHOWN.filter(([k]) => on[k]);
  return (
    <span className="fl-shown-menu" ref={at}>
      <button
        type="button"
        className="fl-shown-btn"
        aria-expanded={open ? "true" : "false"}
        aria-haspopup="true"
        title={`Showing ${now.map(([, words]) => words.toLowerCase()).join(", ") || "your messages only"}`}
        aria-label="Show"
        onClick={() => setOpen(!open)}
      >
        <span className="lbl">Show</span>
        {now.map(([k]) => (
          <span key={k} className="m" data-mark={k}>
            <StrokeIcon d={MARKS[k]} size={13} />
          </span>
        ))}
        <StrokeIcon d={CARET} size={12} />
      </button>
      {open ? (
        <span ref={menu} className="fl-pop fl-shown-pop" role="group" aria-label="What the conversation shows">
          {SHOWN.map(([k, words, what]) => {
            const t = ticks(k, st),
              of = kindsOf(k, st);
            return (
              <Fragment key={k}>
                <label className="fl-kind fl-show-item" data-mark={k} title={`${t.checked ? "Hide" : "Show"} ${what}`}>
                  <Box checked={t.checked} partly={t.partly} onChange={(v) => set(k, v)} />
                  <StrokeIcon d={MARKS[k]} size={13} />
                  {words}
                </label>
                {of ? (
                  <span className="fl-show-kinds" role="group" aria-label={of.named}>
                    <KindBoxes on={on[k]} of={of} />
                  </span>
                ) : null}
              </Fragment>
            );
          })}
          <FoldButtons actor={actor} />
        </span>
      ) : null}
    </span>
  );
}
