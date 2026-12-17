// (37.3a) THE AGENTS' CALLS AS THE PLATFORM STOPS (DESIGN.md, "Step 37", 37.3a: a call is answered or not done, never cut
// halfway): what tools.ts's `callOf` and `drain` keep of the agents' own calls in flight -- each call of an agent's
// (its MCP server's, `lighthouse`'s: agent_routes.ts) entered here, a program's own calls inside it as part of it.
//
//     enter(name, run)    the call run while the platform takes calls; once it stops, refused, never begun, saying
//                         to call again (told.ts's `restarting`)
//     drain(ms)           the platform stopping gracefully (main.ts's stop, before it stops listening): no new call
//                         taken; each long call in flight cut short and answered (`long`); the rest given `ms`
//                         (DRAIN_WAIT) to finish, each answered as ever -- a send done and said, or never begun (the
//                         agent service's: connections/services/agent_service.ts's `leave`) -- and one still under
//                         way once `ms` is out answered that what came of it is unknown (`unknown`): never dropped
//     long(ask, ...)      a long agent call (actor_tools.ts's LONG: actors_wait) asked of the agent service -- cut
//                         short, never cut off: the platform stopping, or the agent service going under it (its
//                         connection lost), it is answered as an ordinary answer, each actor where it is now (the
//                         call asked again to wait 0 s) and the words to call again (told.ts's `cutShort`); one the
//                         agent service ended as it stopped (its answer's `cut`, AgentAPI 10.31: rpc's `ending`) says
//                         so too. Its caller gone (`signal`): cancelled there, as before.
//
// A crash (no graceful stop: kill -9) answers nothing: the harness's call fails as its connection does, and the agent
// is told (actors_wait's words) that an error naming Lighthouse's connection means it restarted, to call again.
import type { ToolResult } from "../interfaces/apps.ts";
import { answerText, leftWaiting, WAIT_MOST } from "./actor_tools.ts";
import { cutShort, restarting, unknown, waitedMost } from "./told.ts";

/** how long a graceful stop lets the calls in flight finish: within the 30 s the supervisor and `lighthouse restart` give
 * the platform (main.ts's stop: this, then its listening and its apps' backends ended) */
export const DRAIN_WAIT = 8_000;
/** how long, as the platform stops, a long call cut short waits to say where each actor is */
export const WHERE_WAIT = 2_000;
/** the agent layer's words for a call cut by its agent service going (its connection lost) */
const CUT: ReadonlySet<string> = new Set(["lost"]);
const NOT_NOW = Symbol("not now");

const sleep = (ms: number) => new Promise((ok) => setTimeout(ok, ms));
const text = (t: string): ToolResult => ({ content: [{ type: "text", text: t }], isError: false });
const failed = (t: string): ToolResult => ({ content: [{ type: "text", text: t }], isError: true });

/** How a long call is asked of the agent service: its answer, or the agent layer's error ({kind, message}). */
export type Ask = (op: string, args: Record<string, unknown>, signal?: AbortSignal) => Promise<unknown>;

export class Drain {
  private draining = false;
  private readonly entered = new Set<Promise<ToolResult>>();
  private readonly cutters = new Set<() => void>();
  private expire: () => void = () => undefined;
  /** settled once a drain's bound is out: what a call still under way answers then */
  private readonly expired = new Promise<void>((ok) => (this.expire = ok));

  /** Whether the platform is stopping: no new call taken. */
  get stopping(): boolean {
    return this.draining;
  }

  async enter(name: string, run: () => Promise<ToolResult>): Promise<ToolResult> {
    if (this.draining) return failed(restarting(name));
    const answered = run();
    this.entered.add(answered);
    try {
      return await Promise.race([answered, this.expired.then(() => failed(unknown(name)))]);
    } finally {
      this.entered.delete(answered);
    }
  }

  async drain(ms: number = DRAIN_WAIT): Promise<void> {
    this.draining = true;
    for (const cut of [...this.cutters]) cut();
    await Promise.race([Promise.allSettled([...this.entered]), sleep(ms)]);
    this.expire(); // (one still under way: answered that what came of it is unknown, not dropped)
    await sleep(0);
  }

  async long(
    ask: Ask,
    name: string,
    asked: Record<string, unknown>,
    capped: boolean,
    bound: string,
    signal?: AbortSignal,
  ): Promise<ToolResult> {
    const mine = new AbortController();
    const follow = () => mine.abort();
    if (signal?.aborted) mine.abort();
    else signal?.addEventListener("abort", follow, { once: true });
    let drained = false;
    const cutter = () => {
      drained = true;
      mine.abort();
    };
    this.cutters.add(cutter);
    try {
      let answer: unknown;
      try {
        answer = await ask(name, asked, mine.signal);
      } catch (err) {
        const e = err as { kind?: unknown; message?: unknown };
        const lost = typeof e?.kind === "string" && CUT.has(e.kind) && !signal?.aborted; // (its caller gone: as before)
        if (drained || lost) return text(await whereNow(ask, name, asked, bound, drained));
        if (typeof e?.kind !== "string") throw err;
        return failed(String(e.message || e.kind));
      }
      const ended = typeof (answer as { cut?: unknown } | null)?.cut === "string" && leftWaiting(answer);
      const note = ended ? cutShort(name) : capped && leftWaiting(answer) ? waitedMost(name, WAIT_MOST) : "";
      return text(note ? `${answerText(answer)}\n${note}` : answerText(answer));
    } finally {
      this.cutters.delete(cutter);
      signal?.removeEventListener("abort", follow);
    }
  }
}

/** Where each actor a long call waited on is now -- the call asked again to wait 0 s (WHERE_WAIT at most as the
 * platform stops) -- and the words to call again; the words alone where that cannot be asked. */
async function whereNow(
  ask: Ask,
  name: string,
  asked: Record<string, unknown>,
  bound: string,
  stopping: boolean,
): Promise<string> {
  const now = ask(name, { ...asked, [bound]: 0 });
  void now.catch(() => undefined);
  try {
    const got = await (stopping ? Promise.race([now, sleep(WHERE_WAIT).then(() => NOT_NOW)]) : now);
    if (got !== NOT_NOW) return `${answerText(got)}\n${cutShort(name)}`;
  } catch {
    // (not said: the words alone)
  }
  return cutShort(name);
}
