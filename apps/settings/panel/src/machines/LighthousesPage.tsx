import { useEffect, useState } from "react";
import { AddClientHere, AddClientOfThis, NewServer, OpenIt, RemoveClient, StartIt } from "./LighthouseActions";
import { AddClientGroups, ClientLifecycle, DirectClientUpgrade, FullClientForm } from "./ClientLifecycle";
import { cards, unread, type InstanceRow, type ServerCard } from "./lighthouses";
import { Jobs } from "./Jobs";
import { nameOf } from "./model";
import { MoveServer } from "./MoveServer";
import { FoldersPart } from "./OnMachine";
import { look, showing, useMachines } from "./store";
import { LOCAL, type Machine } from "./types";

/** The jobs a start runs: Lighthouses' own (a start, step 27's serve). */
const STARTS = new Set([
  "start",
  "serve",
  "client-connect",
  "client-direct",
  "client-copy",
  "client-copy-direct",
  "client-add-groups",
  "client-upgrade",
  "client-disconnect",
  "client-unlist",
]);

export function LighthousesPage() {
  const s = useMachines();
  const [starting, setStarting] = useState(false);
  useEffect(() => {
    showing(true);
    void look();
    return () => showing(false);
  }, []);
  const all = s.machines || [];
  const missed = unread(s.found, all);
  return (
    <div className="mc-page mc-lighthouses">
      <div className="mc-head">
        <h1>Instances</h1>
        {!starting ? (
          <button type="button" className="mc-btn primary" onClick={() => setStarting(true)}>
            Start a new server…
          </button>
        ) : null}
        <button type="button" className="mc-btn mc-again" disabled={s.looking} onClick={() => void look()}>
          {s.looking ? "Searching…" : "Search again"}
        </button>
      </div>
      {s.error ? (
        <div className="mc-error" role="alert">
          {s.error}
        </div>
      ) : null}
      {starting ? <NewServer all={all} close={() => setStarting(false)} /> : null}
      <Jobs jobs={s.jobs.filter((j) => STARTS.has(j.what))} />
      {s.machines === null ? (
        s.error ? null : (
          <p className="mc-quiet">Loading instances…</p>
        )
      ) : (
        <div className="mc-servers" aria-label="Servers">
          {cards(all, s.found, s.here, s.own).map((c) => (
            <Card key={c.key} c={c} all={all} />
          ))}
        </div>
      )}
      {s.found === null && s.looking ? <p className="mc-quiet">Searching each machine's Lighthouse folders…</p> : null}
      {s.machines !== null ? (
        <details className="mc-details mc-discovery">
          <summary>Discovery settings{missed.length ? " · Some folders couldn’t be searched" : ""}</summary>
          <FoldersPart all={all} />
          {missed.length ? (
            <div className="mc-unread" role="note" aria-label="Not searched">
              <ul>
                {missed.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {s.found ? (
            <details className="mc-details">
              <summary>Scan results</summary>
              {s.found.map((f) => (
                <div key={f.machine} className="mc-facts">
                  {f.machine === LOCAL ? nameOf(all.find((m) => m.local) ?? { name: LOCAL }) : f.machine}
                  {" · "}
                  {f.error ?? f.folders.join(", ")}
                  {f.said.map((x) => (
                    <div key={x.folder} className="mc-said">
                      {x.folder} · {x.why}
                    </div>
                  ))}
                </div>
              ))}
            </details>
          ) : null}
        </details>
      ) : null}
    </div>
  );
}

/** A Lighthouse: a frame around its server and its clients. Which Lighthouse it is -- the one this window shows, or another
 * -- is the frame's own word, apart from any machine's, server's or client's name; the row this window is served by is
 * marked in it. */
function Card({ c, all }: { c: ServerCard; all: Machine[] }) {
  return (
    <section
      className={`mc-server${c.mine ? " mc-this" : ""}`}
      aria-label={c.mine ? "This Lighthouse" : `Another Lighthouse, its server ${c.head.name}`}
    >
      <header className="mc-lighthouse">
        <h2>{c.mine ? "This Lighthouse" : "Another Lighthouse"}</h2>
        {c.mine ? <span className="mc-tag">shown in this window</span> : null}
      </header>
      <div className="mc-clients mc-the-server" role="group" aria-label="Server">
        <h3>Server</h3>
        <Row
          r={c.head}
          tag={c.here === c.head.key ? "you are here" : null}
          all={all}
          data={c.mine ? c.replica : undefined}
        />
      </div>
      <div className="mc-clients" role="group" aria-label="Clients">
        <h3>Clients</h3>
        {c.clients.map((r) => (
          <Row
            key={r.key}
            r={r}
            tag={c.here === r.key ? "you are here" : null}
            all={all}
            server={c.head}
            directData={r.machine === c.replica?.machine ? c.replica?.path : undefined}
          />
        ))}
        {c.clients.length === 0 || c.note ? (
          <p className="mc-quiet mc-none">{c.note || (c.mine ? "No clients connected" : "No clients found")}</p>
        ) : null}
      </div>
    </section>
  );
}

/** What can be done to an instance, by what it is (module doc). */
function Actions({
  r,
  all,
  server,
  directData,
  data,
}: {
  r: InstanceRow;
  all: Machine[];
  server?: InstanceRow;
  directData?: string;
  data?: ServerCard["replica"];
}) {
  if (r.replica?.groups && !r.replica.standby)
    return <AddClientGroups client={{ ...r.replica, groups: r.replica.groups }} all={all} />;
  if (r.what === "this")
    return (
      <>
        <AddClientOfThis all={all} />
        <FullClientForm server={r} all={all} data={data} />
        <MoveServer all={all} />
      </>
    );
  if (r.what === "client-of-this")
    return (
      <>
        {directData ? (
          <DirectClientUpgrade machine={r.machine} data={directData} all={all} />
        ) : server ? (
          <FullClientForm server={server} all={all} replace={r.machine} />
        ) : null}
        <RemoveClient r={r} />
      </>
    );
  if (r.what === "server" && !r.running) return <StartIt r={r} all={all} />;
  // (a client joins a server on another machine, step 32: this machine's own are opened, not joined)
  if (r.what === "server")
    return (
      <>
        {r.here ? <OpenIt r={r} /> : <AddClientHere r={r} all={all} />}
        <FullClientForm server={r} all={all} />
      </>
    );
  return (
    <>
      {r.what === "client" && r.here && r.running && !r.noWindow ? (
        r.server === "stopped" ? (
          <span className="mc-facts">Its server isn't running</span>
        ) : (
          <OpenIt r={r} />
        )
      ) : null}
      <ClientLifecycle r={r} all={all} />
    </>
  );
}

/** An instance's row: its alias, then its machine and home path (`where`), and what can be done to it. */
function Row({
  r,
  tag,
  all,
  server,
  directData,
  data,
}: {
  r: InstanceRow;
  tag: string | null;
  all: Machine[];
  server?: InstanceRow;
  directData?: string;
  data?: ServerCard["replica"];
}) {
  return (
    <div className="mc-row" data-instance={r.key} data-state={r.running ? "running" : "stopped"}>
      <div className="mc-line">
        <div className="mc-instance-summary">
          <div className="mc-instance-title">
            <span
              className={`mc-dot ${r.what === "none" && !r.path ? "" : r.running ? "on" : "off"}`}
              aria-hidden="true"
            />
            <span className="mc-name">{r.name}</span>
            {r.kind && r.what !== "this" && r.what !== "server" ? (
              <span className="mc-kind">{r.kind.replace(/^a /, "")}</span>
            ) : null}
            {tag ? <span className="mc-tag">{tag}</span> : null}
          </div>
          {r.where ? <div className="mc-facts mc-where">{r.where}</div> : null}
          {r.replica && (
            <div className="mc-facts">
              Shared groups: {r.replica.groups === null ? "All groups" : r.replica.groups.join(", ") || "None"}
            </div>
          )}
        </div>
        <div className="mc-actions">
          <Actions r={r} all={all} server={server} directData={directData} data={data} />
        </div>
      </div>
      {r.lines.length ? (
        <details className="mc-details mc-instance-details">
          <summary>Activity</summary>
          {r.lines.map((line) => (
            <div key={line} className="mc-facts">
              {line}
            </div>
          ))}
        </details>
      ) : null}
    </div>
  );
}
