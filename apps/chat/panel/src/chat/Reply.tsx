// What the agent said in a turn, under the user's message: a message, folded to its first line (the last whole until a
// click folds it); a run of its thinking, drawn as one with "Thought:" before its first line; its harness's own notes
// among them; a subagent it started as an actor, a card (Subagent); what it made for the user to look at that its reply
// doesn't show already (a page it published), a card (artifacts/ArtifactCard.tsx); and the turn's latest call, while it
// has said nothing since -- while it works, thought (useLastCall).
import { useState } from "react";
import { firstLine } from "@galaxia/ui/format";
import { Markdown } from "@galaxia/ui/Markdown";
import { unplanned } from "@galaxia/ui/md";
import { AppNotice, appSenderOf, envelopeOf, FaceDot, faceOf, MessageRow, SentBubble, YoursBubble } from "./Bubble";
import { useChat } from "./context";
import { Html } from "./Hosted";
import { CallLabel, CallView } from "./side/CallView";
import { foldsOf } from "./store";
import type { CallRun, Reply as ReplyData, Turn } from "./types";
import { currentOf, isOutline } from "./view";
import { livePages } from "./page-errors";
import { turnsOf } from "./view";
import { ArtifactCard } from "./artifacts/ArtifactCard";

/** The harness's own notes in a turn (files.py's `_note`), each a line among the messages, folded to it. */
export const NOTED: Record<string, string> = {
  report: "Subagent's report:",
  peer: "Message from another session:",
};

const noted = (kind: string) => Object.hasOwn(NOTED, kind);

/** a subagent it started as an actor (the agent layer's `spawned` with `actor`: actors_new) */
export const SUBAGENT = "subagent";
/** something it made for the user to look at, shown by a card of its own (@galaxia/turns' artifacts.ts: a page it
 * published, where its call came back) */
export const ARTIFACT = "artifact";

/** (step 30) an app's message given to the agent as a note as it worked (@galaxia/turns' heads.ts `appNoteSender`) */
export const APP_NOTE = "app_note";
/** another actor's or a coordinator agent's message, an app's notice or a watch's news, written while the turn ran or
 * starting the agent working again after it (@galaxia/turns' heads.ts `givenAsRow`): a row of the latest turn, not a
 * turn of its own */
export const RECEIVED = "received";
/** a message the agent sent another actor (`galaxia actors send`, or a new actor started with it): a row of its turn
 * where it sent it, by the switch of other agents' messages (@galaxia/turns' heads.ts SENT) */
export const SENT = "sent";

/** A row a message not the user's makes among a turn's (an app's note, a message received as it ran): by its sender's
 * switch, and an app's as its kind's shape has it (Turn.tsx). */
export const fromOther = (r: ReplyData): boolean => r.kind === APP_NOTE || r.kind === RECEIVED;

/** Whether a reply is drawn: a message, a note, a subagent, an artifact, an app's note, a message sent another actor,
 * or thinking with something to read (encrypted thinking has nothing) -- or one sent outlined, which stands for one. */
export const drawn = (r: ReplyData): boolean =>
  isOutline(r) || // (one the view sent outlined: drawn as the step it stands for, once its turn is read: view.ts)
  r.kind === "text" ||
  noted(r.kind) ||
  (fromOther(r) && !!r.sender) ||
  (r.kind === SENT && !!r.sent) ||
  (r.kind === SUBAGENT && !!r.id) ||
  (r.kind === ARTIFACT && !!r.artifact) ||
  (r.kind === "thinking" && (r.texts || []).length > 0);

/** A message, or a run of thinking; `main`, the turn's last message: shown whole until a click folds it, which is kept
 * (store.ts's `closed`). Its id keeps its place in the turn: the last, once a message follows it, starts folded. */
export function Reply({ r, i, n, main = false }: { r: ReplyData; i: number; n: number; main?: boolean }) {
  const { feed, folds } = useChat();
  const latest = n === turnsOf(feed).length - 1; // (its turn the latest: its pages' errors told to the agent)
  const id = `fl-${main ? "m" : "r"}-${n}-${i}`;
  if (noted(r.kind)) return <Noted r={r} id={id} />;
  if (r.kind === APP_NOTE || (r.kind === RECEIVED && r.sender?.from === "app")) return <AppNote r={r} id={id} />;
  if (r.kind === RECEIVED) return <MessageRow env={envelopeOf(r.sender)!} id={id} />;
  if (r.kind === SENT) return <SentBubble m={r.sent!} id={id} />;
  if (r.kind === SUBAGENT) return <Subagent r={r} id={id} latest={latest} />;
  if (r.kind === ARTIFACT) return <ArtifactCard a={r.artifact!} id={id} actor={feed.key} />;
  const thought = r.kind !== "text",
    text = thought ? (r.texts || []).join("\n\n") : r.text || "";
  return (
    <details
      className={"fl-reply" + (main ? " main" : "") + (thought ? " thought" : "")}
      id={id}
      open={main && !folds.closed.has(id)}
      onToggle={main ? (ev) => foldsOf(feed.key).getState().fold(id, ev.currentTarget.open) : undefined}
    >
      <summary title={thought ? "Fold or show what it thought" : "Fold or show the whole message"}>
        {/* a thought its ring; a message the agent's avatar, where the dot was */}
        {thought ? <span className="dot">●</span> : <FaceDot src={faceOf(feed.info)} />}
        {thought ? <span className="lbl">Thought:</span> : null}
        {/* its first line, less the markdown's marks */}
        <span className="first">{firstLine(unplanned(text).replace(/`|\*\*|^#{1,6}\s+/gm, ""), 200)}</span>
      </summary>
      {/* an agent's reply, not a thought: its ```html blocks drawn live, their errors offered to send back */}
      <Markdown text={text} live={!thought && livePages(feed.key, "reply", latest)} />
    </details>
  );
}

/** A note: a subagent's report handed back, by its task; another session's message, by its first line, the session
 * named. Opened: the whole. (A skill the agent loaded is with the turn's commands, not here.) */
function Noted({ r, id }: { r: ReplyData; id: string }) {
  const peer = r.kind === "peer";
  return (
    <details className={`fl-reply noted ${r.kind}`} id={id}>
      <summary title={peer ? "Show or fold the message" : "Show or fold the report"}>
        <span className="dot">●</span>
        <span className="lbl">
          {peer && r.name
            ? `Message from ${r.name}:`
            : r.earlier
              ? "Report of a subagent started in an earlier turn:" // (that turn not read yet: step 36)
              : NOTED[r.kind]}
        </span>
        <span className="first">{firstLine(peer ? r.text : r.name || r.text, 200)}</span>
      </summary>
      {r.text ? <Markdown text={r.text} breaks /> : <div className="fl-none">Empty.</div>}
    </details>
  );
}

/** (step 30) An app's message given to the agent as a note as it worked, where it came: drawn by its kind's shape (the
 * page's, notice.ts's appMessageOf) -- a notice, as at a turn's head, an actor message's row (Bubble.tsx's AppNotice);
 * the user's words an app carried, the user's own bubble (Bubble.tsx's YoursBubble); an "inline" kind none (Turn.tsx
 * leaves it out: the app draws it where it belongs, as Chat does a page's error under the page). */
function AppNote({ r, id }: { r: ReplyData; id: string }) {
  const { host } = useChat();
  const env = envelopeOf(r.sender)!;
  const m = host.appMessage(appSenderOf(env));
  if (m.shape === "inline") return null;
  if (m.shape === "yours") return <YoursBubble env={env} id={id} />;
  return <AppNotice env={env} id={id} />;
}

/** A subagent the agent started, an actor of the platform's: a card naming it -- its avatar, its name (else what it was
 * asked first, else its name as it was started) -- whose click opens its Chat (its link, ag://actors/<id>: the page
 * opens it as a click on its row does); under it, its final reply once a wait (actors_wait) said it, folded to its first
 * line. One no longer in the home: its name as it was started, no avatar. */
function Subagent({ r, id, latest }: { r: ReplyData; id: string; latest: boolean }) {
  const { host, feed } = useChat();
  const a = host.actors(null).find((x) => x.channel === r.id) ?? null;
  const name =
    a?.name?.text || firstLine(a?.last_user_message || "", 120) || r.name || `Agent ${String(r.id).slice(0, 8)}`;
  return (
    <div className="fl-sub" id={id}>
      <a className="fl-sub-card" href={`ag://actors/${r.id}`} title={`Open ${name}`}>
        <Html node={host.crewFace(a)} />
        <span className="crew-body">
          <span className="crew-from">Subagent</span>
          <span className="fl-sub-name">{name}</span>
        </span>
      </a>
      {r.text ? (
        <details className="fl-reply noted report" id={`${id}-said`}>
          <summary title="Show or fold its reply">
            <span className="dot">●</span>
            <span className="lbl">Replied:</span>
            <span className="first">{firstLine(unplanned(r.text).replace(/`|\*\*|^#{1,6}\s+/gm, ""), 200)}</span>
          </summary>
          <Markdown text={r.text} live={livePages(feed.key, "subagent", latest)} />
        </details>
      ) : null}
    </div>
  );
}

/** The call drawn under a turn's messages: its latest, while nothing readable followed it (the view's `last`) -- and,
 * while the turn works, the one drawn there last once only its thinking has followed it, until its next call or anything
 * else it gives (a message, a note, a card). Its row stays, the next call's words put in it: not taken away as the agent
 * thinks and drawn again at its next call -- the turn a line shorter, then taller, at every call, the conversation
 * moved down and up by it as it follows its end. Kept by the turn it was drawn under, run: a call its thinking followed
 * is over. */
export function useLastCall(t: Turn, live: boolean): CallRun | null {
  const said = (t.replies || []).filter((r) => r.kind !== "thinking").length;
  const [kept, keep] = useState<{ n: number; call: CallRun; said: number } | null>(null);
  const c = t.last;
  if (c) {
    const k = kept && kept.call;
    if (!k || kept.n !== t.n || kept.said !== said || k.id !== c.id || k.running !== c.running || k.error !== c.error)
      keep({ n: t.n, call: c, said });
    return c;
  }
  if (!live || !kept || kept.n !== t.n || kept.said !== said) return null;
  return kept.call.running ? { ...kept.call, running: false } : kept.call;
}

/** The turn's latest call (`c`: useLastCall's), under its messages, above the line saying it works: running, or how it
 * went, and what it was; opened, its call and its output, as the commands at the left show it. A call with no result
 * once the actor no longer runs: waiting on the user (a question, a plan), or stopped -- interrupted, its process gone
 * -- not run. */
export function LastCall({ t, c, live }: { t: Turn; c: CallRun; live: boolean }) {
  const { feed } = useChat();
  const [cls, word] = c.error
    ? ["err", "Failed:"]
    : !c.running
      ? ["ok", "Ran:"]
      : live
        ? ["run", "Running:"]
        : currentOf(feed)?.state === "asking"
          ? ["wait", "Waiting for you:"]
          : ["stop", "Stopped:"];
  return (
    <details className="fl-reply call" id={`fl-c-${t.n}-${c.id || ""}`}>
      <summary title="Show or fold the call and its output">
        <span className={"dot " + cls}>●</span>
        <span className={"lbl " + cls}>{word}</span>
        <span className="first">
          <CallLabel c={c} n={200} />
        </span>
      </summary>
      <CallView call={c.call} ran={c} />
    </details>
  );
}
