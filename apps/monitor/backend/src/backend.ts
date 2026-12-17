// The Monitor's backend (DESIGN.md, step 15, section 3: the Monitor's cards out of the platform, whose home.monitor
// made them until then): each actor's card, of its latest turn (cards.ts), read through the system tier as Chat's
// backend reads an agent's view -- agents.events, agents.event_body, agents.watch_events, agents.now: the capability
// `chat` -- by @lighthouse/turns' Chats, which keeps what it read in the Monitor's own data folder,
// <home>/apps/monitor/data/chats/, and follows it from its cursor. `setup(lighthouse)` registers what it answers on the
// `lighthouse` object (connect()'s, in main.ts, or a test's FakeLighthouse's): its panel's requests, needing no instance:
//
//   POST   cards   {actors: [[group, channel, cwd?], ...]}   each one's card, 120 at most, in their order:
//                  -> {actors: [{gatherer, channel, turns, at, asked, more, said, now, work, steps, calls, files}]} --
//                  {turns: 0} before its first message, {error} where it could not be read
//
// A refusal is the SDK's: 400 {"error": "invalid", message} where `actors` is not so.
import type { Lighthouse } from "@lighthouse/app";
import { system } from "@lighthouse/app/system";
import { Chats, type ChatsOptions } from "@lighthouse/turns/keep";
import { cards, wanted } from "./cards.ts";

/** What a test changes: how long an agent's turns are followed unasked, how soon what is kept is written
 * (@lighthouse/turns/keep); `warm`: the views kept read back as it starts (default: yes). */
export type MonitorOptions = { chats?: ChatsOptions; warm?: boolean };

/** The agents' turns kept by the backend set up last (a test's, to close). */
export let kept: Chats | null = null;

export function setup(lighthouse: Lighthouse, o: MonitorOptions = {}): void {
  const folder = lighthouse.data.folder();
  folder.catch(() => {}); // (asked again by each read of it)
  // (its cards are of the latest turn alone: an agent's earlier turns never read whole unasked)
  const turns = (kept = new Chats(system.of(lighthouse).agents, folder, { earlier: "asked", ...o.chats }));
  if (o.warm !== false) void turns.warm(); // the cards' turns kept read back as it starts with the platform
  lighthouse.requests.post("cards", async (_here, body: { actors?: unknown }) => ({
    actors: await cards(turns, wanted(body?.actors)),
  }));
}
