// A start box's own page (list/start-popup.ts): the Sidebar's popup "start", this app's page again in a frame the page
// places below the button it hangs from. No connection of its own: what it draws comes from the panel that opened it
// (StartBoxWire), and a harness chosen goes back with the directory typed (StartBoxSaid) -- the panel starts it, and
// says it is starting, or why it did not (StartBoxTold). Its directory box takes the keys as it opens; the folders its
// group's actors work in a click away under it (the box given that one), and Browse…: the folders of the machine it
// starts on, walked (@galaxia/ui's FolderBrowser -- listed by the panel: StartBoxList), the one gone into the box's; a
// click on a harness starts it there, Enter the one the box says; none typed, it asks which. Esc is the page's, which
// closes it.
import type { GalaxiaPopupSelf } from "@galaxia/kit/galaxia";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { ExecutorPicker } from "@galaxia/ui/ExecutorPicker";
import { FolderBrowser, type Listed, type ListFolders } from "@galaxia/ui/FolderBrowser";
import { lastPart } from "@galaxia/ui/start-rules";
import type {
  ExecutorBoxSaid,
  ExecutorBoxWire,
  StartBoxList,
  StartBoxListed,
  StartBoxSaid,
  StartBoxTold,
  StartBoxWire,
} from "../list/card-wire";
import { takeKeys } from "./keys";

const Mark = ({ html }: { html: string }) => (
  <span style={{ display: "contents" }} dangerouslySetInnerHTML={{ __html: html }} />
);

function Box({
  w,
  told,
  go,
  list,
}: {
  w: StartBoxWire;
  told: StartBoxTold;
  go: (said: StartBoxSaid) => void;
  list: ListFolders;
}) {
  const [value, setValue] = useState(w.dir);
  const [browsing, setBrowsing] = useState(false);
  // what it says: what it asked (no directory typed), else why the panel's last try failed -- till something is typed
  const [asked, setAsked] = useState("");
  const [cleared, setCleared] = useState<StartBoxTold | null>(null);
  const err = asked || (cleared === told ? "" : told.error);
  const setErr = (why: string) => {
    setAsked(why);
    setCleared(told);
  };
  const input = useRef<HTMLInputElement>(null);
  const start = (harness: string) => {
    const dir = value.trim();
    if (!dir && w.ask) {
      setErr(w.ask);
      input.current?.focus();
      return;
    }
    go({ go: { harness, dir } });
  };
  const pick = (d: string) => {
    flushSync(() => {
      setValue(d);
      setErr("");
    });
    input.current?.focus();
    input.current?.setSelectionRange(d.length, d.length);
  };
  return (
    <>
      <div className="head">{w.title}</div>
      {w.alone ? <div className="note">Shares context with no group.</div> : null}
      <div className="dir-field">
        <label>
          {w.label}
          <input
            ref={input}
            type="text"
            value={value}
            spellCheck={false}
            aria-label={w.label}
            placeholder={w.placeholder}
            onChange={(ev) => {
              setValue(ev.target.value);
              setErr("");
            }}
            onKeyDown={(ev) => {
              if (ev.key !== "Enter") return;
              ev.preventDefault();
              start(w.enter);
            }}
          />
        </label>
        {w.browse ? (
          <button
            type="button"
            className="browse-btn"
            aria-expanded={browsing}
            title="Pick a folder on this machine"
            onClick={() => setBrowsing(!browsing)}
          >
            Browse…
          </button>
        ) : null}
      </div>
      {browsing && w.browse ? (
        <FolderBrowser
          from={value}
          home={w.browse}
          list={list}
          onPick={(d) => {
            setValue(d);
            setErr("");
          }}
        />
      ) : null}
      {w.picks.length ? (
        <div className="folders">
          <div className="lbl">{w.picksLabel}</div>
          {w.picks.map((d) => (
            <button key={d} type="button" title={d} onClick={() => pick(d)}>
              <span className="nm">{lastPart(d)}</span>
              <span className="at">{d}</span>
            </button>
          ))}
        </div>
      ) : null}
      <div>{w.runOn}</div>
      <div className="on">
        {w.hs.map((h) => (
          <button key={h.value} type="button" className="go" disabled={told.busy} onClick={() => start(h.value)}>
            <Mark html={h.html} />
            {h.name}
          </button>
        ))}
      </div>
      <div className="err" role="alert">
        {err}
      </div>
    </>
  );
}

/** The box drawn from what the panel hands it, its word since (starting, why not) drawn in it; a harness chosen handed
 * back. */
export function startBox(popup: GalaxiaPopupSelf): void {
  const node = document.createElement("div");
  node.className = "start-box popup";
  node.setAttribute("role", "dialog");
  document.body.prepend(node);
  const root = createRoot(node);
  let wire: StartBoxWire | ExecutorBoxWire | null = null,
    told: StartBoxTold = { busy: false, error: "" },
    n = 0,
    asks = 0;
  const go = (said: StartBoxSaid | ExecutorBoxSaid) => popup.post(said);
  // Browse…'s listings, asked of the panel and answered by their number
  const waiting = new Map<number, { ok: (got: Listed) => void; no: (e: Error) => void }>();
  const list: ListFolders = (dir) =>
    new Promise((ok, no) => {
      const ask = ++asks;
      waiting.set(ask, { ok, no });
      popup.post({ list: { n: ask, dir } } satisfies StartBoxList);
    });
  popup.onMessage((m) => {
    const listed = (m as Partial<StartBoxListed> | null)?.listed;
    if (listed && typeof listed === "object") {
      const w = waiting.get(listed.n);
      waiting.delete(listed.n);
      if (listed.got) w?.ok(listed.got);
      else w?.no(new Error(listed.error || "not listed"));
      return;
    }
    const first = !wire;
    if (m && typeof m === "object" && "title" in m) {
      wire = m as StartBoxWire | ExecutorBoxWire;
      told = { busy: false, error: wire.error };
      n++;
    } else told = { ...(m as StartBoxTold) };
    if (!wire) return;
    const w = wire;
    node.setAttribute("aria-label", w.title);
    node.classList.toggle("alone-box", "alone" in w && w.alone);
    node.classList.toggle("executor-box", "kind" in w);
    flushSync(() =>
      root.render(
        "kind" in w ? (
          <ExecutorPicker key={n} w={w} told={told} go={go} />
        ) : (
          <Box key={n} w={w} told={told} go={go} list={list} />
        ),
      ),
    );
    if (first) takeKeys(() => node.querySelector<HTMLInputElement>("input")); // the keys asked of the page, its box given them
  });
}
