// What files/ asks of the other parts (DESIGN.md, step 15, section 2: files/ reads a folder's files for an app's panel,
// says what the actors changed of them, and answers the edit guard -- a file's live document is its editor app's own;
// git's list of a folder's files a job of the home's supervisor, connections/'s Jobs).
// A service no part imports: it registers its answers with the gate and its routes with
// connections/http/, and main.ts hands it these, so it could be a process of its own.
import type { RunCheck } from "./agents.ts";
import type { DocsOp } from "./http.ts";
import type { Jobs } from "./services.ts";

/** An app's backend's answer to a request (apps/': a backend's `request`), as files/ reads one. */
export interface AppAnswer {
  status: number;
  body: Buffer;
}

export interface DocsNeeds {
  /** Why agent `channel` of `gatherer` must not change `path` with its harness's own edit tools: the first refusal of
   * an app it is attached to that asks `edit_guard`; null: it may (apps/' Host.guard). */
  guard(gatherer: string, channel: string, path: string): Promise<string | null>;
  /** App `app`'s backend asked `method path?query`, bound to no instance (apps/' Host.request): what Chat's backend
   * makes of an agent's turns (chat_turns.py's `ask`). Throws what its start or its answer throws. */
  request(app: string, method: string, path: string, query: Record<string, string>): Promise<AppAnswer>;
  /** programs run as jobs of the home's supervisor (connections/services/jobs.ts): git, for Go to file's list */
  jobs: Jobs;
  /** whether a call to the edit guard may be made as the agent it names: its run's token (step 32.2b) */
  runs: RunCheck;
  /** (32.4c) op `op` of an instance on machine `machine`, asked of that machine's window (connections/http/
   * files_there.ts): every path held under `top`, the instance's folder there. Throws AppError: refused there, or
   * that window not reached */
  there?(machine: string, op: DocsOp, args: Record<string, unknown>, top: string): Promise<unknown>;
}

/** What files/ asks of apps/' Host, in its shape (main.ts hands apps/' own): its guard, and a backend asked a
 * request
 * bound to no instance. */
export interface AppsAsked {
  guard(gatherer: string, channel: string, path: string): Promise<string | null>;
  request(
    app: string,
    instance: null,
    method: string,
    path: string,
    query: Record<string, string>,
    body: Buffer,
  ): Promise<AppAnswer>;
}
