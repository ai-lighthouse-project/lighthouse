// The actor under its turn: at work (the line under a running turn, and its stage below the turn), done (its avatar
// still, a check at its corner), and how a turn stopped short.
import { useState, type ReactNode } from "react";
import type { StoppedSays } from "../core/api/types";
import { ago, lasting, spell } from "@lighthouse/ui/format";
import { AtRest, AtWork } from "@lighthouse/ui/stage/Stage";
import { bareAvatar, type Work } from "@lighthouse/ui/stage/model";
import { inkStyle, useChat } from "./context";
import { useChatData } from "./data";
import { CallLabel, CallView } from "./side/CallView";
import { callKey } from "./hold";
import type { Actor, CallRun, Harnesses, Turn } from "./types";

/** The actor's avatar small, out of its circle (`none`: what stands for it without one); a line short of height shows it. */
function MiniAvatar({ none }: { none: ReactNode }) {
  const { feed } = useChat();
  const src = bareAvatar(feed.info);
  return (
    <span className="fl-mini" aria-hidden="true">
      {src ? <img src={src} alt="" draggable="false" /> : none}
    </span>
  );
}

// The actor's latest activity can still be from the previous turn. Sending a message starts the elapsed timer.
export function activitySince(last: number | null | undefined, began: number | null): number | null {
  return last != null && began != null && last > began ? last : null;
}

/** Whether two copies of one call say something different of how it runs. */
const moved = (a: CallRun, b: CallRun): boolean =>
  a.running !== b.running || a.error !== b.error || a.output !== b.output || a.exit !== b.exit || a.took !== b.took;

/** The lines under a running turn, in one place while it runs, whatever comes above them: what it does now (`now`; the
 * call it runs, `doing`: "Running:" and the call -- "Ran:" or "Failed:" once it has run, the lines keeping it said a
 * while (hold.ts); `known` false: how it went not seen, no colour said), and under it when the actor last did
 * something (`last`; its last try, `retrying`) and how long the turn has run (since `at`). The look's "Simple": the actor at their left, beside both.
 * Short of height (the `talk` container), all on one line, behind the actor's avatar small. A click on the call it runs
 * opens it under them: its call and what it has printed so far, as the commands at the left show it -- kept open as it
 * runs and once it has run (`call`: its latest call, run), not taken away as it ends under the reader's eyes, until they
 * fold it or open the next; "Ran:" or "Failed:" and its words over it then, a click there folding it. */
export function Working({
  last,
  at,
  now,
  doing = null,
  known = true,
  call = null,
  retrying = false,
}: {
  last: number | null;
  at: number | null;
  now: string;
  doing?: CallRun | null;
  known?: boolean;
  call?: CallRun | null;
  retrying?: boolean;
}) {
  const { feed, host } = useChat();
  // the look's "Simple": the actor itself beside these lines, small and moving as it does -- none under the turn then
  // (files-view.css puts .fl-status away); "Acting", its stage under the turn, and here its avatar when short
  const me = host.avatarMode() === "simple" && !!bareAvatar(feed.info);
  // the call opened, as last seen -- its latest copy while the turn still has it (running, or run with only thinking
  // after it), else as it was then
  const [kept, keep] = useState<CallRun | null>(null);
  const latest = kept ? ([doing, call].find((c) => c && callKey(c) === callKey(kept)) ?? null) : null;
  if (latest && kept && moved(latest, kept)) keep(latest); // (kept as it goes: shown as it was once the turn has it no more)
  const opened = latest ?? kept;
  const openRunning = !!(opened && doing && callKey(opened) === callKey(doing));
  return (
    <div className={"fl-working" + (me ? " with-me" : "")}>
      {me ? (
        <span className="fl-me" aria-hidden="true">
          <AtWork info={feed.info} work={null} mode="simple" />
        </span>
      ) : (
        <MiniAvatar none={<span className="spin" />} />
      )}
      <div className="now">
        {/* (read out: what it does, not each call's words as they come) */}
        {doing && !doing.running ? (
          <>
            <span className={"dot" + (doing.error ? " err" : known ? " ok" : "")} aria-hidden="true">
              ●
            </span>
            <span role="status" className={"lbl" + (doing.error ? " err" : "")}>
              {doing.error ? "Failed:" : "Ran:"}
            </span>
          </>
        ) : (
          <span role="status" style={inkStyle(feed.info)}>
            {doing ? "Running:" : now}
          </span>
        )}
        {doing ? (
          <button
            type="button"
            className="doing"
            aria-expanded={openRunning}
            title={
              openRunning
                ? "Fold the command"
                : doing.running
                  ? "Show the command and what it has printed so far"
                  : "Show the command and what it printed"
            }
            onClick={() => keep(openRunning ? null : doing)}
          >
            <CallLabel c={doing} n={200} />
          </button>
        ) : null}
      </div>
      <div className="fl-times" aria-hidden="true">
        {last != null ? (
          <>
            {retrying ? "last try " : "last activity "}
            <span data-ago={last}>{ago(last)}</span>
          </>
        ) : null}
        {at != null ? (
          <>
            {last != null ? " · " : null}
            <span data-lasting={at}>{lasting(at)}</span> so far
          </>
        ) : null}
        {feed.canInterrupt ? `${last != null || at != null ? " · " : ""}esc to interrupt` : null}
      </div>
      {opened ? (
        <div className="fl-call-open">
          {openRunning ? null : (
            <button type="button" className="ran" title="Fold the command" onClick={() => keep(null)}>
              <span className={"dot " + (opened.error ? "err" : "ok")}>●</span>
              <span className={"lbl" + (opened.error ? " err" : "")}>{opened.error ? "Failed:" : "Ran:"}</span>
              <span className="first">
                <CallLabel c={opened} n={200} />
              </span>
            </button>
          )}
          <CallView call={opened.call} ran={openRunning ? opened : { ...opened, running: false }} />
        </div>
      ) : null}
    </div>
  );
}

/** When a turn ended, on the clock: its hour and minute -- its day too, if that is not today. */
export function endedAt(end: number): string {
  const d = new Date(end * 1000);
  const today = d.toDateString() === new Date().toDateString();
  return d.toLocaleString(
    [],
    today
      ? { hour: "numeric", minute: "2-digit" }
      : { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" },
  );
}

/** A turn over, as its harness's own terminal ends one: "Worked for 2m 05s", from its message to its last event (`end`;
 * from a server without it, the actor's last activity), and when that was ("3:42 PM"). Nothing for a turn with no time. */
export function workedFor(t: Pick<Turn, "at" | "end">, last: number | null | undefined): string {
  if (!t.at) return "";
  const end = t.end || last || t.at;
  return `Worked for ${spell(end - t.at)} · ${endedAt(end)}`;
}

/** The latest turn over, short of height: on one line as the actor at work is -- its avatar small, "Done", how long the
 * turn took and when it ended (workedFor) -- in place of the actor done under it (Done). Otherwise not shown. */
export function Finished({ t }: { t: Turn }) {
  const { feed } = useChat();
  return (
    <div className="fl-working fl-finished">
      <MiniAvatar none={<span>✓</span>} />
      <div className="fl-times">{workedFor(t, feed.info.last)}</div>
      <div className="now" style={inkStyle(feed.info)}>
        Done
      </div>
    </div>
  );
}

/** Under the turn at work: the actor acting out its turn on its stage (@lighthouse/ui's stage), and what it does now. */
export function Status({ work, now }: { work: unknown; now: string }) {
  const { feed, host } = useChat();
  return (
    <div className="fl-status" aria-hidden="true">
      <AtWork info={feed.info} work={work as Work | null} mode={host.avatarMode()} />
      <span className="now" style={inkStyle(feed.info)}>
        {now}
      </span>
    </div>
  );
}

/** Under the latest turn, over: the actor done -- its check grown in, if the page saw the turn end -- and beside it how
 * long the turn took and when it ended (workedFor). The look's "Simple": as tall as the lines under the turn at work
 * were, the actor where it was beside them (`me`), so nothing moves as the turn ends. */
export function Done({ t }: { t: Turn }) {
  const { feed, host } = useChat();
  const me = host.avatarMode() === "simple";
  return (
    <div className={"fl-done" + (me ? " me" : "")} title={`Done · ${ago(feed.info.last)}`}>
      <AtRest info={feed.info} turn={t.row_id} />
      <span className="fl-times">{workedFor(t, feed.info.last)}</span>
    </div>
  );
}

const STOPPED_ANY: StoppedSays = { lead: "⎿", interrupted: "Interrupted", error: "Error" };

/** How a turn stopped short, as its harness says it there (files.py's `stopped`, in harness_kit's `stopped_says`):
 * interrupted (Esc), and what it asks then -- or the error it gave up on, or another reason it gives; red for an error or
 * a reason. Not the latest turn's error while the actor is stopped on it: its note says that in full. Null for a turn
 * that ended as turns do. */
export function stoppedLine(
  home: Harnesses | null,
  info: Actor,
  t: Pick<Turn, "stopped">,
  latest: boolean,
): { cls: string; lead: string; said: string } | null {
  const s = t.stopped;
  if (!s || (s.kind === "error" && latest && info.status === "error")) return null;
  const harness = info.harness || home?.harness_default;
  const says = (harness && home?.harness_info?.[harness]?.stopped) || STOPPED_ANY;
  const reason = s.kind !== "error" && s.reason ? (says.reasons || {})[s.reason] : undefined;
  const red = s.kind === "error" || !!reason;
  const said =
    s.kind === "error"
      ? s.text || (s.status && says.error_status ? says.error_status.replace("{status}", String(s.status)) : says.error)
      : reason || says.interrupted;
  return { cls: "fl-stopped" + (red ? " error" : ""), lead: says.lead, said };
}

export function StoppedLine({ t, latest }: { t: Pick<Turn, "n" | "text" | "stopped">; latest: boolean }) {
  const { feed } = useChat();
  // An explicit removal can arrive before the host replaces its copy of the actor.
  const missing = useChatData((s) => s.records.get(feed.key)?.actor === null);
  const line = stoppedLine(missing ? null : feed.home, feed.info, t, latest);
  if (!line) return null;
  return (
    <div className={line.cls} role="note">
      <span className="lead" aria-hidden="true">
        {line.lead}
      </span>
      <span>{line.said}</span>
    </div>
  );
}
