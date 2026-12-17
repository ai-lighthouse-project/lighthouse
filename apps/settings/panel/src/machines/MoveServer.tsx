import { useEffect, useRef, useState } from "react";
import { Jobs } from "./Jobs";
import { nameOf, reachable } from "./model";
import { begin, serverMoveStatus, useMachines, type ServerMoveStatus, type StartAsk } from "./store";
import { LOCAL, type Machine } from "./types";

const NEW_STANDBY = "/new-standby";
const MOVE_JOBS = new Set(["prepare-move", "prepare-client", "switch-move", "abort-move", "stage-replicas"]);

const transferFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });

function transferSize(bytes: number): string {
  return bytes >= 1_000_000_000
    ? transferFormat.format(bytes / 1_000_000_000) + " GB"
    : transferFormat.format(bytes / 1_000_000) + " MB";
}

export function MoveServer({ all }: { all: Machine[] }) {
  const { jobs } = useMachines();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<ServerMoveStatus | null>(null);
  const [machine, setMachine] = useState("");
  const [folder, setFolder] = useState("~/.lighthouse-standby");
  const [standby, setStandby] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const previousStandbys = useRef<Set<string> | null>(null);
  const moveJobs = jobs.filter((job) => MOVE_JOBS.has(job.what));
  const activeJobs = moveJobs.filter((job) => job.state === "running");
  const running = activeJobs.length > 0;
  const busy = submitting || running;
  const progress = status?.copy_progress;
  const destinations = all.filter((m) => !m.local && m.listed && !m.dialed && reachable(m));
  const target = destinations.find((m) => m.name === machine) ?? destinations[0];
  const selected = status?.standbys.find((s) => s.name === standby);

  async function submit(ask: StartAsk) {
    setSubmitting(true);
    try {
      await begin(ask);
    } finally {
      setSubmitting(false);
    }
  }

  useEffect(() => {
    if (!open) return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    const read = async () => {
      try {
        const next = await serverMoveStatus(standby === NEW_STANDBY ? "" : standby);
        if (closed) return;
        setStatus(next);
        setError("");
        const before = previousStandbys.current;
        const added = before && next.standbys.find((s) => !s.client && !before.has(s.name));
        if (added) {
          previousStandbys.current = null;
          setStandby(added.name);
        } else if (!standby && next.standbys.length === 1) {
          setStandby(next.standbys[0].name);
        }
      } catch (err) {
        if (!closed) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!closed) timer = setTimeout(() => void read(), 2500);
      }
    };
    void read();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, [open, standby, busy]);

  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        Move server…
      </button>
    );

  return (
    <div className="mc-ask" role="group" aria-label="Move server">
      {error ? <span role="alert">{error}</span> : null}
      {!status && !error ? <span role="status">Checking server…</span> : null}
      {submitting && !running ? <span role="status">Starting the requested step…</span> : null}
      <Jobs jobs={running ? activeJobs : moveJobs.slice(-1)} live />
      {status && !status.available ? <span>{status.why}</span> : null}
      {status?.available && (status.standbys.length === 0 || standby === NEW_STANDBY) ? (
        <>
          <label className="mc-field">
            <span>Destination</span>
            <select value={target?.name ?? ""} onChange={(e) => setMachine(e.currentTarget.value)} disabled={busy}>
              {!target ? <option value="">No reachable machines</option> : null}
              {destinations.map((m) => (
                <option key={m.name} value={m.name}>
                  {nameOf(m)}
                </option>
              ))}
            </select>
          </label>
          <label className="mc-field">
            <span>New folder on the destination</span>
            <input value={folder} onChange={(e) => setFolder(e.currentTarget.value)} disabled={busy} />
          </label>
          <span>Copies every group and its history. You can keep working meanwhile.</span>
          <button
            type="button"
            className="mc-btn primary"
            disabled={busy || !target || !folder.trim()}
            onClick={() => {
              if (!target) return;
              previousStandbys.current = new Set(status.standbys.map((s) => s.name));
              void submit({ what: "prepare-move", machine: target.name, folder });
            }}
          >
            Prepare
          </button>
        </>
      ) : null}
      {status?.available && status.standbys.length > 0 ? (
        <>
          <label className="mc-field">
            <span>Move destination</span>
            <select
              value={standby}
              disabled={busy}
              onChange={(e) => {
                previousStandbys.current = null;
                setStatus({
                  ...status,
                  ready: false,
                  can_resume: false,
                  can_cancel: false,
                  can_stage: false,
                  can_prepare: false,
                  copy_progress: undefined,
                  why: "",
                });
                setStandby(e.currentTarget.value);
              }}
            >
              <option value="">Choose a destination</option>
              {status.standbys.some((destination) => destination.client) ? (
                <option value={NEW_STANDBY}>Prepare a new standby</option>
              ) : null}
              {status.standbys.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.machine} · {s.folder}
                </option>
              ))}
            </select>
          </label>
          {selected ? (
            <span role="status">
              {status.can_resume
                ? "Source writes are paused. Resume them here or retry the switch when the standby is ready."
                : status.why ||
                  (status.ready
                    ? selected.client || standby === "this-client"
                      ? "Switching promotes this client’s existing copy. Agents and terminals stay open."
                      : "Switching pauses writes from every instance. Agents and terminals stay open."
                    : status.can_prepare
                      ? "Prepare this client to switch the server here."
                      : "Copying the server…")}
              {progress && !status.ready ? " " + progress.ready + " of " + progress.total + " databases ready." : null}
            </span>
          ) : null}
          {selected && !error && !status.ready && progress?.transferring
            ? Object.entries(progress.transferring).map(([database, bytes]) => (
                <span key={database}>
                  {database} · {transferSize(bytes)} received
                </span>
              ))
            : null}
          {selected?.client && status.can_prepare ? (
            <button
              type="button"
              className="mc-btn primary"
              disabled={busy || !!error}
              onClick={() => void submit({ what: "prepare-client", machine: LOCAL, path: standby })}
            >
              Prepare client
            </button>
          ) : (
            <button
              type="button"
              className="mc-btn primary"
              disabled={busy || !selected || !status.ready || !!error}
              onClick={() => void submit({ what: "switch-move", machine: LOCAL, path: standby })}
            >
              Switch now
            </button>
          )}
          {selected && status.can_stage ? (
            <button
              type="button"
              className="mc-btn"
              disabled={busy || !!error}
              onClick={() => void submit({ what: "stage-replicas", machine: LOCAL, path: standby })}
            >
              Retry replica connections
            </button>
          ) : null}
          {selected && (status.can_resume || status.can_cancel) && !busy ? (
            <button
              type="button"
              className="mc-btn"
              disabled={!!error}
              onClick={() => void submit({ what: "abort-move", machine: LOCAL, path: standby })}
            >
              {status.can_resume ? "Resume source writes" : "Cancel preparation"}
            </button>
          ) : null}
        </>
      ) : null}
      <button type="button" className="mc-btn" onClick={() => setOpen(false)}>
        Close
      </button>
    </div>
  );
}
