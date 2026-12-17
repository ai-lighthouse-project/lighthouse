// A start box's own page (list/start-popup.ts): the Sidebar's popup "start", this app's page again in a frame the page
// places below the button it hangs from. No connection of its own: what it draws comes from the panel that opened it
// (StartBoxWire), and a harness chosen goes back with the directory typed (StartBoxSaid) -- the panel starts it, and
// says it is starting, or why it did not (StartBoxTold). Its directory box takes the keys as it opens; the folders its
// group's actors work in a click away under it (the box given that one), and Browse…: the folders of the machine it
// starts on, walked (@lighthouse/ui's FolderBrowser -- listed by the panel: StartBoxList), the one gone into the box's; a
// click on a harness starts it there, Enter the one the box says; none typed, it asks which. Esc is the page's, which
// closes it.
import type { LighthousePopupSelf } from "@lighthouse/kit/lighthouse";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { ExecutorPicker } from "@lighthouse/ui/ExecutorPicker";
import { FolderBrowser, type Listed } from "@lighthouse/ui/FolderBrowser";
import { LOCAL } from "@lighthouse/ui/home/executors";
import { peerLaunch } from "@lighthouse/ui/home/instances";
import { lastPart } from "@lighthouse/ui/start-rules";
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
  list: (dir: string, machine: string, scope?: StartBoxWire["scope"]) => Promise<Listed>;
}) {
  // the machine the start runs on, picked here with its folder (none: the one the box starts on, This Mac first)
  const [machine, setMachine] = useState(w.machine || LOCAL);
  // each machine's typed folder, kept apart: a path of one machine is never the other's (its home folder to start with)
  const typed = useRef<Record<string, string>>({});
  const [value, setValue] = useState(machine === LOCAL ? w.dir : "~");
  const [browsing, setBrowsing] = useState(false);
  // Browse… walks the picked machine's folders from its home folder there (none where there is none to walk)
  const home = w.homes ? (w.homes[machine] ?? "") : w.browse;
  const changeMachine = (next: string) => {
    typed.current[machine] = value;
    setMachine(next);
    setValue(typed.current[next] ?? (next === LOCAL ? w.dir : "~"));
    setBrowsing(false);
  };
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
    // a picker offered: its machine is always said (This Mac too, so a pick of it is not the line's); on another machine
    // the directory is the folder there: its commands' executor opens at it (commands_folder)
    const remote = machine !== LOCAL;
    const picked = w.machines?.length ? { machine } : {};
    go({ go: { harness, dir, ...picked, ...(remote ? { folder: dir } : {}) } });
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
      {w.machines && w.machines.length > 1 ? (
        <label className="machine-field">
          Machine
          <select value={machine} aria-label="Machine" onChange={(ev) => changeMachine(ev.target.value)}>
            {w.machines.map((m) => (
              <option key={m.value} value={m.value}>
                {m.trouble ? `${m.label} · ${m.trouble}` : m.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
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
        {home ? (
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
      {browsing && home ? (
        <FolderBrowser
          key={machine}
          from={value}
          home={home}
          list={(d) => list(d, machine, w.scope)}
          onPick={(d) => {
            setValue(d);
            setErr("");
          }}
        />
      ) : null}
      {w.picks.length && machine === (w.machine || LOCAL) ? (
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
export function startBox(popup: LighthousePopupSelf): void {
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
  const list = (dir: string, machine: string, scope?: StartBoxWire["scope"]) =>
    new Promise<Listed>((ok, no) => {
      const ask = ++asks;
      waiting.set(ask, { ok, no });
      // (another Lighthouse's folders: listed there for the start's group)
      const peer = peerLaunch(machine) && scope ? scope : {};
      popup.post({ list: { n: ask, dir, ...(machine !== LOCAL ? { machine } : {}), ...peer } } satisfies StartBoxList);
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
