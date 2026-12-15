// SETTINGS' MACHINES (DESIGN.md, step 25, 1; step 34): the machines Lighthouse reaches, and how -- This Mac first, then
// each one added: its kind, whether it is connected and since when, its Python, the folder copied in -- adding one (a
// server over SSH, a gcloud VM, a container, any command; a folder of this Mac copied in), and removing one Lighthouse
// added (with what adding it made; (step 34) one added otherwise, no longer reached, nothing on it taken away). (Step 34, the user's) Only the
// machines and how to reach them: what runs on them -- servers, clients -- is Settings -> Galaxias'. What the machines service does is a job of steps, shown as it goes, and what a job
// asks is answered here; a machine that is down says what failed, with Try again and Diagnose (Trouble.tsx). Its state
// is the store's (store.ts).
import { Fragment, useEffect, useState, type ReactNode } from "react";
import {
  busy,
  COPIED,
  detailsOf,
  FIELDS,
  homeMachine,
  hostsOf,
  KINDS,
  kindOf,
  missing,
  nameOf,
  reachable,
  removing,
  stateOf,
  troubled,
  type Kind,
} from "./model";
import { Jobs } from "./Jobs";
import { add, openForm, remove, showing, useMachines } from "./store";
import { Trouble } from "./Trouble";
import { LOCAL, type Machine } from "./types";

export function MachinesPage() {
  const s = useMachines();
  useEffect(() => {
    showing(true);
    return () => showing(false);
  }, []);
  const machines = s.machines || [];
  return (
    <div className="mc-page">
      <div className="mc-head">
        <h1>Machines</h1>
        {!s.adding ? (
          <button type="button" className="mc-btn primary" onClick={() => openForm(true)}>
            Add a machine
          </button>
        ) : null}
      </div>
      <p className="mc-lede">
        The machines Lighthouse reaches, with your own logins. Adding one only reaches it: the servers and clients on
        them are in Galaxias.
      </p>
      {s.error ? (
        <div className="mc-error" role="alert">
          {s.error}
        </div>
      ) : null}
      {s.opened ? (
        <div className="mc-ask" role="status">
          <span>
            The window onto {s.opened.machine}'s Lighthouse is open:{" "}
            <a href={s.opened.url} target="_blank" rel="noreferrer">
              {s.opened.url}
            </a>
          </span>
        </div>
      ) : null}
      {s.adding ? <AddForm machines={machines} /> : null}
      <Jobs jobs={s.jobs.filter((j) => j.what !== "start")} />
      {s.machines === null ? (
        s.error ? null : (
          <p className="mc-quiet">Loading machines…</p>
        )
      ) : (
        <div className="mc-rows" aria-label="Machines">
          {machines.map((m) => (
            <Row key={m.name} m={m} all={machines} busy={busy(s.jobs, m.name)} />
          ))}
        </div>
      )}
    </div>
  );
}

// ---- a machine

function Row({ m, all, busy: working }: { m: Machine; all: Machine[]; busy: boolean }) {
  const [asking, setAsking] = useState(false);
  const details = detailsOf(m);
  const kind = kindOf(m, all);
  const dot = reachable(m) ? "on" : m.state === "connecting" ? "wait" : "off";
  return (
    <div className="mc-row" data-machine={m.name} data-state={m.local ? "reachable" : m.state}>
      <div className="mc-line">
        <span className={`mc-dot ${dot}`} aria-hidden="true" />
        <span className="mc-name">{nameOf(m)}</span>
        {kind ? <span className="mc-kind">{kind}</span> : null}
        <span className="mc-state">{stateOf(m)}</span>
        {!m.local && !asking ? (
          <button type="button" className="mc-btn" disabled={working} onClick={() => setAsking(true)}>
            Remove
          </button>
        ) : null}
      </div>
      {troubled(m) ? <Trouble m={m} /> : null}
      {details.length ? (
        <details className="mc-more">
          <summary>Details</summary>
          <dl className="mc-dl">
            {details.map((x) => (
              <Fragment key={x.head}>
                <dt>{x.head}</dt>
                <dd>
                  {x.text}
                  {x.code ? <code>{x.code}</code> : null}
                </dd>
              </Fragment>
            ))}
          </dl>
        </details>
      ) : null}
      {asking ? (
        <div className="mc-ask" role="group" aria-label={`Remove ${m.name}`}>
          <span>{removing(m, all)}</span>
          <button
            type="button"
            className="mc-btn danger"
            onClick={() => {
              setAsking(false);
              void remove(m.name, m.made);
            }}
          >
            Remove
          </button>
          <button type="button" className="mc-btn" onClick={() => setAsking(false)}>
            Keep it
          </button>
        </div>
      ) : null}
    </div>
  );
}

// ---- adding one

function AddForm({ machines }: { machines: Machine[] }) {
  const [kind, setKind] = useState<Kind>("ssh");
  const [v, setV] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  const needs = missing(kind, v);
  const field = (
    key: string,
    label: string,
    o: { placeholder?: string; optional?: boolean; hint?: ReactNode } = {},
  ) => (
    <label key={key}>
      <span>
        {label}
        {o.optional ? <em> (optional)</em> : null}
      </span>
      <input
        name={key}
        value={v[key] || ""}
        placeholder={o.placeholder}
        spellCheck={false}
        autoComplete="off"
        onChange={(e) => set(key, e.currentTarget.value)}
      />
      {o.hint ? <small>{o.hint}</small> : null}
    </label>
  );
  return (
    <form
      className="mc-form"
      aria-label="Add a machine"
      onSubmit={(e) => {
        e.preventDefault();
        if (needs.length || sending) return;
        setSending(true);
        void add(kind, v).finally(() => setSending(false));
      }}
    >
      <div className="mc-kinds" role="radiogroup" aria-label="Kind">
        {KINDS.map((k) => (
          <label key={k.kind} className={kind === k.kind ? "on" : ""}>
            <input type="radio" name="kind" checked={kind === k.kind} onChange={() => setKind(k.kind)} />
            <b>{k.label}</b>
            <small>{k.about}</small>
          </label>
        ))}
      </div>
      <div className="mc-fields">
        {field("name", "Name", { placeholder: "what Lighthouse calls it" })}
        {FIELDS[kind].map((f) => field(f.key, f.label, f))}
        {kind === "container" ? (
          <label>
            <span>Runs on</span>
            <select name="on" value={v.on || LOCAL} onChange={(e) => set("on", e.currentTarget.value)}>
              {hostsOf(machines).map((m) => (
                <option key={m.name} value={m.name}>
                  {nameOf(m)}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {field("folder", `Copy a folder from ${homeMachine(machines)}`, {
          optional: true,
          placeholder: "~/code/project",
          hint: COPIED,
        })}
      </div>
      <details className="mc-more">
        <summary>More</summary>
        <div className="mc-fields">
          {field("to", "Copy it to", { optional: true, placeholder: "a full path there (your home folder there)" })}
          {field("home", "Lighthouse's folder there", { optional: true, placeholder: "~/.galaxia-node" })}
        </div>
      </details>
      <p className="mc-quiet">
        Lighthouse checks that Python 3.9 or newer runs there first. It uses your own SSH keys and gcloud or Docker
        logins, and keeps no passwords.
      </p>
      <div className="mc-btns">
        <button type="submit" className="mc-btn primary" disabled={!!needs.length || sending}>
          Add
        </button>
        <button type="button" className="mc-btn" onClick={() => openForm(false)}>
          Cancel
        </button>
        {needs.length ? <span className="mc-need">Needs: {needs.join(", ")}</span> : null}
      </div>
    </form>
  );
}
