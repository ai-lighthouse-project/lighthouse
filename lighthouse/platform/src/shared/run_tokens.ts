// An agent run's token, as the platform's routes for an agent check it (DESIGN.md, "Step 32", 32.2b; the agent layer
// mints it -- lighthouse/utils/run_token.py, execution/runtime/run_tokens.py -- and reads the rule, service/callers.py).
// Every call the platform carries for an agent -- its MCP server (/mcp/<actor>), `lighthouse apps` and agapps
// (/api/apps/agent, /api/apps/agent/call), its edit guard (/api/apps/guard) -- carries the token of the agent's run:
// `Authorization: Bearer <token>`, else `?run_token=<token>` in its url (a harness whose MCP config takes no header).
// The platform asks the agent service whose run a token is (AgentAPI's `run_of`) and refuses a call made as another
// agent; a call with no token is answered as said only for an agent whose run was given none (a run started before
// the update keeps the rule of before until it is launched again).
//
//     tokenOf(req)              the token a request carries, or null
//     RunTokens({ask, now})     the check, `ask` AgentAPI's `run_of`: an answer kept a while (PROVEN_MS where a token
//                               showed it, SAID_MS where taken as said: that run may be launched again with one), a
//                               refusal never; `RunTokens.asking(agents)`, one asking the agent service's client
//       .check(actor, req, ended?)  resolves where a call may be made as `actor`; throws HttpError 403 (the agent
//                               service's refusal, in its words) or 400 (no actor) else -- an answer kept used only if
//                               given after `ended`, the agent's run's last end as its row says it (ms): a run ended
//                               since, its token retired, is asked again (refused at once)
//       .forget(actor)          what is kept of `actor` forgotten: its run closed (the agent layer's `agent_closed`)
//
// The token is never written anywhere: not kept but as a key of what is remembered here, in memory, and never in a
// refusal's words. (The platform logs no request line or url.)
import type { AgentCalls } from "../interfaces/services.ts";
import { HttpError } from "./http_answers.ts";

/** the header a request carries its token in, as a bearer's */
export const HEADER = "authorization";
/** the url's query name of a token, for a request that can carry no header (lighthouse/utils/run_token.py's QUERY) */
export const QUERY = "run_token";
/** how long an answer a token proved is kept (ms) */
export const PROVEN_MS = 60_000;
/** how long an answer taken as said (no token) is kept (ms): the actor's run may be launched again, with one */
export const SAID_MS = 5_000;
/** the most answers kept at once: past it, the oldest go */
export const KEPT = 1_000;

/** What `run_of` answers (agent_api.json's RunOf). */
export interface RunOf {
  agent: string;
  proven: boolean;
}

/** The token a request carries: its bearer header's, else its query's; null: none. */
export function tokenOf(req: { headers: Record<string, string>; query: Record<string, string> }): string | null {
  const said = (req.headers[HEADER] ?? "").trim();
  const space = said.indexOf(" ");
  if (space > 0 && said.slice(0, space).toLowerCase() === "bearer") {
    const token = said.slice(space + 1).trim();
    if (token) return token;
  }
  return req.query[QUERY] || null;
}

export class RunTokens {
  private ask: (actor: string, token: string | null) => Promise<RunOf>;
  private now: () => number;
  private reuse: () => boolean;
  /** (actor, token) -> until when its answer holds, and when it was given */
  private kept = new Map<string, { until: number; at: number }>();

  /** One asking `agents`, the agent service's client (connections/services/'): none, every call refused. */
  static asking(agents: AgentCalls | null, reuse?: () => boolean): RunTokens {
    return new RunTokens({
      reuse,
      ask: async (actor, token) => {
        if (agents === null) throw new HttpError(403, "this platform reaches no agents");
        return (await agents.call("run_of", { actor, token })) as RunOf;
      },
    });
  }

  /** `ask`: AgentAPI's `run_of` (connections/services/'); `now`: the clock, ms. */
  constructor(o: {
    ask: (actor: string, token: string | null) => Promise<RunOf>;
    now?: () => number;
    reuse?: () => boolean;
  }) {
    this.ask = o.ask;
    this.now = o.now ?? Date.now;
    this.reuse = o.reuse ?? (() => true);
  }

  /** Whether a call carried by `req` may be made as `actor` (module doc): resolves if so; HttpError else. */
  async check(
    actor: string,
    req: { headers: Record<string, string>; query: Record<string, string> },
    ended: number | null = null,
  ): Promise<void> {
    if (!actor) throw new HttpError(400, "actor: required");
    const token = tokenOf(req);
    const key = `${actor}\u0000${token ?? ""}`;
    const had = this.kept.get(key);
    const now = this.now();
    if (this.reuse() && had !== undefined && had.until > now && (ended === null || had.at > ended)) return;
    let got: RunOf;
    try {
      got = await this.ask(actor, token);
    } catch (err) {
      const e = err as { kind?: unknown; message?: unknown };
      if (e?.kind === "refused") throw new HttpError(403, String(e.message ?? "refused"));
      if (e?.kind === "invalid") throw new HttpError(400, String(e.message ?? "invalid"));
      throw err;
    }
    if (this.reuse()) this.keep(key, now + (got.proven ? PROVEN_MS : SAID_MS), now);
  }

  /** What is kept of `actor`'s calls forgotten (its run closed: its token retired), so its next is asked again. */
  forget(actor: string): void {
    for (const key of [...this.kept.keys()]) if (key.startsWith(`${actor}\u0000`)) this.kept.delete(key);
  }

  private keep(key: string, until: number, at: number): void {
    this.kept.delete(key);
    this.kept.set(key, { until, at });
    while (this.kept.size > KEPT) {
      const oldest = this.kept.keys().next().value;
      if (oldest === undefined) break;
      this.kept.delete(oldest);
    }
  }
}
