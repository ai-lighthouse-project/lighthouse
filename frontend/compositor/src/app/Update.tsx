// SETTINGS' UPDATE, as the logo's menu draws it (About.tsx): its button at the menu's top right, beside the ×, and
// the card it opens under the menu's head -- what updating would change and close, the apps with a newer version
// (each ticked to update too), the tests run first, then the update's steps as it goes (features/update/store.ts).
import { useEffect, useState } from "react";
import { useChrome } from "../core/store/chrome";
import {
  dismiss,
  page,
  peek,
  RUNNING,
  serverNeedsUpdate,
  start,
  tick,
  toggle,
  useUpdate,
  type Check,
  type Plan,
  type PlanAgent,
  type Progress,
  type Step,
} from "../features/update/store";

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Agents named, a few, then how many more. */
function named(agents: PlanAgent[], most = 6): string {
  const names = agents.map((a) => a.name || a.agent.slice(0, 8));
  return names.length > most ? `${names.slice(0, most).join(", ")} and ${names.length - most} more` : names.join(", ");
}

/** The button at the menu's top right. */
export function UpdateButton() {
  const open = useUpdate((s) => s.open);
  const running = useUpdate((s) => s.progress?.state === "running");
  return (
    <button
      id="update-btn"
      type="button"
      className="about-update"
      aria-expanded={open ? "true" : "false"}
      aria-controls="update"
      title="Update Lighthouse and its apps"
      onClick={toggle}
    >
      {running ? "Updating…" : "Update"}
    </button>
  );
}

/** The card, under the menu's head, while its button is pressed. */
export function UpdateCard() {
  const about = useChrome((s) => s.about);
  const settings = useChrome((s) => s.settings);
  const open = useUpdate((s) => s.open);
  const progress = useUpdate((s) => s.progress);
  const stale = useUpdate((s) => s.stale && !s.following);
  useEffect(() => {
    if (about && settings) void peek(); // (an update under way, shown as the menu opens)
  }, [about, settings]);
  if (!open) return null;
  return (
    <section className="about-sec update" id="update" aria-label="Update">
      {stale ? <Stale /> : progress ? <Following p={progress} /> : <Planned />}
    </section>
  );
}

/** This page older than its platform (features/update/stale.ts): what it means, and Reload. */
function Stale() {
  return (
    <div className="upd-stale" id="update-stale" role="alert">
      <p className="upd-line">
        <b>Lighthouse was updated</b>
      </p>
      <p className="cfg-note">
        This page still runs the code of before, so until it is loaded again it keeps none of its changes to your tabs.
        Reload it to use the new Lighthouse.
      </p>
      <div className="upd-go">
        <button type="button" id="update-reload" className="primary" onClick={() => page.reload()}>
          Reload
        </button>
      </div>
    </div>
  );
}

function Planned() {
  const plan = useUpdate((s) => s.plan);
  const asking = useUpdate((s) => s.asking);
  const error = useUpdate((s) => s.error);
  const ticked = useUpdate((s) => s.ticked);
  const starting = useUpdate((s) => s.starting);
  if (!plan) return <p className="cfg-note">{asking || !error ? "Checking for updates…" : error}</p>;
  const galaxiaToo = plan.can && !plan.up_to_date;
  const server = serverNeedsUpdate(plan);
  const serverBlocked = plan.server_update?.state === "blocked";
  const backends = plan.backends.length + plan.stops.length;
  const clients = plan.clients?.length ?? 0;
  const apps = plan.apps.filter((a) => ticked[a.name]).length;
  return (
    <>
      <GalaxiaSaid plan={plan} />
      <ServerSaid server={plan.server_update} />
      {galaxiaToo ? (
        <Closes plan={plan} />
      ) : backends || clients ? (
        <div className="upd-closes">
          <h4>What restarts</h4>
          <ul>
            <BackendsSaid plan={plan} />
            <ClientsSaid plan={plan} />
          </ul>
        </div>
      ) : null}
      <Apps plan={plan} ticked={ticked} />
      <OldRuleSaid plan={plan} />
      {error ? <p className="cfg-note err">{error}</p> : null}
      <div className="upd-go">
        {galaxiaToo ? (
          <button type="button" id="update-force" disabled={starting} onClick={() => void start(true)}>
            Update without the tests
          </button>
        ) : null}
        <button
          type="button"
          id="update-go"
          className={plan.full && galaxiaToo ? "primary danger" : "primary"}
          disabled={starting || serverBlocked || (!galaxiaToo && !server && !apps && !backends && !clients)}
          onClick={() => void start(false)}
        >
          {starting ? "Starting…" : goSaid(plan, galaxiaToo, apps)}
        </button>
      </div>
    </>
  );
}

/** The Update button's words: what it does. */
export function goSaid(plan: Plan, galaxiaToo: boolean, apps: number): string {
  const did: string[] = [];
  if (galaxiaToo) did.push("update Lighthouse");
  else if (plan.server_update?.state === "update") did.push("update the data server");
  else if (plan.server_update?.state === "reconnect") did.push("check the data server connection");
  else if (plan.backends.length) did.push(`restart ${plural(plan.backends.length, "backend")}`);
  else if (plan.stops.length) did.push(`stop ${plural(plan.stops.length, "backend")}`);
  else if (plan.clients?.length) did.push(`restart ${plural(plan.clients.length, "client")}`);
  if (apps) did.push(galaxiaToo ? plural(apps, "app") : `update ${plural(apps, "app")}`);
  return did.length ? upper(did.join(" and ")) : "Nothing to update";
}

function ServerSaid({ server }: { server: Plan["server_update"] }) {
  if (!server || server.state === "current") return null;
  if (server.state === "blocked") return <p className="cfg-note bad">Data server unavailable. {server.why}</p>;
  if (server.state === "reconnect")
    return (
      <p className="cfg-note">
        The data server on {server.machine} is updated. Check whether this replica can reconnect.
      </p>
    );
  return (
    <p className="cfg-note">
      The data server on <b>{server.machine}</b> updates first. This replica waits for it to reconnect.
      {server.full ? " The data server briefly goes offline while its supervisor restarts." : null}
    </p>
  );
}

/** "Chat's backend", "Sandboxes' backend". */
export const backendOf = (label: string): string => `${label}${label.endsWith("s") ? "'" : "'s"} backend`;

/** The apps' backends restarted, and those stopped (their apps gone), each with what that closes. */
function BackendsSaid({ plan }: { plan: Plan }) {
  return (
    <>
      {plan.backends.map((b) => (
        <li key={b.name} data-backend={b.name} title={b.why}>
          <b>{backendOf(b.label)}.</b> {b.closes}
        </li>
      ))}
      {plan.stops.map((b) => (
        <li key={b.name} data-stop={b.name}>
          <b>{backendOf(b.label)} stops.</b> {b.closes}
        </li>
      ))}
    </>
  );
}

/** (32.2c) The clients on this machine restarted on the new code -- each one's own processes, its window and its
 * link to its server -- each with what that closes: its server keeps listing this machine. */
function ClientsSaid({ plan }: { plan: Plan }) {
  return (
    <>
      {(plan.clients ?? []).map((c) => (
        <li key={c.server} data-client={c.server} title={c.why}>
          <b>The client here of {c.server}.</b> {c.closes}
        </li>
      ))}
    </>
  );
}

/** (step 43, I6) The other instances of this server here: each restarted as this one is (in a full restart, stopped
 * and started again, its agents ending), else said why not -- another checkout's (its own update's), or not running. */
function InstancesSaid({ plan }: { plan: Plan }) {
  return (
    <>
      {(plan.instances ?? []).map((i) => (
        <li key={i.id} data-instance={i.name} title={i.home}>
          <b>The instance {i.name} here.</b>{" "}
          {!i.running
            ? "Not running: nothing to restart."
            : !i.same
              ? `It runs from ${i.checkout}: not restarted (its own update's)${plan.full ? "; its server stops and starts again with this restart" : ""}.`
              : plan.full
                ? "Stopped and started again too: every agent of it ends."
                : "Restarted the same, after this one."}
        </li>
      ))}
    </>
  );
}

/** What each state of a run on the old rule means (step 32.3a), for the user to act on. */
const OLD_RULE_SAID: Record<string, string> = {
  waiting: "starts again with a run token once its turn is over, its conversation kept",
  kept: "keeps the old rule until it ends",
  failed: "its terminal didn't start again with a run token",
  starting: "started again with a run token, coming up in its terminal",
  asking: "started again with a run token",
  stored: "launched before its tools carried its run token: starts again once its turn is over, its conversation kept",
};

/** (step 32.3a) The runs from before run tokens: those that still run without one, those started again with one and
 * not ready yet (at a menu or a dialog: waiting on the user), and those that could not be started again -- each named,
 * with what it means and why. */
function OldRuleSaid({ plan }: { plan: Plan }) {
  const runs = plan.old_rule ?? [];
  if (!runs.length) return null;
  return (
    <div className="upd-closes" data-old-rule="">
      <h4>Agents from before run tokens</h4>
      <ul>
        {runs.map((r) => (
          <li key={r.agent} data-old-rule-agent={r.agent} data-state={r.state}>
            <b>{r.name || r.agent.slice(0, 8)}.</b> {upper(OLD_RULE_SAID[r.state] ?? r.state)}.
            {r.why ? <> {upper(r.why)}.</> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Lighthouse's own part: up to date, or the commits it would take (folded), or why it can't. */
function GalaxiaSaid({ plan }: { plan: Plan }) {
  if (plan.up_to_date)
    return (
      <p className="upd-line">
        {plan.server_update && plan.server_update.state !== "current" ? "This replica" : "Lighthouse"} is up to date{" "}
        <code>{plan.live?.short}</code>
      </p>
    );
  if (!plan.can && !plan.target) return <p className="cfg-note bad">Lighthouse can't update: {plan.why_not}</p>;
  const n = plan.changes.length + plan.more;
  return (
    <>
      <details className="upd-changes">
        <summary>
          <span className="tw" aria-hidden="true"></span>Lighthouse <code>{plan.live?.short}</code> →{" "}
          <code>{plan.target?.short}</code> · {plural(n, "change")}
        </summary>
        <ul>
          {plan.changes.map((c) => (
            <li key={c.commit}>
              <code>{c.short}</code> {c.subject}
            </li>
          ))}
          {plan.more ? <li>… and {plan.more} more</li> : null}
        </ul>
      </details>
      {!plan.can && plan.server_update?.state !== "blocked" ? (
        <p className="cfg-note bad">Lighthouse can't update: {plan.why_not}</p>
      ) : null}
    </>
  );
}

/** The desktop app built again (galaxia/cli/update.py's DESKTOP): it relaunches. */
function DesktopSaid({ desktop }: { desktop: NonNullable<Plan["desktop"]> }) {
  return (
    <>
      <b>{upper(desktop.label)}.</b> {desktop.closes}
    </>
  );
}

/** What updating Lighthouse restarts and closes: a full restart's warning, with every agent it ends; else each service
 * restarted and what that closes, then the apps' backends, then the hook servers (restarted last: the update's end
 * waits for none of their replies), then this machine's clients (32.2c: nor for their links) -- and, either way, the
 * desktop app built again where it is (it relaunches). Then the tests run first. In the order the update runs them. */
function Closes({ plan }: { plan: Plan }) {
  const running = plan.agents.filter((a) => RUNNING.has(a.status));
  const said = (r: Plan["restarts"][number]) => (
    <li key={r.name} data-restart={r.name}>
      <b>{upper(r.label)}.</b> {r.closes}
      {r.name === "hooks" && running.length ? <> Running now: {named(running)}.</> : null}
    </li>
  );
  return (
    <>
      {plan.full ? (
        <div className="upd-full" role="alert">
          <b>A full restart.</b> {plan.full.closes}
          {plan.agents.length ? (
            <div className="upd-ends">
              {plural(plan.agents.length, "agent")} end: {named(plan.agents)}.
            </div>
          ) : null}
          {plan.clients?.length || plan.instances?.length ? (
            <ul className="upd-ends">
              <ClientsSaid plan={plan} />
              <InstancesSaid plan={plan} />
            </ul>
          ) : null}
          {plan.desktop ? (
            <div className="upd-ends" data-restart="desktop">
              <DesktopSaid desktop={plan.desktop} />
            </div>
          ) : null}
        </div>
      ) : (
        <div className="upd-closes">
          <h4>What restarts</h4>
          <ul>
            {plan.restarts.filter((r) => r.name !== "hooks").map(said)}
            <BackendsSaid plan={plan} />
            {plan.restarts.filter((r) => r.name === "hooks").map(said)}
            <ClientsSaid plan={plan} />
            <InstancesSaid plan={plan} />
            {plan.desktop ? (
              <li data-restart="desktop">
                <DesktopSaid desktop={plan.desktop} />
              </li>
            ) : null}
          </ul>
        </div>
      )}
      <CheckSaid />
    </>
  );
}

function CheckSaid() {
  const check = useUpdate((s) => s.check);
  return <p className="cfg-note upd-check">{checkSaid(check)}</p>;
}

/** The go-live check, said: what runs first, and that nothing changes if a test fails. */
export function checkSaid(check: Check | "asking" | null): string {
  if (check === "asking") return "First, the tests these changes can affect run (working out which…).";
  if (check && !check.tests) return "No test is affected by these changes.";
  if (check)
    return (
      `First, ${check.tests} of ${check.of} tests these changes can affect run, about ` +
      `${plural(check.minutes, "minute")}. If one fails, nothing changes.`
    );
  return "First, the tests these changes can affect run. If one fails, nothing changes.";
}

function Apps({ plan, ticked }: { plan: Plan; ticked: Record<string, boolean> }) {
  if (!plan.apps.length) return <p className="cfg-note">Every app is up to date.</p>;
  return (
    <div className="upd-apps">
      <h4>Apps with a newer version</h4>
      {plan.apps.map((a) => (
        <label key={a.name} className="upd-app">
          <input
            type="checkbox"
            data-app={a.name}
            checked={!!ticked[a.name]}
            onChange={(e) => tick(a.name, e.currentTarget.checked)}
          />
          <span>{a.label}</span>
          <span className="cfg-note">
            {a.open ? `restarts; ${plural(a.open, "open panel")} reload` : "restarts; none open"}
          </span>
        </label>
      ))}
    </div>
  );
}

const MARK: Record<Step["state"], string> = { waiting: "○", running: "", done: "✓", failed: "✕", skipped: "–" };

/** For how long a step has run, said once it is over a minute (the clock read every 15 s, not as it draws). */
function useMinutes(since: number | undefined): string {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000), 15000);
    return () => clearInterval(t);
  }, []);
  if (!since) return "";
  const m = Math.floor((now - since) / 60);
  return m >= 1 ? ` · ${plural(m, "minute")} so far` : "";
}

function StepSaid({ s }: { s: Step }) {
  const so_far = useMinutes(s.state === "running" ? (s.at ?? undefined) : undefined);
  return (
    <li data-state={s.state} data-step={s.name}>
      <i aria-hidden="true">{MARK[s.state]}</i>
      <span>
        {s.label}
        {so_far}
        {s.said ? <span className="cfg-note"> · {s.said}</span> : null}
      </span>
    </li>
  );
}

/** An update under way, or ended: its steps, what it said, its log. */
function Following({ p }: { p: Progress }) {
  const galaxia = p.from?.commit !== p.to?.commit;
  const server = p.steps.some((step) => step.name === "server_update");
  const title =
    p.state === "running"
      ? galaxia
        ? `Updating Lighthouse to ${p.to?.short ?? ""}`
        : server
          ? "Updating the data server"
          : p.apps.length
            ? "Updating apps"
            : "Restarting backends"
      : p.state === "done"
        ? "Updated"
        : "The update stopped";
  return (
    <div className="upd-run" data-state={p.state}>
      <p className="upd-line">
        <b>{title}</b>
      </p>
      <ol className="upd-steps">
        {p.steps.map((s) => (
          <StepSaid key={s.name} s={s} />
        ))}
      </ol>
      {p.state === "running" ? (
        <p className="cfg-note">
          {p.full ? "Every agent ends during the restart. " : ""}
          {galaxia ? "The page loads again on its own once Lighthouse is back." : ""}
        </p>
      ) : null}
      {p.state === "done" ? (
        <p className="cfg-note">
          {upper(p.said)}
          {galaxia ? ". Loading the page again…" : "."}
        </p>
      ) : null}
      {p.state === "failed" ? (
        <>
          <p className="cfg-note err">{upper(p.said)}.</p>
          <div className="upd-go">
            <button type="button" id="update-close" onClick={dismiss}>
              Close
            </button>
          </div>
        </>
      ) : null}
      <p className="cfg-note upd-log">
        Its log: <code>{p.log}</code>
      </p>
    </div>
  );
}
