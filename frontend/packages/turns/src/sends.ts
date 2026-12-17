// Chat's sends and what each became (chat_view's `_sends`, and the links the agent layer puts in since): the messages
// sent from Chat -- and from other agents, through Lighthouse -- as the runtime recorded them (`chat_sent`) and as it holds
// them now, before its records have them (AgentNow's `sent`); and, of each, the user's message it was stored as, which
// the call storing it said (`chat_stored`: lighthouse/agents/context/sends.py).
import type { Store } from "./store.ts";
import type { AgentNow } from "./types.ts";

export const RECORD_READ = 200;
/** How many of the newest `chat_sending` records a send waiting for its `chat_sent` is looked for among. */
export const SENDING_READ = 20;

const num = (x: unknown): x is number => typeof x === "number";

/** The id of a send from Chat (its `chat_sent`), until sends carry their own: when it was sent. */
export const sendId = (at: number): string => `chat:${at.toFixed(6)}`;

export interface Send {
  cid: string;
  text: string;
  at: number;
}

/** The messages sent from Chat, oldest first (chat_view's `_sends`). */
export function sends(s: Store, now: AgentNow | null): Send[] {
  const out = new Map<string, Send>();
  for (const f of s.newest(["chat_sent"], RECORD_READ)) {
    const p = f.payload;
    if (num(p.at) && p.text && !String(p.text).startsWith("/")) {
      const cid = (p.cid as string) || sendId(p.at);
      out.set(cid, { cid, text: p.text as string, at: p.at });
    }
  }
  for (const x of now?.sent || []) {
    const cid = x.cid as string | undefined;
    if (cid && !out.has(cid) && x.text && num(x.at)) out.set(cid, { cid, text: x.text as string, at: x.at });
  }
  // and, after the newest of those, a send recorded before it was typed (`chat_sending`) whose `chat_sent` has not come:
  // what stands for the runtime's own hold of it (`now.sent`) where another instance runs the agent -- its runtime's
  // `sent` is not this one's, while what it recorded reaches every instance's log at once. One waits seconds there:
  // a new agent's first message, or one to an agent stopped, is typed once its harness has started. Not one that
  // failed, nor another agent's (a `delivered` once given).
  const after = Math.max(-Infinity, ...[...out.values()].map((x) => x.at));
  const sending = s.newest(["chat_sending"], SENDING_READ);
  const failed = new Set(sending.filter((f) => f.payload.failed).map((f) => f.payload.cid));
  for (const f of sending) {
    const p = f.payload;
    const cid = p.cid;
    if (typeof cid !== "string" || !cid || out.has(cid) || failed.has(cid) || p.failed || p.sender) continue;
    if (num(p.at) && p.at > after && p.text && !String(p.text).startsWith("/"))
      out.set(cid, { cid, text: p.text as string, at: p.at });
  }
  return [...out.values()].sort((a, b) => a.at - b.at);
}

/** The sends each stored message came of, by its row, in the order linked (`chat_stored`: the call that stored it, or
 * stored it again after Esc took it back, said which -- lighthouse/agents/context/sends.py). */
export function linksOf(s: Store): Map<number, string[]> {
  const out = new Map<number, string[]>();
  for (const f of s.of("chat_stored")) {
    const { cid, row } = f.payload;
    if (typeof cid === "string" && typeof row === "number") out.set(row, [...(out.get(row) || []), cid]);
  }
  return out;
}

/** The newest of the sends `cids` not used yet (and, with `by`, sent by then): the send a stored message is linked to. */
export function linked(cids: string[] | undefined, sendOf: Map<string, Send>, used: Set<string>, by = Infinity) {
  const list = cids || [];
  for (let k = list.length - 1; k >= 0; k--) {
    const x = sendOf.get(list[k]);
    if (x && !used.has(x.cid) && x.at <= by) return x;
  }
  return undefined;
}
