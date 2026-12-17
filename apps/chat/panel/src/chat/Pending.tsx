// What the user wrote that the turns do not hold yet, as the server's view has it (view.ts): what waits for the agent's
// next step, at the latest turn's end, faded and marked pending; and the turn a message opened that is not stored yet,
// drawn in the turn list the moment it is sent. If the session has not received it for a while, show the way to its
// terminal.
import { givenAsRow } from "@lighthouse/turns/heads";
import { useChat } from "./context";
import { Bubble } from "./Bubble";
import { RECEIVED, Reply } from "./Reply";
import { currentOf, turnsOf, waitsOf } from "./view";
import { activitySince, StoppedLine, Working } from "./Working";
import { NativeOnly, ToolsWaiting } from "./ToolsWait";
import { LiveReply } from "./LiveReply";
import type { ChatFeed, Opening, Reply as ReplyData, Sender } from "./types";

export interface Waiting {
  texts: string[];
  /** who each is from (another actor's message, a watch's news), by its place in `texts`; none: the user's own */
  senders: (Sender | null)[];
}

/** What waits for the agent's next step (view.ts's waitsOf): null for nothing. */
export function waiting(feed: ChatFeed): Waiting | null {
  const waits = waitsOf(feed);
  return waits.length ? { texts: waits.map((w) => w.text), senders: waits.map((w) => w.sender ?? null) } : null;
}

export function Pending({ w }: { w: Waiting }) {
  return (
    <div className="fl-pending">
      {w.texts.map((text, i) => (
        <Bubble key={i} text={text} sender={w.senders[i]} title="Waiting for the agent's next step" />
      ))}
      <span className="lbl">Pending</span>
    </div>
  );
}

/** The messages the actor's runtime took and never gave it (the view's `unsent`: its terminal ended first, Esc, the agent
 * stopped -- or the agent service stopped while it was being sent, and it may not have reached the agent), each and what
 * came of it (its `why`, a statement: "not sent: ...") -- said, so the user can send it again; until the user's next
 * message. None: nothing drawn. After them, where its run has none of Lighthouse's tools, that (ToolsWait.tsx's NativeOnly):
 * at the conversation's end, as these are. */
export function Unsent() {
  return (
    <>
      <NotSent />
      <NativeOnly />
    </>
  );
}

function NotSent() {
  const { feed } = useChat();
  const u = feed.view?.unsent ?? [];
  if (!u.length) return null;
  const whys = [...new Set(u.map((m) => m.why).filter(Boolean))];
  const said = whys.length ? whys.join("; ") : "not sent";
  const it = u.length > 1 ? "them" : "it";
  return (
    <div className="fl-pending fl-unsent">
      {u.map((m, i) => (
        <Bubble key={m.cid || i} text={m.text} sender={m.sender ?? null} title={m.why || "not sent"} />
      ))}
      <span className="lbl">
        {said.charAt(0).toUpperCase() + said.slice(1)}. Send {it} again if you still want {it}.
      </span>
    </div>
  );
}

/** The turn a message opened, not stored yet (view.ts's openingOf): its message in full, as the terminal shows it; the
 * actor at work under it, from when it was sent -- or, the session not having had it for long (`unseen`), that, and the
 * way to its terminal, which may be asking something first; or how it stopped, Esc stopping it before the harness
 * recorded anything of it (`stopped`); or, its terminal showing a menu as it starts (an update, a folder to trust: the
 * state "asking"), that it goes once that is answered, in the card below; what waits after it. Replaced by the stored
 * turn, which counts from the same moment. One a message not the user's opens after a turn (another actor's, a
 * coordinator agent's, an app's notice, a watch's news) is stored as a row of that turn, not a turn of its own
 * (@lighthouse/turns' givenAsRow): drawn as that row from the start -- not in a bubble first, a line once stored. */
export function OpenedTurn({ o, n, interrupting }: { o: Opening; n: number; interrupting: boolean }) {
  const { feed, host } = useChat();
  const now = interrupting ? "Interrupting…" : "Working…";
  const w = waiting(feed);
  const asks = !!o.unseen && !!feed.info.session?.terminal && feed.terminalView;
  const held = currentOf(feed)?.state === "asking";
  const row = givenAsRow(o.sender ?? undefined, turnsOf(feed).length > 0);
  return (
    <div className={"fl-turn opened" + (row ? " as-row" : "")} id={`fl-turn-${n}`}>
      {row ? (
        <Reply r={{ kind: RECEIVED, sender: o.sender, anew: true } as ReplyData} i={0} n={n} />
      ) : (
        <div className="fl-head">
          <Bubble
            text={o.text}
            sender={o.sender}
            head
            title={o.stopped ? "Stopped in the terminal before the agent received it" : "Sent to the agent"}
          />
        </div>
      )}
      {o.stopped ? (
        <StoppedLine t={{ n, text: o.text, stopped: o.stopped }} latest />
      ) : held ? (
        <div className="fl-pending">
          <span className="lbl">Not sent yet. Answer the question below first.</span>
        </div>
      ) : feed.view?.waiting_for ? (
        <ToolsWaiting />
      ) : o.unseen ? (
        <div className="fl-pending">
          <span className="lbl">
            Not received by the session yet
            {asks ? ". Its terminal may be asking something first. " : null}
            {asks ? (
              <button type="button" className="to-term" onClick={() => host.setChatView("terminal", feed.info.channel)}>
                Open the terminal
              </button>
            ) : null}
          </span>
        </div>
      ) : (
        <>
          {o.seen ? <LiveReply /> : null}
          <Working last={o.seen ? activitySince(feed.info.last, o.began) : null} at={o.began} now={now} />
        </>
      )}
      {w ? <Pending w={w} /> : null}
      <Unsent />
    </div>
  );
}
