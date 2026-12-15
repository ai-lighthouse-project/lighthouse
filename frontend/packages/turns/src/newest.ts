// How many of each record type Chat's view reads (step 36's 2b): a first read reads, of each type its readers take the
// newest of alone, that many (AgentAPI's events, `newest`) -- the most any of them takes; of a type a reader takes whole,
// all. The readers' own constants, so that one changed changes what is read; the store fails a reader of more than was
// read (store.ts's `capped`), so that one added without its line here is found by the tests, not read short.
import { MESSAGE_RECORDS, MESSAGES_READ } from "./chat.ts";
import { ESC_FACTS, STOPS_READ } from "./esc.ts";
import { RECORD_READ, SENDING_READ } from "./sends.ts";
import { FACT_TYPES, FACTS, FACTS_READ } from "./store.ts";

/** Each reader of a type's newest: its types, how many of them it takes (Store's `newest`). */
export const READERS: [readonly string[], number][] = [
  [MESSAGE_RECORDS, RECORD_READ], // chat.ts's record
  [MESSAGE_RECORDS, MESSAGES_READ], // chat.ts's meanwhile
  [ESC_FACTS, FACTS_READ], // chat.ts's view, esc.ts's withdrawnReads
  [FACTS, FACTS_READ], // esc.ts's recordOf
  [["turn_stopped"], STOPS_READ], // esc.ts's stops
  [["delivered"], RECORD_READ], // senders.ts's fromWhom
  [["chat_sent"], RECORD_READ], // sends.ts's sends
  [["chat_sending"], SENDING_READ], // sends.ts's sends, those not sent yet
];
/** The types a reader takes whole (Store's `of`): chat.ts's hang-ups and questions, esc.ts's, pass-input.ts's actors'
 * messages, sends.ts's links. */
export const WHOLE = ["call_failed", "asked", "actor_message", "chat_stored"];

/** Of each record type a first read reads (FACT_TYPES) that only readers of its newest take, how many: the most of them. */
export const NEWEST: Record<string, number> = (() => {
  const out: Record<string, number> = {};
  for (const [types, n] of READERS) for (const t of types) out[t] = Math.max(out[t] ?? 0, n);
  for (const t of Object.keys(out))
    if (WHOLE.includes(t) || !(FACT_TYPES as readonly string[]).includes(t)) delete out[t];
  return out;
})();
