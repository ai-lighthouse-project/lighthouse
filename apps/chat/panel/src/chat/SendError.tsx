// The line under an actor's message box (.err): why nothing is sent from here -- another process has its session open --
// else why its last message was not sent (actors.ts's `failed`: for one its terminal's box could not take, the way to the
// terminal), else why its session failed, else (AgentAPI 11.13) why the server did not keep what this instance changed
// of it while the server could not be reached (its session's `not_kept`: session_sync.py's refusal for good). Drawn from the actor's Chat state as it changes, under the box in the pane's
// card (card.tsx).
import type { Ref } from "react";
import { useActorChat } from "./actors";

export interface SendErrorProps {
  actor: string;
  /** why another process holds its session ("": none) */
  held: string;
  /** its session's state, its last error, and what the server did not keep of it */
  session: { status?: string; last_error?: string | null; not_kept?: string | null } | null;
  /** the Terminal view, to send the reader to: null, none */
  toTerminal: (() => unknown) | null;
}

export function SendErrorWords({ actor, held, session, toTerminal }: SendErrorProps) {
  const failed = useActorChat(actor).failed;
  if (held) return held;
  if (failed)
    return (
      <>
        {failed.text}
        {failed.box && toTerminal ? (
          <>
            {" "}
            <button type="button" className="to-term" onClick={() => toTerminal()}>
              Open the terminal
            </button>
          </>
        ) : null}
      </>
    );
  if (session?.status === "failed" && session.last_error) return session.last_error;
  return session?.not_kept
    ? `What changed here while the server could not be reached was not kept: ${session.not_kept}.`
    : null;
}

/** The line, in its box (`ref`: the box, which a view's own message box is put before). */
export function SendError({ ref, ...props }: SendErrorProps & { ref?: Ref<HTMLDivElement> }) {
  return (
    <div ref={ref} className="err" role="alert">
      <SendErrorWords {...props} />
    </div>
  );
}
