// What Details draws from: the agent's detail -- what ag recorded of its calls and reads, what is pending, its tasks and
// builds (data.py's `agent`) -- of each actor the panes show, followed through the page's `lighthouse`: the system tier's
// agents.view, its detail alone (`chat` false: what Chat shows is not read for it), at once and each time the agent
// changes -- in place of /api/agent and the page's stream's `agent`. Each comes to the page through `took` (core/
// features/details.ts's followAgents), which keeps it with each pane showing the actor and loads what the pane's view
// draws from again, as a change of the agent's did. Followed again a second after the page's connection goes (or the
// stream ends of itself), ten after it is refused (the group gone); while it is not, the detail kept is what is shown.
//
// Moved into Chat's frame (step 4c), this is Chat's own agents.view, its `detail` asked for: one stream for both.
import type { LighthouseStream } from "@lighthouse/protocol";
import { lighthouse } from "../core/features";
import type { Failed } from "../core/api/types";
import { parse } from "../core/model/keys";
import type { Agent } from "./types";

/** An agent's detail as it comes: what ag recorded of its calls, or {error} -- none to give (no database yet). */
export type AgentDetail = Agent | Failed;

/** after the connection goes, or the stream ends of itself: followed again so long after (ms) */
const AGAIN_MS = 1000;
/** after it is refused: so long after */
const REFUSED_MS = 10_000;
/** the longest `agentOf` waits for an actor's first detail before it answers none (ms): the page draws the pane without
 * it then -- as it drew one whose /api/agent failed -- and again with it once it comes (`took`) */
const FIRST_MS = 1500;

interface Followed {
  stream: LighthouseStream<unknown> | null;
  /** the newest detail come, or null before the first */
  latest: AgentDetail | null;
  /** those waiting for the first */
  waiting: ((got: AgentDetail | null) => void)[];
  again: ReturnType<typeof setTimeout> | undefined;
}

const followed = new Map<string, Followed>();
let took: (actor: string, agent: AgentDetail) => void = () => {};

/** `actor`'s detail followed, if it is not yet. */
function follow(actor: string): Followed {
  let f = followed.get(actor);
  if (!f) {
    f = { stream: null, latest: null, waiting: [], again: undefined };
    followed.set(actor, f);
    listen(actor, f);
  }
  return f;
}

function listen(actor: string, f: Followed): void {
  const { group, id: channel } = parse(actor);
  const s = lighthouse.system.agents.view(channel, { group, detail: true });
  f.stream = s;
  const mine = () => followed.get(actor) === f && f.stream === s;
  s.on((item) => {
    const got = (item as { detail?: AgentDetail }).detail;
    if (!mine() || !got) return;
    f.latest = got;
    for (const w of f.waiting.splice(0)) w(got);
    took(actor, got);
  });
  void s.done.then((error) => {
    if (!mine()) return;
    f.stream = null;
    const gone = !error || (error as { kind?: string }).kind === "gone";
    f.again = setTimeout(
      () => {
        if (followed.get(actor) === f && !f.stream) listen(actor, f);
      },
      gone ? AGAIN_MS : REFUSED_MS,
    );
    if (f.latest) return;
    if (gone)
      for (const w of f.waiting.splice(0)) w(null); // none yet: whoever waits for it is not kept waiting
    else {
      // refused before any came: said so, as /api/agent's {error} did
      const failed: Failed = { error: error!.message };
      f.latest = failed;
      for (const w of f.waiting.splice(0)) w(failed);
      took(actor, failed);
    }
  });
}

function letGo(actor: string): void {
  const f = followed.get(actor);
  if (!f) return;
  followed.delete(actor);
  clearTimeout(f.again);
  f.stream?.close();
  for (const w of f.waiting.splice(0)) w(null);
}

/** The actors the panes show now (their keys): each one's detail followed, handed to `to` as it comes; those no longer
 * shown let go of. */
export function followAgents(actors: readonly string[], to: (actor: string, agent: AgentDetail) => void): void {
  took = to;
  const want = new Set(actors.filter(Boolean));
  for (const actor of [...followed.keys()]) if (!want.has(actor)) letGo(actor);
  for (const actor of want) follow(actor);
}

/** `actor`'s detail: the newest come, else the first once it comes (followed from now, if it is not yet) -- null if
 * none comes in FIRST_MS, its stream ends first (the connection gone), or it is let go of first. */
export function agentOf(actor: string): Promise<AgentDetail | null> {
  const f = follow(actor);
  if (f.latest) return Promise.resolve(f.latest);
  return new Promise((done) => {
    const timer = setTimeout(() => {
      f.waiting = f.waiting.filter((w) => w !== answer);
      done(null);
    }, FIRST_MS);
    const answer = (got: AgentDetail | null) => {
      clearTimeout(timer);
      done(got);
    };
    f.waiting.push(answer);
  });
}

/** The actors followed now (a test's). */
export const followedNow = (): string[] => [...followed.keys()];

/** Every one let go of (a test's). */
export function stopFollowing(): void {
  for (const actor of [...followed.keys()]) letGo(actor);
}
