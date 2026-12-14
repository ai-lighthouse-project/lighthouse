// An agent's process PUT AWAY once it has been left unused for a while (application_layer/server/saved.py's
// `resting` and Rest): the platform's own process for it -- its terminal, or its message box's agent -- ended as a
// restart ends it, kept (AgentAPI's `put_away`), so it shows Idle and its next message or terminal resumes it. It is
// not closed: it stays in the list, its conversation kept. How long: an actor saved for later, REST_SECONDS; any
// other, IDLE_REST_SECONDS -- but a coordinator agent, never unless saved (`restFor`). Unused (`resting`): its turn
// over, with nothing asked of the user -- by a hook, or a dialog its terminal shows with its turn over -- and no
// background task of it running, even one it left running once its work was done (a server: ending its process would
// end it); no activity of it (a call, an event: its record's `last`), nothing typed into its terminal, no process
// started for it, for that long; and no page has it open in a pane (`shown`). Its status is read for it alone
// (AgentAPI's `home_records`), not the whole home. A process the platform does not run (a terminal outside it) is
// never touched.
// (DESIGN.md, step 15, section 3: a candidate for the agent layer's runtime later, not in this step.)
import type { AgentCalls } from "../interfaces/services.ts";
import type { SavedMarks } from "../interfaces/relationships.ts";
import { COORDINATOR } from "../interfaces/agents.ts";

export const REST_SECONDS = 120; // how long a saved actor's process is left unused before it is put away
export const IDLE_REST_SECONDS = 30 * 60; // how long any other agent's process is
export const REST_CHECK = 10; // how often the saved ones are looked at
export const IDLE_REST_CHECK = 60; // how often the others are (a minute late at most, of half an hour)
const IDLE = "idle"; // the agent layer's StatusCode.IDLE

type Row = Record<string, unknown>;

/** How long `session`'s process ({session_id, started_as, role}) is left unused before it is put away, of the reader's
 * marks `saved` of its group: saved, REST_SECONDS; a coordinator agent not saved, null (never: it is the one the user
 * and its actors talk to, and a watch's news it waits on comes to it); any other, IDLE_REST_SECONDS. */
export function restFor(saved: SavedMarks[string] | undefined, session: Row): number | null {
  const mine = saved || {};
  const id = String(session.session_id ?? session.channel);
  const was = session.started_as;
  if (id in mine || (typeof was === "string" && was in mine)) return REST_SECONDS;
  return session.role === COORDINATOR ? null : IDLE_REST_SECONDS;
}

/** The sessions whose process to put away (module doc), each with how long it was left unused for (`restFor`), of a
 * home's `home` ({saved, gatherers: [{name, agents}]}): `shown`, the channels a page has open. */
export function resting(
  home: { saved: SavedMarks; gatherers: { name: string; agents: Row[] }[] },
  shown: ReadonlySet<string>,
  now: number,
): { agent: string; after: number }[] {
  const saved = home.saved || {};
  const out: { agent: string; after: number }[] = [];
  for (const g of home.gatherers || []) {
    for (const a of g.agents) {
      const s = (a.session || {}) as Row;
      const channel = String(a.channel);
      if (!s.pid) continue;
      const queued = Array.isArray(s.queued) ? s.queued.length > 0 : !!s.queued;
      if (a.status !== IDLE || s.status === "starting" || s.status === "running" || queued || shown.has(channel))
        continue;
      // (idle all the same: a question its terminal shows once its turn is over, the session's `shown`, not a hook's;
      // a task it left running once its work was done, `waited_on` false -- a server its process's end would end)
      if (a.asking || s.shown || (Array.isArray(a.background) && a.background.length > 0)) continue;
      const after = restFor(saved[g.name], { ...s, channel });
      if (after === null) continue;
      const used = Math.max(Number(a.last || 0), Number(s.typed || 0), Number(s.since || 0));
      if (now - used >= after) out.push({ agent: String(s.session_id), after });
    }
  }
  return out;
}

/** Every REST_CHECK seconds, the saved actors' processes left unused put away, and every IDLE_REST_CHECK seconds every
 * other agent's (module doc): `agents`, the agent service's calls; `shown`, the actors the pages have open ({group,
 * channel}: overview/'s, from 15.4; none known, none); `saved`, reader's marks. Of the gatherers, only the agents that
 * may be due are read: with a process of the platform's, not shown, not started or typed into for as long as theirs
 * (`restFor`). */
export class Rest {
  private timer: NodeJS.Timeout | null = null;
  private looking = false;
  private lookedWide = -Infinity; // when every agent, not only the saved ones, was last looked at

  private agents: AgentCalls;

  private saved: () => SavedMarks;
  private now: () => number;
  shown: () => Iterable<[string, string]>;

  constructor(
    agents: AgentCalls,
    saved: () => SavedMarks,
    now: () => number,
    shown: () => Iterable<[string, string]> = () => [],
  ) {
    this.agents = agents;
    this.saved = saved;
    this.now = now;
    this.shown = shown;
  }

  start(): void {
    if (this.timer) return;
    this.timer = setInterval(() => {
      if (this.looking) return;
      this.looking = true;
      this.check()
        .catch(() => undefined) // never stop looking
        .finally(() => {
          this.looking = false;
        });
    }, REST_CHECK * 1000);
    this.timer.unref();
  }

  /** The sessions put away now. */
  async check(at?: number): Promise<string[]> {
    const now = at ?? this.now();
    const kept = this.saved();
    const wide = now - this.lookedWide >= IDLE_REST_CHECK; // every agent looked at this time, not only the saved
    const names = new Set(Object.values(kept).flatMap((g) => Object.keys(g)));
    if (!wide && !names.size) return [];
    if (wide) this.lookedWide = now;
    const shown = new Set([...this.shown()].map(([, c]) => c));
    const started = (await this.agents.call("sessions")) as Row[];
    const maybe = new Map<string, Set<string>>(); // gatherer -> its sessions that may be due
    for (const s of started) {
      const sid = String(s.session_id);
      if (!s.pid || shown.has(sid)) continue;
      const after = restFor(kept[String(s.gatherer)], s);
      if (after === null || (after !== REST_SECONDS && !wide)) continue;
      if (now - Math.max(Number(s.since || 0), Number(s.typed || 0)) >= after) {
        const g = String(s.gatherer);
        if (!maybe.has(g)) maybe.set(g, new Set());
        (maybe.get(g) as Set<string>).add(sid);
      }
    }
    const gatherers: { name: string; agents: Row[] }[] = [];
    for (const [g, sids] of maybe) {
      try {
        const agents = (await this.agents.call("home_records", { group: g, agents: [...sids].sort() })) as Row[];
        gatherers.push({ name: g, agents });
      } catch {
        continue; // not read: left as it is, till the next look
      }
    }
    const out: string[] = [];
    for (const { agent, after } of resting({ saved: kept, gatherers }, shown, now))
      if (await this.agents.call("put_away", { agent, unused_since: now - after })) out.push(agent);
    return out;
  }

  close(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }
}
