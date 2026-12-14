// A turn: the user's message, at the right, and under it the agent's -- as the switches on top of the conversation have
// them (shown.ts): its messages, its thinking, its commands among them in the order they came (TurnFiles.tsx) -- its last
// message and persistent messages whole (a click folds one to its first line), the steps between them folded to a line
// each behind the turn's one +, at its end (a − folds them again), but the turn's latest few shown (laid.ts) -- the
// latest turn's eased as they change (Eased.tsx); once it no longer works, its latest call where nothing readable
// followed it (Reply.tsx's useLastCall: waiting on the user, or stopped on it);
// the lines under it while it runs (what it does, the call it runs, and its times), or how it stopped; what waits to
// reach the agent. At its message's right, while
// the pointer is on it, its files button: what its files hold, a click showing them in the panel at the left (a turn
// folded opened with them), again closing the panel alone. Before the latest, its replies are shown or folded as
// "Collapse all" or "Expand all" last said, else as the setting "Chat's earlier turns" has them -- a click on its message
// the other way. A message not the user's (another agent's, an app's notice, a watch's news) is a row among the latest
// turn's replies (Reply.tsx's RECEIVED), written as it ran or starting the agent working again -- the session's first
// message alone, with no turn before it, starting one: drawn as the user's, its message in a bubble with who it is from.
// The agent's persistent messages (laid.ts) are whole where they came, in its place of "its last message"; folded
// with their turn.
import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";
import { plural } from "@galaxia/ui/format";
import { appSenderOf, bashOutput, Bubble, envelopeOf } from "./Bubble";
import { useChat } from "./context";
import { Pending, Unsent, waiting } from "./Pending";
import { LATEST_SHOWN, laid } from "./laid";
import { isBare, readTurn, reservedHeight } from "./earlier";
import { keepTurn } from "./pull";
import { drawn, fromOther, LastCall, Reply, useLastCall } from "./Reply";
import { LiveReply } from "./LiveReply";
import { Eased } from "./Eased";
import { cmdKind, msgKind, senderShown, useShown } from "./shown";
import { foldsOf } from "./store";
import {
  CommandStep,
  ExplorationSteps,
  explorationOf,
  commandOf,
  FilesButton,
  filesOfTurn,
  ProgramStep,
  stepsOf,
  useFileList,
  useTurnFiles,
  type Step,
} from "./TurnFiles";
import type { CallRun, Command, Reply as ReplyData, Stopped, Turn as TurnData } from "./types";
import { isOutline, pickedOf, turnsOf } from "./view";
import { useCallNow } from "./hold";
import { Todos } from "./Todos";
import { useChatStyle } from "./style";
import { activitySince, Finished, StoppedLine, Working } from "./Working";

/** Where a turn is in the conversation, as the turn list reads it for each. */
export interface TurnPlace {
  /** the latest turn, at work, and nothing opened after it */
  live: boolean;
  /** the latest turn, over, and the actor idle, finished or closed */
  done: boolean;
  /** the turns before this one fold, as the setting "Messages only" has them */
  folds: number;
  /** how many times `folds` moved on under the reader (the latest turn ended, another came): a turn then due to fold
   * is left whole while in sight */
  moved: number;
  /** the session has opened turns since that ag has not stored: drawn after the turns */
  opened: boolean;
  /** when the turn at work began: when its message was sent (the view's `began`) */
  began: number | undefined;
  /** what the line under it says the actor does now */
  now: string;
  /** the call the line under it says it runs (hold.ts: kept a while once said, run since or not) */
  call: CallRun | null;
  /** its place among the turn's calls (-1: none) */
  callAt: number;
  /** its calls failing, retried: since when (the view's) */
  failing: { at: number } | null;
  /** how it stopped short: its own, or -- the latest -- as the view has it before the harness's record says */
  stopped: Stopped | null;
}

export function Turn({ t, place }: { t: TurnData; place: TurnPlace }) {
  const { feed, folds, host } = useChat();
  const groupTools = useChatStyle((s) => s.style.tools === "grouped");
  const shown = useShown((s) => s.on),
    hiddenCmds = useShown((s) => s.hiddenCmds),
    hiddenMsgs = useShown((s) => s.hiddenMsgs);
  // a message from another agent, or an app's or a watch's notice: left out while its switch is off
  const given = (s: TurnData["sender"]) => {
    const k = senderShown(s);
    return k === null || shown[k];
  };
  const turns = turnsOf(feed),
    last = turns.length - 1,
    latest = t.n === last;
  const { live, done } = place;
  const on = t.n === pickedOf(feed, turns);
  const info = feed.info;
  // its messages and its thinking, by their place in the turn (their ids keep it); those the switches show -- a
  // subagent's report, another session's message and a subagent started, with other agents'
  // (step 30) an app's note as it worked, or a message not the user's given as it ran (another agent's, a notice): by
  // its sender's switch; an app's its kind says the app draws in place, none
  const inline = (r: ReplyData) =>
    fromOther(r) && r.sender?.from === "app" && host.appMessage(appSenderOf(envelopeOf(r.sender)!)).shape === "inline";
  const all: [ReplyData, number][] = (t.replies || [])
    .map((r, i): [ReplyData, number] => [r, i])
    .filter(([r]) => drawn(r) && !inline(r));
  const said = all.filter(([r]) =>
    fromOther(r)
      ? given(r.sender)
      : r.kind === "thinking"
        ? shown.thoughts
        : r.kind === "text"
          ? shown.messages && !hiddenMsgs.has(msgKind(r)) // (its type's: persistent, a progress update, untyped)
          : shown.agents,
  );
  // before the latest, its replies shown or folded -- as "Collapse all" or "Expand all" last said; else folded at first
  // under "Messages only" those before `folds`, shown under "Whole" -- the chevron at its message the other way, kept so
  // as the turns move on (flips), until it puts it back
  const earlier = !latest,
    atFirst = !earlier || (folds.all ? folds.all === "expanded" : t.n >= place.folds || feed.earlierTurns === "whole");
  // a turn a message not the user's started -- the session's first, with none of the user's before it (@galaxia/turns'
  // givenAsRow): another actor's or a coordinator agent's, an app's notice (a Settings Diagnose brief), a watch's news
  // (an app carrying the user's own words aside: theirs) -- as a turn of the user's: its message in a bubble as the
  // user's is, who it is from beside it (Bubble.tsx's OtherWords), its files button, folded as the user's, a click on
  // it showing or folding it
  const env = envelopeOf(t.sender),
    other = !!env && !(env.from === "app" && host.appMessage(appSenderOf(env)).shape === "yours");
  // due to fold as the turns moved on (the setting's "Messages only": a later turn answered) while the reader has it in
  // sight: left whole there, and folded the first time it is out of the conversation's box -- never under their eyes
  const auto = earlier && !folds.all && feed.earlierTurns !== "whole";
  const [was, setWas] = useState({ folds: place.folds, moved: place.moved });
  const [lingers, setLingers] = useState(false);
  if (was.folds !== place.folds || was.moved !== place.moved) {
    setWas({ folds: place.folds, moved: place.moved });
    if (auto && was.moved !== place.moved && t.n >= was.folds && t.n < place.folds) setLingers(true);
  }
  const lingering = lingers && auto && !atFirst && !folds.flips.has(t.n);
  if (lingers && !lingering) setLingers(false); // (shown or folded otherwise since: not left for later)
  const box = useRef<HTMLDivElement>(null);
  const foldedAbove = useRef<number | null>(null); // its bottom edge as it folded above the box: kept there
  useLayoutEffect(() => {
    if (!lingering) return;
    const el = box.current,
      talk = el?.closest<HTMLElement>(".fl-talk");
    const fold = () => {
      if (el && talk && el.getBoundingClientRect().bottom <= talk.getBoundingClientRect().top)
        foldedAbove.current = el.getBoundingClientRect().bottom;
      setLingers(false);
    };
    const out = () => {
      if (!el || !talk) return true;
      const r = el.getBoundingClientRect(),
        k = talk.getBoundingClientRect();
      return r.bottom <= k.top || r.top >= k.bottom;
    };
    if (typeof IntersectionObserver === "undefined" || out()) return fold(); // (out of sight already: folded at once)
    const seen = new IntersectionObserver((es) => es.some((e) => !e.isIntersecting) && fold(), { root: talk });
    seen.observe(el!);
    return () => seen.disconnect();
  }, [lingering]);
  useLayoutEffect(() => {
    const was = foldedAbove.current,
      el = box.current,
      talk = el?.closest<HTMLElement>(".fl-talk");
    if (was === null || lingering) return;
    foldedAbove.current = null;
    const moved = el && talk ? el.getBoundingClientRect().bottom - was : 0;
    if (talk && Math.abs(moved) >= 1) talk.scrollTop += moved; // (where the browser did not keep the reader's place)
  }, [lingering]);
  const whole = folds.flips.has(t.n) ? folds.flips.get(t.n)! : atFirst || lingering;
  // held by its message alone (a first read's earlier turns, step 36): read whole once it is shown so
  const held = isBare(t);
  // read again after a new revision: held at the height it was drawn at, "Loading" in it, until it comes (earlier.ts)
  const reserve = reservedHeight(feed.key, t.n);
  useEffect(() => {
    if (whole && held) void readTurn(feed.key, t.n);
  }, [whole, held, feed.key, t.n, feed.view?.history_revision]);
  // its files shown in the panel at the left (ChatMain.tsx draws it); its commands, fetched once shown among its replies
  const filesOn = folds.filesAt === t.n;
  const cmdsOn = shown.commands && whole && (t.calls || 0) > 0;
  const [near, setNear] = useState(false);
  const got = useTurnFiles(feed, t.n, cmdsOn || near || filesOn);
  const d = got.d && got.d.turn === t.n ? got.d : null; // (the latest's, until fetched again for a turn come since)
  const cmds = shown.commands ? (cmdsOn && d ? d.commands : []) : null;
  // Hold the initial layout until its commands arrive. Once replies have been drawn, keep them on screen through
  // subsequent fetches, including when the first command appears in a streaming turn.
  const cmdsDue = cmdsOn && !d && !got.failed;
  const canDrawSteps = whole && !held && !cmdsDue;
  const [stepsDrawn, setStepsDrawn] = useState(canDrawSteps);
  if (canDrawSteps && !stepsDrawn) setStepsDrawn(true);
  const holdSteps = cmdsDue && !stepsDrawn;
  const call = useLastCall(t, live);
  const cmdShown = (c: Pick<Command, "call" | "loaded">) => !hiddenCmds.has(cmdKind(c));
  const calls = t.calls || 0;
  // the call it runs while it works, said on the lines under it ("Running:" and the call, where they say it is at work)
  // -- not a row of its own above them, taken away and drawn again as it thinks and calls again, the conversation moved
  // by it each time; nor among its commands as well where they show: its row comes in there once it has run
  // -- kept said a while once said (hold.ts), "Ran:" or "Failed:" there if it has run meanwhile
  const saying = useCallNow(place.call, t.last);
  const doing = live ? saying : null;
  // its row out of the commands while the lines say it
  const notDoing = (x: Step) => !(doing && "c" in x && x.ci === place.callAt);
  // The live call already in the stream has a place among the commands before the files request returns it.
  const behind = call && cmdShown(call) && cmds && cmds.length < calls ? commandOf(call) : null;
  // its steps in order, laid out (laid.ts): its persistent messages whole where they came (it gave none: its last
  // message), the steps before each folded behind a + of their own -- but, at the turn's end, the latest few
  const steps = (
    !behind
      ? stepsOf(said, cmds, cmdShown)
      : cmds!.length === calls - 1
        ? stepsOf(said, [...cmds!, behind], cmdShown) // (its messages each where it came)
        : [...stepsOf(said, cmds, cmdShown), { c: behind, ci: calls - 1 }]
  ) // (calls made at once: the latest after them)
    .filter(notDoing);
  const lay = laid(steps);
  const allShown = folds.opened.has(t.n) !== (folds.all === "expanded");
  // (step 36's (B)) a step the view sent outlined (its words not read: view.ts's `unfold`) that is to be drawn -- its
  // fold opened, "Expand all", a link into it, a switch showing more: the turn read whole, "Loading…" in its place
  const shownOf = (run: Step[], shown: number) => run.slice(allShown ? 0 : hiddenOf(run.length, shown));
  const outlineShown =
    whole &&
    !held &&
    !holdSteps &&
    [...lay.runs.map((run) => shownOf(run.minor, run.shown)), shownOf(lay.after, LATEST_SHOWN)].some((run) =>
      run.some((x) => "r" in x && isOutline(x.r)),
    );
  useEffect(() => {
    if (outlineShown) void readTurn(feed.key, t.n);
  }, [outlineShown, feed.key, t.n, feed.view?.history_revision]);
  // its latest call under its messages once it no longer works: waiting on the user (a question, a plan) or stopped on it
  // (while it works, the lines under it say the call it runs: `doing`)
  const lastCall = !live && call && cmdShown(call) && (!shown.commands || !calls || holdSteps) ? call : null;
  // its message -- the user's, another agent's, a notice -- always drawn, whatever the switches: the message the turn
  // began with (the switches leave out messages not the user's among its rows alone)
  const more = (t.more || []).filter((m) => given(m.sender));
  const from = live ? (place.began ?? null) : null; // when it began: its message sent
  // its files button, at its message's right while the pointer is on it (or its files show): their summary -- fetched
  // the first time the pointer comes -- and a click showing them in the panel at the left, the turn opened with them
  // if it is folded; again, the panel closed alone
  const list = useFileList(feed, t.n, near || filesOn, d).files;
  // a click on its message, before the latest: the turn shown whole, or folded to its message -- kept so, until the setting
  // or "Collapse all"/"Expand all" puts every turn back
  const flip = () =>
    keepTurn(feed.key, t.n, () =>
      lingering ? setLingers(false) : foldsOf(feed.key).getState().flip(t.n, whole, atFirst),
    );
  const openFiles = () =>
    keepTurn(feed.key, t.n, () => {
      const st = foldsOf(feed.key).getState();
      if (filesOn) return st.showFiles(t.n, false);
      st.showFiles(t.n, true);
      if (!whole) st.flip(t.n, whole, atFirst);
    });
  // what waits to reach the agent: at the latest turn's end, unless the session opened a turn since (drawn there)
  const waits = latest && !place.opened ? waiting(feed) : null;
  const step = (x: Step) =>
    "c" in x ? (
      <CommandStep
        key={`c${x.ci}`}
        c={x.c}
        ci={x.ci}
        n={t.n}
        running={feed.running && latest}
        which={filesOfTurn(feed, t.n)}
      />
    ) : "g" in x ? (
      <ProgramStep
        key={`p${x.first}`}
        g={x.g}
        first={x.first}
        head={x.head}
        cs={x.cs}
        n={t.n}
        running={feed.running && latest}
        which={filesOfTurn(feed, t.n)}
      />
    ) : (
      <Reply key={`r${x.i}`} r={x.r} i={x.i} n={t.n} />
    );
  // a message shown whole; the steps before it, each folded to a line -- behind a + of their own, drawn where they came:
  // before the message they led to, counting those steps alone, so a turn with several messages shown whole reads
  // "+X other messages, m1, +Y other messages, m2, ..."; at the turn's end the latest few stay shown outside its +
  // (the latest `shown` of its last run). One click opens every + of the turn (a − folds them again, each button
  // where its + was)
  const whole1 = (x: Step) => ("r" in x ? <Reply key={`m${x.i}`} r={x.r} i={x.i} n={t.n} main /> : step(x));
  const runs = [
    ...lay.runs.map((run) => ({ steps: run.minor, shown: run.shown })),
    { steps: lay.after, shown: LATEST_SHOWN },
  ];
  const minor = (k: number) => {
    const { steps: run, shown } = runs[k];
    if (!run.length) return null;
    // the steps this run folds (a program's row counted as its calls: the commands it ran)
    const folded = run.slice(0, hiddenOf(run.length, shown)),
      extraCmds = folded.reduce((n, x) => n + ("c" in x ? 1 : "g" in x ? x.cs.length : 0), 0),
      extraSaid = folded.filter((x) => "r" in x).length;
    const extraWords =
      extraCmds && extraSaid
        ? `${plural(extraSaid, "other message")} and ${plural(extraCmds, "command")}`
        : extraCmds
          ? plural(extraCmds, "other command")
          : plural(extraSaid, "other message");
    return (
      <div className="fl-minor">
        {folded.length ? (
          <button
            type="button"
            className="fl-more"
            aria-expanded={allShown ? "true" : "false"}
            title={`${allShown ? "Hide" : "Show"} ${extraWords}`}
            onClick={() => foldsOf(feed.key).getState().toggleOpened(t.n)}
          >
            <span className="sg" aria-hidden="true">
              {allShown ? "−" : "+"}
            </span>
            {extraWords}
          </button>
        ) : null}
        {drawnSteps(allShown ? run : run.slice(folded.length))}
      </div>
    );
  };
  // the steps drawn, those sent outlined (not read yet: read once drawn, above) one line saying so in their place
  const drawnSteps = (xs: Step[]) =>
    xs.flatMap((x, k) => {
      if (groupTools && explorationOf(x)) {
        if (explorationOf(xs[k - 1])) return [];
        let end = k + 1;
        while (explorationOf(xs[end])) end++;
        if (end > k + 1) return [<ExplorationSteps key={`explore${x.ci}`} steps={xs.slice(k, end)} draw={step} />];
      }
      return !("r" in x && isOutline(x.r))
        ? [step(x)]
        : k && "r" in xs[k - 1] && isOutline((xs[k - 1] as { r: ReplyData }).r)
          ? []
          : [
              <div key={`o${k}`} className="fl-reply fl-loading fl-reading">
                Loading this turn…
              </div>,
            ];
    });
  return (
    <div
      className={
        "fl-turn" +
        (on ? " on" : "") +
        (whole ? "" : " folded") +
        (whole && earlier && (!atFirst || folds.all === "expanded") ? " shown" : "")
      }
      id={`fl-turn-${t.n}`}
      ref={box}
      data-files={filesOn ? "" : undefined}
      style={whole && held && reserve ? { minHeight: reserve } : undefined}
    >
      <div
        className={"fl-head" + (other ? " by-other" : "")}
        onPointerEnter={() => setNear(true)}
        onFocus={() => setNear(true)}
      >
        <Bubble
          text={t.text}
          kind={t.kind}
          sender={t.sender}
          head
          title={!earlier ? "" : whole ? "Fold this turn to its message" : "Show this turn"}
          button={earlier}
          expanded={whole}
          onClick={earlier ? flip : undefined}
          wrap={bashOutput(t)}
        />
        <span className="fl-btns">
          <FilesButton list={d ? list : null} on={filesOn} open={openFiles} />
        </span>
      </div>
      {more.map((m, i) => (
        <Bubble key={i} text={m.text} kind={m.kind} sender={m.sender} title="Sent while the agent was working" />
      ))}
      {!whole ? null : held ? (
        // held by its message alone (step 36: a first read's earlier turns): read once opened, how far said meanwhile
        <>
          <div className="fl-minor fl-loading fl-reading">{readingWords(feed.view?.reading, t.n)}</div>
          {live ? <LiveReply turn={t} /> : null}
        </>
      ) : (
        <>
          <Eased on={latest}>
            {holdSteps ? (
              <div className="fl-minor fl-loading">Loading commands…</div>
            ) : (
              <>
                {lay.runs.map((run, k) => (
                  <Fragment key={`run${k}`}>
                    {minor(k)}
                    {run.main ? whole1(run.main) : null}
                  </Fragment>
                ))}
                {minor(runs.length - 1)}
              </>
            )}
            {lastCall ? (
              <div className="fl-minor">
                <LastCall t={t} c={lastCall} live={live} />
              </div>
            ) : null}
            {live ? <LiveReply turn={t} /> : null}
          </Eased>
          {live ? (
            <Working
              last={place.failing ? place.failing.at : activitySince(info.last, from)}
              at={from}
              now={place.now}
              doing={doing?.c ?? null}
              known={doing?.known ?? true}
              call={call}
              retrying={!!place.failing}
            />
          ) : (
            <StoppedLine
              t={place.stopped === (t.stopped ?? null) ? t : { ...t, stopped: place.stopped }}
              latest={latest}
            />
          )}
          {latest ? <Todos since={t.at} live={live} /> : null}
          {done ? <Finished t={t} /> : null}
          {waits ? <Pending w={waits} /> : null}
          {latest ? <Unsent /> : null}
        </>
      )}
    </div>
  );
}

/** How many of a run of `n` steps fold behind its + (or under its −): all but the latest `shown`, unless they are all
 * but one -- not a + for one step alone where some are shown. */
export const hiddenOf = (n: number, shown: number): number => (shown && n <= shown + 1 ? 0 : Math.max(0, n - shown));

/** What an opened turn held by its message alone says while it is read (step 36): how far the read has come, where it
 * reads more than a few turns (the backend's `reading`, of the turns from the one asked for on). */
export function readingWords(r: { from: number; done: number; total: number } | null | undefined, n: number): string {
  if (!r || r.from > n || r.total <= 8) return "Loading this turn…";
  return `Loading this turn… ${plural(r.total, "turn")} to read, ${r.done} read`;
}
