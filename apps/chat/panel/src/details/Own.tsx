// THE AGENT'S OWN SECTION (DESIGN.md, step 25.4), at the top of Details: what the agent is made of and given -- the
// harness it runs on; (34c) the Lighthouse instance it runs on; its executor, where its commands and edits run: "Its
// commands on <instance>", the folder there (this home's as ~/..., a long one cut at its start, whole in its title),
// what is wrong with reaching that instance -- with Change...,
// the executor picker the Sidebar's card opens too (@galaxia/ui's ExecutorPicker), drawn under the row: a machine and
// folder picked, agents.executor (the host's moveExecutor), a refusal said in the picker, which stays; moved, the picker
// closed, and the row as the page tells it next (ui.pane's `own`: the home's); and the other apps given to it, each its
// mark and name -- one with a panel shown by a click (the host's openApp), one with none only listed. (25.5) An agent
// with no executor of its own has the row too, saying where its commands run now and that it is not its own: its
// task's executor (one put in its task: "its task's"), or a Local one at its folder on This Mac, opened at its first
// command ("not its own yet": an agent started before step 25, or whose machine was removed); Change... gives it its
// own there. (The home does not say which harnesses have a machine part, so one with none -- Antigravity, OpenCode,
// Pi -- has the row as well.) (Step 35) Its group, who it shares context with, and Change… (Group.tsx). The beginning of
// an agent's settings.
import { useEffect, useRef, useState } from "react";
import { ExecutorPicker, type ExecutorPicked, type PickerTold } from "@galaxia/ui/ExecutorPicker";
import { ago } from "@galaxia/ui/format";
import { tildePath } from "@galaxia/ui/highlight";
import { executorChoices, LOCAL, machineTrouble } from "@galaxia/ui/home/executors";
import { instanceName } from "@galaxia/ui/home/instances";
import { StrokeIcon } from "@galaxia/ui/Icon";
import { failed } from "../core/api/types";
import { harnessLabel, harnessOf, runsHere } from "../core/model/harness";
import { ICONS } from "../core/page/icons";
import { GroupRow } from "./Group";
import type { AgentOwn, DetailsFeed, DetailsHost, GivenApp } from "./types";

/** A path's end, where it tells one folder from another (the card's cut). */
const tail = (t: string, n: number) => (t.length > n ? "…" + t.slice(-(n - 1)) : t);
const NOT_YET: PickerTold = { busy: false, error: "" };

/** Its executor's row, and the picker under it once Change... is pressed. */
function ExecutorRow({ feed, host, own }: { feed: DetailsFeed; host: DetailsHost; own: AgentOwn }) {
  const x = own.executor,
    homeDir = feed.home?.home_dir;
  const [opened, setOpened] = useState(0); // (0: closed; each opening a picker anew)
  const [told, setTold] = useState<PickerTold>(NOT_YET);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (opened) box.current?.querySelector<HTMLInputElement>("input")?.focus();
  }, [opened]);
  const trouble = machineTrouble({ machines: own.machines }, x.machine, ago);
  const folder = x.folder ? (x.machine === LOCAL ? tildePath(x.folder, homeDir) : x.folder) : "";
  const where = [`Its commands on ${instanceName(x.machine)}`, folder ? tail(folder, 40) : ""]
    .filter(Boolean)
    .join(" · ");
  // (25.5) where it is not its own: whose it is, and so what Change... does
  const notOwn =
    x.via === "task"
      ? ["its task's", "its task's executor, one put in its task: it has none of its own"]
      : x.via === "local"
        ? ["not its own yet", "a Local executor at its folder, opened at its first command: it has none of its own yet"]
        : null;
  const close = () => {
    setOpened(0);
    setTold(NOT_YET);
  };
  const go = ({ move }: ExecutorPicked) => {
    if (told.busy || !host.moveExecutor) return;
    setTold({ busy: true, error: "" });
    host
      .moveExecutor(move.machine, move.folder)
      .then(close, (e: unknown) => setTold({ busy: false, error: String((e as Error)?.message || e) }));
  };
  return (
    <>
      <div
        className="own-row exec"
        data-machine={x.machine}
        data-via={x.via}
        title={`Where its commands and edits run: ${x.folder || ""}${notOwn ? ` -- ${notOwn[1]}. Change... gives it its own` : ""}`}
      >
        <StrokeIcon d={ICONS.terminal} size={14} />
        <span className="nm">{where}</span>
        {notOwn ? <span className="via">{notOwn[0]}</span> : null}
        {trouble ? <span className="trouble">{trouble}</span> : null}
        {host.moveExecutor ? (
          <button
            type="button"
            className="change"
            aria-expanded={!!opened}
            onClick={() => (opened ? close() : setOpened((n) => n + 1))}
          >
            Change…
          </button>
        ) : null}
      </div>
      {opened ? (
        <div
          ref={box}
          className="executor-box"
          role="group"
          aria-label="Where it runs its commands"
          onKeyDown={(ev) => {
            if (ev.key !== "Escape") return;
            ev.preventDefault(); // (the picker closed, not Details)
            close();
          }}
        >
          <ExecutorPicker
            key={opened}
            w={executorChoices({ machines: own.machines, home_dir: homeDir }, feed.info, x, ago)}
            told={told}
            go={go}
          />
        </div>
      ) : null}
    </>
  );
}

function HarnessRow({ feed, host, current }: { feed: DetailsFeed; host: DetailsHost; current: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const change = host.switchHarness;
  const allowed = change && !feed.snapshot && feed.info.session && !feed.info.session.machine && !feed.info.instance;
  const targets = allowed
    ? (harnessOf(feed.home, current)?.switch_targets ?? []).filter(
        (target) => target !== current && feed.home?.harnesses?.includes(target) && runsHere(feed.home, target),
      )
    : [];
  async function switchToTarget(target: string) {
    if (!change) return;
    setBusy(true);
    setError("");
    try {
      await change(target);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="own-row harness">
      <span className="lbl">Harness</span>
      <span className="nm">{harnessLabel(feed.home, current)}</span>
      {busy ? (
        <span role="status">Waiting for a model-call boundary…</span>
      ) : (
        targets.map((target) => (
          <button key={target} type="button" className="change" onClick={() => void switchToTarget(target)}>
            Switch to {harnessLabel(feed.home, target)}
          </button>
        ))
      )}
      {error ? (
        <span role="alert" className="trouble">
          {error}
        </span>
      ) : null}
    </div>
  );
}

/** An app given to it: its mark (else an app's icon) and name; a click shows one with a panel. */
function Given({ o, host }: { o: GivenApp; host: DetailsHost }) {
  const face = o.mark ? <img src={o.mark} alt="" draggable={false} /> : <StrokeIcon d={ICONS.app} size={14} />;
  if (!o.panel || !host.openApp)
    return (
      <div className="own-app none" data-app={o.app} title={`${o.label}: it has no panel to show`}>
        {face}
        <span className="nm">{o.title}</span>
        <span className="what">no panel</span>
      </div>
    );
  return (
    <button
      type="button"
      className="own-app"
      data-app={o.app}
      title={`Show ${o.title}`}
      onClick={() => host.openApp!(o.app, o.id)}
    >
      {face}
      <span className="nm">{o.title}</span>
    </button>
  );
}

/** The section (module doc). */
export function AgentSection({ feed, host }: { feed: DetailsFeed; host: DetailsHost }) {
  const { info } = feed,
    own = feed.own || null;
  const got = feed.agent && !failed(feed.agent) ? feed.agent : null;
  const harness = info.session?.harness || info.harness || got?.harness || null;
  const apps = own ? own.apps : [];
  // (32.3d1) the machine its runs run on: a client of the home's, else this one (its row's `machine` none)
  const runsOn = info.session?.machine || LOCAL;
  const machines = { machines: own?.machines };
  // (step 43, I3) another Lighthouse instance of this server runs it: only that one drives it
  const peer = info.instance || null;
  return (
    <section className="agent-own" aria-label="Agent">
      <h4>
        Agent
        <span>what it runs on and is given</span>
      </h4>
      {harness ? <HarnessRow key={feed.key} feed={feed} host={host} current={harness} /> : null}
      {peer ? (
        <div
          className="own-row runs-on peer"
          data-instance={peer.name}
          title={`Its harness, its terminal and its relay run on ${peer.name}, another Lighthouse of this server (${peer.home}): only ${peer.name} drives it`}
        >
          <span className="lbl">Runs on</span>
          <span className="nm">{peer.name}</span>
          {peer.up === false ? <span className="trouble">not running</span> : null}
        </div>
      ) : (
        <div
          className="own-row runs-on"
          data-machine={runsOn}
          title={
            runsOn === LOCAL
              ? "Its harness runs on this Lighthouse"
              : `Its harness, its terminal and its relay run on ${runsOn}, a client of this Lighthouse: it stays there`
          }
        >
          <span className="lbl">Runs on</span>
          <span className="nm">{instanceName(runsOn)}</span>
          {runsOn !== LOCAL && machineTrouble(machines, runsOn, ago) ? (
            <span className="trouble">{machineTrouble(machines, runsOn, ago)}</span>
          ) : null}
        </div>
      )}
      {own ? <ExecutorRow feed={feed} host={host} own={own} /> : null}
      {info.role === "coordinator" || feed.snapshot ? null : (
        <GroupRow feed={feed} host={host} name={info.name?.text || "this agent"} />
      )}
      {apps.length ? (
        <div className="own-apps" role="group" aria-label="Apps given to it">
          <div className="lbl">Apps given to it</div>
          {apps.map((o) => (
            <Given key={o.id} o={o} host={host} />
          ))}
        </div>
      ) : null}
    </section>
  );
}
