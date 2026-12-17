// (1.6) An executor's note to an agent at work, followed to its turn's end (NoteFollows' `woken`, below) -- (1.12) and
// any app's note of a kind its [[messages]] say `wakes` (apps.ts's `waking`: the Browser's of a page watched for the
// user, say), the same way. A note to an agent at work is kept as a note (a context_stream in its channel) for its next
// model call to carry. One race leaves it
// untold: a note stored while the turn's LAST model call runs -- the agent at work when it came, so not woken (own
// agents' `tryWake`), and idle a moment later with no call to come. A background command that fails at once, started
// just before the agent ends its turn, does that every time.
//
// So the note is followed: its agent's state looked at every `every` ms (AgentAPI's agent_now; SLOWER times less
// often after SLOWER_AFTER looks), and -- every
// CARRIED_EVERY looks, and once its turn is over -- whether a model call came after the note (AgentAPI's app_events:
// the note found by its `cid`, from `asOf` on, the row the agent's state had stepped when the note came, so every
// row before it).
//
//   carried   a model call came after it (that call carried it): nothing more to do
//   sent      its turn over and no call after it: the note sent as the message that starts its next turn (`wake`,
//             with the note's `cid` -- the agent layer's record of the delivery keeps it, and the policies leave a note
//             whose `cid` was delivered out of what a call is given: told once, as a message, never as a note too)
//   gone      the agent closed, or failed to start: a note left as it is
//   left      FOLLOW_MOST passed, or the note never found (LOOK_FOR_NOTE looks): left as a note, which the agent's
//             next call carries -- the user's next message's, at worst
//
// A wake its terminal refuses (text typed in its box) is tried again at the next look. Stopped with the platform
// (`signal`): a note followed then is left as a note.
import crypto from "node:crypto";
import type { AgentCalls } from "../interfaces/services.ts";
import type { Messenger } from "./own_agents.ts";
import { TURN_OVER } from "./own_agents.ts";
import type { Manifest } from "@lighthouse/protocol";

/** (1.12) Whether `e` is a note of `m`'s that wakes its agent: a context_stream whose `said` names a kind of its
 * [[messages]] that `wakes` -- of an app that may message its agents (a manifest saying `wakes` without message_agents
 * is refused as it is read; looked at again here all the same). (apps.ts's, as it was.) */
export function waking(m: Manifest, e: Record<string, unknown>): boolean {
  if (e.type !== "context_stream" || !m.capabilities.message_agents) return false;
  const said = (e.payload as Record<string, unknown> | null)?.said as Record<string, unknown> | null | undefined;
  const kind = said && typeof said === "object" ? said.kind : null;
  return typeof kind === "string" && m.messages.some((x) => x.kind === kind && x.wakes);
}

export const FOLLOW_EVERY = 1000; // ms between looks at the agent's state
export const SLOWER_AFTER = 60; // looks, after which it is looked at SLOWER times less often (one asking for hours)
export const SLOWER = 5;
export const CARRIED_EVERY = 10; // looks between reads of whether a model call carried the note, while its turn runs
export const FOLLOW_MOST = 6 * 3600 * 1000; // ms a note is followed at most
export const LOOK_FOR_NOTE = 60; // looks a note not yet stored is looked for (its write is queued: it comes soon)
export const GONE = ["closed", "failed"]; // an agent's states with no turn to come (StatusCode)
const READ_MOST = 500; // events read from the note on

/** A note followed: to whom, what it says and who it is from (as `wake` sends it), its `cid` (in its payload), and the
 * row its agent's state had stepped as it came. */
export interface Followed {
  gatherer: string;
  channel: string;
  text: string;
  sender: string;
  said: Record<string, unknown>;
  cid: string;
  asOf: number;
}

export type Outcome = "carried" | "sent" | "gone" | "left";

/** Whether a model call came after the note: true, false, or null where the note is not stored yet. */
export async function carried(agents: AgentCalls, n: Followed): Promise<boolean | null> {
  const got = (await agents.call("app_events", {
    group: n.gatherer,
    types: ["context_stream", "model_call"],
    after: n.asOf,
    agent: n.channel,
    limit: READ_MOST,
  })) as { row?: unknown; type?: unknown; payload?: unknown }[];
  const rows = Array.isArray(got) ? got : [];
  const note = rows.find(
    (e) => e.type === "context_stream" && (e.payload as Record<string, unknown> | null)?.cid === n.cid,
  );
  if (!note) return null;
  return rows.some((e) => e.type === "model_call" && Number(e.row) > Number(note.row));
}

const pause = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((done) => {
    if (signal?.aborted) return done();
    const t = setTimeout(done, ms);
    signal?.addEventListener("abort", () => (clearTimeout(t), done()), { once: true });
  });

/** The note `n` followed (module doc) -> how it ended. */
export async function followNote(
  agents: AgentCalls,
  messenger: Pick<Messenger, "wake">,
  n: Followed,
  o: { every?: number; most?: number; signal?: AbortSignal } = {},
): Promise<Outcome> {
  const every = o.every ?? FOLLOW_EVERY;
  const until = Date.now() + (o.most ?? FOLLOW_MOST);
  let unseen = 0; // looks at whether it was carried that did not find the note
  for (let look = 1; Date.now() < until; look++) {
    await pause(look > SLOWER_AFTER ? every * SLOWER : every, o.signal);
    if (o.signal?.aborted) return "left";
    let code: string;
    try {
      const now = (await agents.call("agent_now", { agent: n.channel, group: n.gatherer })) as Record<string, unknown>;
      code = String(now?.code ?? "");
    } catch {
      continue; // (the agent layer not reached now: looked at again)
    }
    if (GONE.includes(code)) return "gone";
    const over = TURN_OVER.includes(code);
    if (!over && look % CARRIED_EVERY !== 0) continue;
    let was: boolean | null;
    try {
      was = await carried(agents, n);
    } catch {
      continue;
    }
    if (was === true) return "carried";
    if (was === null) {
      if (++unseen >= LOOK_FOR_NOTE) return "left";
      continue;
    }
    if (over && (await messenger.wake(n.gatherer, n.channel, n.text, n.sender, n.said, n.cid))) return "sent";
  }
  return "left";
}

/** An executor's notes to its agents -- (1.12) and any app's that wake its agent (apps.ts's `waking`) -- as the host
 * takes them in (apps.ts's `insert`): each woken, or followed. */
export class NoteFollows {
  /** how often a followed note's agent is looked at (ms) */
  every = FOLLOW_EVERY;
  /** each note followed, as it ended (a test's: none by default) */
  followed: ((outcome: Outcome) => void) | null = null;
  private readonly agents: AgentCalls;
  private readonly messenger: Messenger;
  private readonly stopped = new AbortController(); // (the platform closing: each note followed left as a note)

  constructor(agents: AgentCalls, messenger: Messenger) {
    this.agents = agents;
    this.messenger = messenger;
  }

  /** (1.6) An executor's notes to agent `channel` -- its `context_stream`s: a command the agent left running, now
   * ended (apps/executor's records.py `told`); (1.12) or an app's notes of a kind that `wakes`, those alone (apps.ts's
   * `insert`) -- as a harness tells its model of its own background command's end:
   * where the agent's turn is over, they are the message that starts its next turn (Messenger's `tryWake`, the
   * executor -- the app `name` -- its sender), and are not kept as notes too; at work, or where the message could not
   * be sent, notes its next call carries, as any app's -> the events left to write. Those are followed to its turn's
   * end (`followNote`, module doc: one stored as its turn's last call ran is carried by no call), each with the `cid`
   * the message would be sent with in its payload. (1.10) The message is the executor's own, kept as so (`said`): the
   * one note's own `said` -- which of its [[messages]] it is, and its fields, that Chat draws it by -- several notes
   * together, or one that says none, the executor's message of no kind (a notice of its words). */
  async woken(
    name: string,
    gatherer: string,
    channel: string,
    events: Record<string, unknown>[],
  ): Promise<Record<string, unknown>[]> {
    const notes = events.filter((e) => e.type === "context_stream");
    const text = notes
      .map((e) => String((e.payload as Record<string, unknown> | null)?.text ?? "").trim())
      .filter((t) => t)
      .join("\n\n");
    const own = notes.length === 1 ? (notes[0].payload as Record<string, unknown> | null)?.said : null;
    const said = own && typeof own === "object" && !Array.isArray(own) ? (own as Record<string, unknown>) : {};
    if (!text) return events;
    const got = await this.messenger.tryWake(gatherer, channel, text, name, said);
    if (got.sent) return events.filter((e) => !notes.includes(e));
    if (!got.follow) return events;
    const cid = `note-${crypto.randomUUID()}`;
    const followed = { gatherer, channel, text, sender: name, said, cid, asOf: got.asOf };
    void followNote(this.agents, this.messenger, followed, { every: this.every, signal: this.stopped.signal })
      .then((outcome) => this.followed?.(outcome))
      .catch(() => {});
    return events.map((e) =>
      notes.includes(e) ? { ...e, payload: { ...((e.payload as Record<string, unknown> | null) ?? {}), cid } } : e,
    );
  }

  /** Every note followed let go of (the platform closing). */
  close(): void {
    this.stopped.abort();
  }
}
