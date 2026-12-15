// A user's message in a chat bubble, as the server gives it -- the user's words as their harness's rules read them (a
// command run with `!` as "! ls", a /name as "/greet Bob", a message sent mid-turn unwrapped): a command (its `kind`
// "user_command") in the terminal's type, as is one typed in this page's box ("!ls"), which the harness runs as one. A
// `!` command's bubble is a bash bubble: its `!` in bash mode's colour, and under it, once run, what it printed.
//
// A message not the user's -- who it is from, as the view says it (`sender`: the agent layer's record of its delivery;
// one of before, read from its envelope there) -- drawn as an agent's thought is, never as the user's band (ActorMessage):
// one between the actors of a gatherer folded to a thought's row, its writer's avatar its mark (FaceDot: the sender's,
// or the actor shown's for one it sent), "Actor message:" and its first line; opened, from whom
// to whom, then its words in markdown (never running a page's html: Markdown's own reply alone does). A notice -- (1.10)
// an app's own message (the executor's note of a command's end; notice.ts, by the kind its manifest declares) or a
// watch's news -- the same row, the notices' square its dot, "Notice:" and its line; opened, from whom to whom, then the
// words the agent was given as they were, plain; a prompt the agent scheduled for itself, as it fired (its harness sends
// it as the user's: ScheduledNotice), the same. A message an app wrote with its own block (a Browser's), as the app
// draws it (the host's appWords). Any of these is a row of the latest turn, whether written as it ran or not; the
// session's first message alone, with no turn before it, starts a turn (`head`): drawn as the user's own message is
// instead, in its bubble, bordered, who it is from beside it (OtherWords).
import type { MouseEvent, ReactNode } from "react";
import { hlLines, outputHtml } from "@galaxia/ui/highlight";
import { firstLine } from "@galaxia/ui/format";
import { Markdown } from "@galaxia/ui/Markdown";
import { bareAvatar } from "@galaxia/ui/stage/model";
import { useChat } from "./context";
import { Html } from "./Hosted";
import type { Actor, ChatFeed, TurnsHost, Envelope, Sender, SentMessage, Turn } from "./types";

export const isBash = (text: string | null | undefined): boolean => !!text && /^\s*!/.test(text);

/** Who a message is from, as the view says it (its `sender`), as its bubble draws it; null: the user's own. */
export const envelopeOf = (sender: Sender | null | undefined): Envelope | null =>
  sender ? ({ ...sender, from: sender.from as Envelope["from"] } as Envelope) : null;

/** A bubble's classes after "fl-user": a bash bubble's, or a message not the user's (drawn as an agent's thought is): one
 * between actors, a watch's news or an app's notice, each its own besides. */
export function bubbleClass(text: string, env: Envelope | null): string {
  if (isBash(text)) return " bash";
  return !env
    ? ""
    : " crew msg" +
        (env.from === "update" ? " update" : env.from === "app" || env.from === "schedule" ? " notice" : "");
}

/** A line's mark, where its dot goes: the avatar of the actor who wrote it (`src`, the home's picture of it), the size of
 * a line -- the agent's own messages (Reply.tsx), another actor's or a coordinator's to it, its own to another; else, for
 * one with no picture, its dot (`dot`). */
export function FaceDot({ src, dot = "●" }: { src: string | null; dot?: string }) {
  return src ? (
    <span className="dot face">
      <img src={src} alt="" />
    </span>
  ) : (
    <span className="dot">{dot}</span>
  );
}

/** An actor's picture as a line's mark shows it (FaceDot): the home's, bare (a coordinator's in its hexagon); null with
 * none. */
export const faceOf = (a: Actor | ChatFeed["info"] | null | undefined): string | null =>
  bareAvatar(a as Parameters<typeof bareAvatar>[0]);

/** A message's first line as its folded row shows it, less markdown's marks (Reply.tsx's). */
const firstOf = (text: string) => firstLine(String(text || "").replace(/`|\*\*|^#{1,6}\s+/gm, ""), 200);

/** A message between actors, drawn as an agent's message or thought is (Reply.tsx's): its dot marked, "Actor message:"
 * and its first line; opened, who it was from and to, then its words in markdown (no page of html run: an agent's own
 * reply alone runs them). A notice (`notice`: an app's, a watch's) the same: its dot the notices' square, "Notice:" and
 * its line (`first`); opened, who it was from and to -- and where its kind's link goes (`open`) -- then the words the
 * agent was given, plain (an app's never drawn as markup). */
export function ActorMessage({
  text,
  from,
  to,
  title,
  notice = false,
  first,
  open = null,
  id,
  face = null,
}: {
  text: string;
  from: string;
  to: string;
  title?: string;
  notice?: boolean;
  first?: string;
  open?: string | null;
  id?: string;
  /** the avatar of the actor who wrote it (faceOf), its mark; a notice's the notices' square */
  face?: string | null;
}) {
  return (
    <details className={"fl-reply actor-msg" + (notice ? " notice" : "")} id={id}>
      <summary
        title={title || (notice ? "Show or fold what the agent was told" : "Show or fold the message between agents")}
      >
        {notice ? <span className="dot">■</span> : <FaceDot src={face} />}
        <span className="lbl">{notice ? "Notice:" : "Agent message:"}</span>
        <span className="first">{first ?? firstOf(text)}</span>
      </summary>
      <div className="msg-route">
        From <b>{from}</b> to <b>{to}</b>
        {open ? (
          <>
            {" · "}
            <a href={open}>{`open in ${from}`}</a>
          </>
        ) : null}
      </div>
      {notice ? <div className="said">{text}</div> : <Markdown text={text} />}
    </details>
  );
}

/** The actor shown, as a message to it names it. */
const meOf = (feed: ChatFeed) => feed.info?.name?.text || "this agent";

/** A command, coloured as the shell reads it (the old page's shellSpan). */
const ShellSpan = ({ text }: { text: string }) => (
  <span className="sh-t" dangerouslySetInnerHTML={{ __html: hlLines(text, "shell").join("\n") }} />
);

/** A message's words, in its bubble -- one from another actor (`env`), by who it is from; (1.11) the user's own words
 * an app carries (`yours`), as theirs. */
export function UserWords({
  text,
  kind,
  env,
  yours = null,
}: {
  text: string;
  kind?: string;
  env?: Envelope | null;
  yours?: Envelope | null;
}) {
  const { host } = useChat();
  if (yours) return <YoursWords env={yours} />;
  if (isBash(text))
    return (
      <span className="tx bang">
        <span className="bash-mark" aria-hidden="true">
          !
        </span>{" "}
        <ShellSpan text={String(text).trim().replace(/^!\s*/, "")} />
      </span>
    );
  if (env)
    return env.from === "app" ? (
      <AppNotice env={env} />
    ) : env.from === "update" ? (
      <WatchNews env={env} />
    ) : env.from === "schedule" ? (
      <ScheduledNotice env={env} />
    ) : (
      <Received env={env} />
    );
  const app = host.appWords(text);
  if (app) return <Html node={app} />;
  return <span className={"tx" + (kind === "user_command" ? " bang" : "")}>{text}</span>;
}

const COORDINATOR_NAME = "Coordinator agent";
const isCoordinator = (a: Actor) => a.role === "coordinator";

/** The actor a message names: the one whose id starts with `id` -- of the group shown, or, a coordinator agent's, of any
 * (one above groups is in a group of its own) -- or, a coordinator agent's from before they named theirs, its group's. */
function crewActor(feed: ChatFeed, host: TurnsHost, coordinator: boolean, id: string | null): Actor | null {
  const agents = host.actors(feed.gatherer);
  const named = (a: Actor) =>
    !!id &&
    (a.channel.startsWith(id) ||
      (a.session?.started_as ?? (a as { started_as?: string | null }).started_as ?? "").startsWith(id));
  if (coordinator) {
    const every = host.actors(null);
    return (
      (id ? every.find((a) => isCoordinator(a) && named(a)) : null) ??
      agents.find((a) => isCoordinator(a) && !a.over) ??
      null
    );
  }
  return agents.find(named) ?? null;
}
/** An actor's id as a label shows it: its first characters (messages name ids whole, for the actors to answer by). */
const crewId = (id: string | null | undefined) => String(id || "").slice(0, 8);
/** a coordinator agent's name, after the node its message says it is over (data.py's): "Figures coordinator" (a
 * folder's own name), "Everything coordinator"; one from before nodes, "Coordinator agent" */
const crewOverName = (over: string | null | undefined) =>
  !over ? COORDINATOR_NAME : `${over === "everything" ? "Everything" : over.split("/").pop()} coordinator`;
const crewName = (coordinator: boolean, a: Actor | null, env: Envelope) =>
  coordinator ? a?.name?.text || crewOverName(env.over) : a?.name?.text || env.name || `Agent ${crewId(env.id)}`;

/** A message another actor or a coordinator agent sent the actor shown: an actor message, from its sender to it. */
function Received({ env, id }: { env: Envelope; id?: string }) {
  const { feed, host } = useChat();
  const coordinator = env.from === "coordinator",
    a = crewActor(feed, host, coordinator, env.id);
  return <ActorMessage text={env.text} from={crewName(coordinator, a, env)} to={meOf(feed)} face={faceOf(a)} id={id} />;
}

/** Whether a message is another actor's or a coordinator agent's (not an app's notice, a watch's news or the user's). */
export const byAgent = (env: Envelope | null): boolean => !!env && (env.from === "actor" || env.from === "coordinator");

/** (step 30) Another actor's or a coordinator agent's message, or a watch's news, given to the agent as the turn ran or
 * starting it working again after it (@galaxia/turns' heads.ts `givenAsRow`): its row among the latest turn's, where it
 * came. (An app's: Reply.tsx's AppNote.) */
export function MessageRow({ env, id }: { env: Envelope; id: string }) {
  return env.from === "update" ? (
    <WatchNews env={env} id={id} />
  ) : env.from === "schedule" ? (
    <ScheduledNotice env={env} id={id} />
  ) : (
    <Received env={env} id={id} />
  );
}

/** A message not the user's at the head of the turn it started -- the session's first, with none of the user's before
 * it (@galaxia/turns' givenAsRow): another actor's or a coordinator agent's, an app's notice, a watch's news: drawn as
 * the user's own message is, in its bubble, bordered -- who it is from at its left (an agent's avatar, FaceDot; an app's
 * mark, else the notices' square) and named over its words (an app's kind's line, or a watch's "X is done · how", after
 * the name), its words as the agent was given them, plain. */
function OtherWords({ env }: { env: Envelope }) {
  const { feed, host } = useChat();
  if (byAgent(env)) {
    const coordinator = env.from === "coordinator",
      a = crewActor(feed, host, coordinator, env.id);
    return <Said mark={<FaceDot src={faceOf(a)} />} from={crewName(coordinator, a, env)} words={env.text} />;
  }
  const square = <span className="dot">■</span>;
  if (env.from === "update") {
    const done = `${crewName(false, crewActor(feed, host, false, env.id), env)} is done`;
    const from = env.watch ? `Lighthouse (watch ${env.watch})` : "Lighthouse";
    return <Said mark={square} from={from} line={`${done} · ${env.how}`} words={env.text} />;
  }
  if (env.from === "schedule") return <Said mark={square} from={SCHEDULED} words={env.text} />;
  const m = host.appMessage(appSenderOf(env));
  const mark = m.mark ? (
    <span className="dot face app">
      <img src={m.mark} alt="" draggable={false} />
    </span>
  ) : (
    square
  );
  // its kind's line, unless it only repeats its words (a kind it does not declare: their first line)
  const line = m.line && !String(env.text || "").includes(m.line) ? m.line : null;
  return <Said mark={mark} from={m.label} line={line} open={m.open} words={env.text} />;
}

/** OtherWords' parts: its mark, who it is from (and its line; linked where its kind opens one), its words. */
function Said({
  mark,
  from,
  line,
  open = null,
  words,
}: {
  mark: ReactNode;
  from: string;
  line?: string | null;
  open?: string | null;
  words: string;
}) {
  const name = line ? `${from} · ${line}` : from;
  return (
    <>
      {mark}
      <span className="tx other-said">
        <span className="other-from">{open ? <a href={open}>{name}</a> : name}</span>
        {words ? <span className="other-words">{words}</span> : null}
      </span>
    </>
  );
}

/** A watch's news, as a notice: which actor is done, and how; opened, from the watch to the actor shown, what it was asked
 * and said. */
function WatchNews({ env, id }: { env: Envelope; id?: string }) {
  const { feed, host } = useChat();
  const done = `${crewName(false, crewActor(feed, host, false, env.id), env)} is done`;
  return (
    <ActorMessage
      id={id}
      notice
      text={[`${done}: ${env.how}.`, env.text].filter(Boolean).join("\n\n")}
      first={`${done} · ${env.how}`}
      from={env.watch ? `Lighthouse (watch ${env.watch})` : "Lighthouse"}
      to={meOf(feed)}
    />
  );
}

/** Who a prompt the agent scheduled for itself (its ScheduleWakeup, CronCreate, a /loop's) is said to be from: no one. */
const SCHEDULED = "Scheduled wakeup";

/** A prompt the agent scheduled for itself, given to it as it fired -- its harness sends it as the user's words, but the
 * user never wrote it (model/sender.py's SCHEDULE): a notice, "Scheduled wakeup" and its first line; opened, from its
 * schedule to the actor shown, the prompt as the agent was given it. */
function ScheduledNotice({ env, id }: { env: Envelope; id?: string }) {
  const { feed } = useChat();
  return (
    <ActorMessage
      id={id}
      notice
      text={env.text}
      first={`${SCHEDULED} · ${firstOf(env.text)}`}
      from={SCHEDULED}
      to={meOf(feed)}
      title="Show or fold the prompt the agent scheduled for itself"
    />
  );
}

/** (1.10) An app's own message (the executor's note of a command's end): a notice -- its kind's line (filled as text:
 * React writes it so, never as markup); opened, from the app to the actor shown, with its kind's link, and the words the
 * agent was given. At a turn's head, or (step 30) given as a note as the agent worked (Reply.tsx's AppNote: `id`). */
export function AppNotice({ env, id }: { env: Envelope; id?: string }) {
  const { feed, host } = useChat();
  const m = host.appMessage(appSenderOf(env));
  return <ActorMessage notice text={env.text} first={m.line} from={m.label} to={meOf(feed)} open={m.open} id={id} />;
}

/** An app's message as notice.ts reads it: who it is from, as the view says it. */
export const appSenderOf = (env: Envelope) => ({
  id: env.id,
  name: env.name,
  kind: env.kind ?? null,
  fields: env.fields ?? null,
  by_user: env.by_user === true,
  text: env.text,
});

/** (1.11) A note an app gave the agent as it worked carrying the user's own words (Reply.tsx's AppNote): the user's own
 * bubble, as a message of theirs is drawn -- never a thought's or a notice's row. */
export function YoursBubble({ env, id }: { env: Envelope; id: string }) {
  return (
    <div className="fl-user" id={id}>
      <YoursWords env={env} />
    </div>
  );
}

/** (1.11) The user's own words an app carried (a kind of its [[messages]] of shape "yours"): drawn as the user's -- the
 * app's mark and label, its kind's source line (filled as text), linked where its kind opens one -- then the words,
 * as a message the app wrote was drawn by its [asked] (the page shim's appWords). */
function YoursWords({ env }: { env: Envelope }) {
  const { host } = useChat();
  const m = host.appMessage(appSenderOf(env));
  const from = `From ${m.label}${m.line ? ` · ${m.line}` : ""}`;
  return (
    <span className="tx app-said">
      <span className="app-from">
        {m.mark ? <img src={m.mark} alt="" draggable={false} /> : null}
        {m.open ? <a href={m.open}>{from}</a> : from}
      </span>
      <span className="app-words">{m.words}</span>
    </span>
  );
}

export interface BubbleProps {
  text: string;
  kind?: string;
  /** who it is from, another actor's message or a watch's news (the view's `sender`); none: the user's own */
  sender?: Sender | null;
  /** written while the turn worked, and given to the agent in it: stacked on the turn's message */
  joined?: boolean;
  title: string;
  /** a turn's head: a message not the user's drawn as the user's is (OtherWords), not as a row */
  head?: boolean;
  /** a button (a turn's message before the latest: a click shows or folds its replies), its state; else a div */
  button?: boolean;
  expanded?: boolean;
  onClick?: (ev: MouseEvent) => void;
  /** after the words: the turn's count and chevron */
  end?: ReactNode;
  /** the bubble put in what goes round it: a bash bubble's output */
  wrap?: (bubble: ReactNode) => ReactNode;
}

/** A click on a message, unless it was on what it holds to click of its own (a link, a code block's buttons, a row's
 * summary) or ended a selection of its words: a turn's message before the latest is no button (a button holds no link,
 * nor lets its words be selected), but a box that takes clicks and keys as one. */
const ownClick = (onClick?: (ev: MouseEvent) => void) =>
  onClick &&
  ((ev: MouseEvent) => {
    if (ev.target instanceof Element && ev.target.closest("a, button, pre, summary, input, textarea")) return;
    if (String(window.getSelection?.() ?? "")) return;
    onClick(ev);
  });

/** A message in its bubble; one not the user's, its row (ActorMessage): a box, its summary to click -- but, at a turn's
 * head (`head`), in a bubble as the user's is (OtherWords). A button (`button`): a box taking clicks
 * and keys as one, its words still for selecting -- a click that ends a selection, or on a link of its own, not one. */
export function Bubble({
  text,
  kind,
  sender,
  joined = false,
  title,
  head = false,
  button = false,
  expanded,
  onClick,
  end,
  wrap,
}: BubbleProps) {
  const { host } = useChat();
  const sent = envelopeOf(sender);
  // (1.11) an app's message carrying the user's own words: the user's, drawn as theirs -- its source above them
  const yours = sent?.from === "app" && host.appMessage(appSenderOf(sent)).shape === "yours" ? sent : null;
  const env = yours ? null : sent;
  const other = head && !!env; // a message not the user's a turn began with: in the user's bubble, bordered
  const cls =
    "fl-user" +
    (joined ? " joined" : "") +
    (other ? (byAgent(env) ? " other agent" : " other notice") : bubbleClass(text, env));
  const clicked = ownClick(onClick);
  const words = (
    <>
      {other ? <OtherWords env={env!} /> : <UserWords text={text} kind={kind} env={env} yours={yours} />}
      {end}
    </>
  );
  const bubble = button ? (
    <div
      className={cls}
      role="button"
      tabIndex={0}
      aria-expanded={expanded ? "true" : "false"}
      title={title}
      onClick={clicked}
      onKeyDown={(ev) => {
        if ((ev.key === "Enter" || ev.key === " ") && ev.target === ev.currentTarget && onClick) {
          ev.preventDefault();
          onClick(ev as unknown as MouseEvent);
        }
      }}
    >
      {words}
    </div>
  ) : (
    <div className={cls} title={title} onClick={clicked}>
      {words}
    </div>
  );
  return wrap ? wrap(bubble) : bubble;
}

/** A turn's first bubble; a command the user ran with `!` in a bash bubble: the command at its top, and under a rule
 * what it printed (files.py's `output`: stdout, then stderr) -- "no output" for none. */
export function bashOutput(t: Turn) {
  if (!isBash(t.text) || t.output === undefined || t.output === null) return undefined;
  const output = t.output;
  const html = output ? outputHtml(output, String(t.text).replace(/^\s*!\s*/, "")) : "no output";
  return function BashBubble(bubble: ReactNode) {
    return (
      <div className="fl-bash">
        {bubble}
        <pre
          className={"fl-bash-out" + (output ? "" : " none")}
          title="Output"
          dangerouslySetInnerHTML={{ __html: html }}
        />
      </div>
    );
  };
}

/** A message the actor sent another (`galaxia actors send`, or a new actor started with it): a row of its turn where it
 * sent it (@galaxia/turns' heads.ts SENT), its own avatar its mark (it wrote it), its receiver named. */
export function SentBubble({ m, id }: { m: SentMessage; id?: string }) {
  const { feed, host } = useChat();
  const crew = crewActor(feed, host, true, String(m.to || "")),
    coordinator = (!!crew && crew.channel.startsWith(String(m.to || "-"))) || m.to_name === COORDINATOR_NAME,
    to = coordinator ? crew : crewActor(feed, host, false, String(m.to || ""));
  const who = coordinator
    ? to?.name?.text || (m.to_name && m.to_name !== COORDINATOR_NAME ? m.to_name : "the coordinator agent")
    : to?.name?.text || m.to_name || `agent ${crewId(m.to)}`;
  return (
    <ActorMessage
      text={m.text}
      face={faceOf(feed.info)}
      from={meOf(feed)}
      to={m.kind === "new" ? `${who} (a new agent, started with it)` : who}
      title={m.kind === "new" ? "A new agent, started with this message" : "Sent with `galaxia actors send`"}
      id={id}
    />
  );
}
