// SETTINGS' JOBS: what the machines service is doing -- an add, a remove, (step 27) a server started or stopped on a
// machine, (step 34) a start asked on Lighthouses -- each as it goes, its steps, and what it asks answered here. Shown on
// Machines and on Lighthouses.
import { useState } from "react";
import { otherFolder } from "./model";
import { answer } from "./store";
import type { Job } from "./types";

export function Jobs({ jobs, live }: { jobs: Job[]; live?: boolean }) {
  if (!jobs.length) return null;
  return (
    <section className="mc-jobs" aria-label="Progress" aria-live={live ? "polite" : undefined}>
      {[...jobs].reverse().map((j) => (
        <div key={j.id} className={`mc-job ${j.state}`} data-job={j.what} data-machine={j.machine}>
          <div className="mc-line">
            <b>{j.title}</b>
            <span className="mc-state">
              {j.state === "running" ? "working…" : j.state === "done" ? "done" : "failed"}
            </span>
          </div>
          <ol>
            {j.steps.map((s, i) => (
              <li key={i} className={s.state}>
                <span className="mc-mark" aria-hidden="true">
                  {s.state === "done" ? "✓" : s.state === "failed" ? "✗" : "…"}
                </span>
                {s.text}
                {s.said ? <span className="mc-said"> · {s.said}</span> : null}
              </li>
            ))}
          </ol>
          {j.asking && j.state === "running" ? <Asked key={j.asking.id} job={j} /> : null}
          {j.error ? <p className="mc-err">{j.error}</p> : null}
        </div>
      ))}
    </section>
  );
}

/** What a job asks, answered: a folder there already where a folder of this Mac is to be copied -- into it, another
 * folder there (its full path), or no copy. */
function Asked({ job }: { job: Job }) {
  const a = job.asking!;
  const [other, setOther] = useState<string | null>(null);
  const folder = other === null ? null : otherFolder(other);
  return (
    <div className="mc-ask" role="group" aria-label="Where to copy it">
      <span>
        <code>{a.folder}</code> is already on {a.machine}. Copy <code>{a.source}</code> into it?
      </span>
      {other === null ? (
        <span className="mc-btns">
          <button type="button" className="mc-btn primary" onClick={() => void answer(job.id, "into")}>
            Copy into it
          </button>
          <button type="button" className="mc-btn" onClick={() => setOther("")}>
            Another folder
          </button>
          <button type="button" className="mc-btn" onClick={() => void answer(job.id, "skip")}>
            Don't copy
          </button>
        </span>
      ) : (
        <form
          className="mc-btns"
          onSubmit={(e) => {
            e.preventDefault();
            if (folder) void answer(job.id, "other", folder);
          }}
        >
          <input
            aria-label="Folder there"
            value={other}
            autoFocus
            placeholder={`${a.folder}-2`}
            spellCheck={false}
            onChange={(e) => setOther(e.currentTarget.value)}
          />
          <button type="submit" className="mc-btn primary" disabled={!folder}>
            Copy there
          </button>
          <button type="button" className="mc-btn" onClick={() => setOther(null)}>
            Back
          </button>
        </form>
      )}
    </div>
  );
}
