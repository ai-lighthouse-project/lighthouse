// SETTINGS' LIGHTHOUSES, what can be done to a Lighthouse (DESIGN.md, step 34; the user's, 2026-12-07): a new server started
// on a machine; a server found stopped, started; this machine a client of a server found, in a folder named; a client
// of this Lighthouse's added on a machine, or removed; a server or client on this machine opened, in the desktop app or in
// the browser. Every start is the user's click, then what it would run said -- the machine, the folder, the exact
// command (machines.starting) -- and only Start runs it (machines.start): never a look, never the page's load.
import { useState } from "react";
import { useClientGroups } from "./ClientGroups";
import type { InstanceRow } from "./lighthouses";
import { homeMachine, nameOf, reachable } from "./model";
import { begin, openLighthouse, plan, use, type Planned, type StartAsk } from "./store";
import { LOCAL, type Machine } from "./types";

/** Where it runs, in words: this machine as the page calls it, another by its name. */
const onWords = (machine: string, all: Machine[]): string => (machine === LOCAL ? homeMachine(all) : machine);

/** What a start would run, said, then Start or Cancel. */
function Confirm({
  p,
  all,
  ask,
  done,
  confirm,
}: {
  p: Planned;
  all: Machine[];
  ask: StartAsk;
  done: () => void;
  confirm: string;
}) {
  return (
    <div className="mc-ask mc-confirm" role="group" aria-label="Start it?">
      {p.what === "client-add-groups" ? (
        <span>{p.command}</span>
      ) : (
        <span>
          On {onWords(p.machine, all)}, in <code>{p.folder}</code>
          {p.port ? `, port ${p.port}` : ""}, this runs <code>{p.command}</code>
        </span>
      )}
      <button
        type="button"
        className="mc-btn primary"
        onClick={() => {
          done();
          void begin(ask);
        }}
      >
        {confirm}
      </button>
      <button type="button" className="mc-btn" onClick={done}>
        Cancel
      </button>
    </div>
  );
}

/** A form of a start's own fields, then Review: what it would run said (Confirm). */
export function Asking({
  label,
  confirm = "Start",
  ready = true,
  fields,
  ask,
  all,
  close,
}: {
  label: string;
  confirm?: string;
  ready?: boolean;
  fields: React.ReactNode;
  ask: () => StartAsk | null;
  all: Machine[];
  close: () => void;
}) {
  const [planned, setPlanned] = useState<{ p: Planned; a: StartAsk } | null>(null);
  if (planned) return <Confirm p={planned.p} ask={planned.a} all={all} done={close} confirm={confirm} />;
  return (
    <form
      className="mc-ask"
      aria-label={label}
      onSubmit={(e) => {
        e.preventDefault();
        if (!ready) return;
        const a = ask();
        if (a) void plan(a).then((p) => p && setPlanned({ p, a }));
      }}
    >
      {fields}
      <button type="submit" className="mc-btn primary" disabled={!ready}>
        Review
      </button>
      <button type="button" className="mc-btn" onClick={close}>
        Cancel
      </button>
    </form>
  );
}

export const field = (name: string, label: string, value: string, set: (v: string) => void, width = 260) => (
  <label className="mc-field">
    <span>{label}</span>
    <input
      name={name}
      value={value}
      spellCheck={false}
      autoComplete="off"
      style={{ minWidth: width }}
      onChange={(e) => set(e.currentTarget.value)}
    />
  </label>
);

/** "Start a new server…": a machine (this one, or one reached now), its home folder there, its port. */
export function NewServer({ all, close }: { all: Machine[]; close: () => void }) {
  const machines = all.filter((m) => m.local || (m.listed && reachable(m) && !m.dialed));
  const [machine, setMachine] = useState(LOCAL);
  const [folder, setFolder] = useState("~/.lighthouse-2");
  const [port, setPort] = useState("4300");
  return (
    <Asking
      label="Start a new server"
      all={all}
      close={close}
      ask={() => ({ what: "server", machine, folder, port: Number(port) || undefined })}
      fields={
        <>
          <label className="mc-field">
            <span>On</span>
            <select
              name="machine"
              value={machine}
              onChange={(e) => {
                const v = e.currentTarget.value;
                setMachine(v);
                if (v !== LOCAL) {
                  setFolder("~/.lighthouse");
                  setPort("4200");
                }
              }}
            >
              {machines.map((m) => (
                <option key={m.name} value={m.name}>
                  {nameOf(m)}
                </option>
              ))}
            </select>
          </label>
          {field("folder", "Its home folder", folder, setFolder)}
          {field("port", "Port", port, setPort, 70)}
        </>
      }
    />
  );
}

/** A server found stopped: "Start it" -- on its port (the one it last had) -- then what it runs said. */
export function StartIt({ r, all }: { r: InstanceRow; all: Machine[] }) {
  const [open, setOpen] = useState(false);
  const [port, setPort] = useState(String(r.port ?? (r.here ? 4300 : 4200)));
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        Start it
      </button>
    );
  return (
    <Asking
      label={`Start ${r.name}`}
      all={all}
      close={() => setOpen(false)}
      ask={() => ({ what: "found", machine: r.machine, path: r.path ?? "", port: Number(port) || undefined })}
      fields={field("port", "Port", port, setPort, 70)}
    />
  );
}

/** A server found running: "Add a client here" -- this machine its client, in a folder named -- then what it runs said. */
export function AddClientHere({ r, all }: { r: InstanceRow; all: Machine[] }) {
  const named = r.machine === LOCAL ? `here-${(r.path ?? "").split("/").pop()?.replace(/^\./, "")}` : r.machine;
  const [open, setOpen] = useState(false);
  const [folder, setFolder] = useState(`~/.lighthouse-clients/${named}`);
  const sharing = useClientGroups(false);
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        Add a client here
      </button>
    );
  return (
    <Asking
      label={`A client of ${r.name} here`}
      ready={sharing.ready}
      all={all}
      close={() => setOpen(false)}
      ask={() => ({ what: "client", machine: r.machine, path: r.path ?? "", folder })}
      fields={
        <>
          {field("folder", `Its folder on ${homeMachine(all)}`, folder, setFolder)}
          {sharing.field}
        </>
      }
    />
  );
}

/** On This Lighthouse's own card: a client of it added on another machine reached now (machines.use), asked first. */
export function AddClientOfThis({ all }: { all: Machine[] }) {
  const free = all.filter((m) => !m.local && m.listed && !m.dialed && m.used === false && reachable(m));
  const [open, setOpen] = useState(false);
  const [machine, setMachine] = useState("");
  if (!free.length) return null;
  const picked = free.find((m) => m.name === (machine || free[0].name)) ?? free[0];
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        Add a backend client…
      </button>
    );
  return (
    <div className="mc-ask" role="group" aria-label="Add a client of this Lighthouse">
      <label className="mc-field">
        <span>On</span>
        <select name="machine" value={picked.name} onChange={(e) => setMachine(e.currentTarget.value)}>
          {free.map((m) => (
            <option key={m.name} value={m.name}>
              {m.name}
            </option>
          ))}
        </select>
      </label>
      <span>
        This Lighthouse may then run its agents' commands and apps without a panel on {picked.name}, as you, in{" "}
        <code>{picked.there ?? picked.home}</code> there.
      </span>
      <button
        type="button"
        className="mc-btn primary"
        onClick={() => {
          setOpen(false);
          void use(picked.name, true);
        }}
      >
        Add the client
      </button>
      <button type="button" className="mc-btn" onClick={() => setOpen(false)}>
        Cancel
      </button>
    </div>
  );
}

/** A client of This Lighthouse's on a machine: "Remove the client" -- nothing new placed there -- asked first. */
export function RemoveClient({ r }: { r: InstanceRow }) {
  const [asking, setAsking] = useState(false);
  if (!asking)
    return (
      <button type="button" className="mc-btn" onClick={() => setAsking(true)}>
        Remove the client
      </button>
    );
  return (
    <div className="mc-ask" role="group" aria-label={`Remove the client on ${r.name}`}>
      <span>Nothing new is placed on {r.name}; what runs there now runs on.</span>
      <button
        type="button"
        className="mc-btn danger"
        onClick={() => {
          setAsking(false);
          void use(r.machine, false);
        }}
      >
        Remove the client
      </button>
      <button type="button" className="mc-btn" onClick={() => setAsking(false)}>
        Keep it
      </button>
    </div>
  );
}

/** A server or client on this machine, running: "Open…", in the desktop app or in the browser. */
export function OpenIt({ r }: { r: InstanceRow }) {
  const [open, setOpen] = useState(false);
  if (!r.path) return null;
  const go = (where: "desktop" | "browser") => {
    setOpen(false);
    void openLighthouse(r.path ?? "", where, r.page ?? null);
  };
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        Open…
      </button>
    );
  return (
    <span className="mc-btns" role="group" aria-label={`Open ${r.name}`}>
      <button type="button" className="mc-btn" onClick={() => go("desktop")}>
        In the desktop app
      </button>
      <button type="button" className="mc-btn" onClick={() => go("browser")}>
        In the browser
      </button>
    </span>
  );
}
