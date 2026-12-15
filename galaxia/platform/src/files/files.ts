// FILES/ (DESIGN.md, step 15, section 2; Step 15b's live documents out): what an app reads of a folder's files for its
// panel -- a listing, what a file is, Go to file's list, a new file -- what the actors changed of a file (Chat's
// backend's), and the edit guard's answer. A file's live document is its editor app's own (lighthouse-fileedit's). A
// service no part imports: its answers registered with the gate, its routes with connections/http/; what it needs of
// apps/ (the guard, a backend asked) and of connections/ (the home supervisor's jobs: git's list for Go to file) handed
// in by main.ts (interfaces/files.ts), so it could be a process of its own. Whose run a call's token is (the edit
// guard's caller, step 32.2b) it asks the agent service itself (`needs.runs`: shared/run_tokens.ts), which main.ts
// hands connections/mcp/' routes too.
import type { Calls } from "../interfaces/dispatch.ts";
import type { AppsAsked, DocsNeeds } from "../interfaces/files.ts";
import type { Routes } from "../interfaces/http.ts";
import type { AgentCalls, Jobs } from "../interfaces/services.ts";
import { RunTokens } from "../shared/run_tokens.ts";
import { answers } from "./calls.ts";
import { addRoutes } from "./routes.ts";

export const PART = "files";

export class Files {
  readonly needs: DocsNeeds;
  readonly agents: AgentCalls | null;
  readonly now: () => number;

  constructor(o: {
    apps: AppsAsked;
    agents: AgentCalls | null;
    now: () => number;
    jobs: Jobs;
    reuseRunChecks?: () => boolean;
    there?: DocsNeeds["there"];
  }) {
    const apps = o.apps;
    this.needs = {
      guard: (gatherer, channel, file) => apps.guard(gatherer, channel, file),
      request: (app, method, rest, query) => apps.request(app, null, method, rest, query, Buffer.alloc(0)),
      jobs: o.jobs,
      runs: RunTokens.asking(o.agents, o.reuseRunChecks),
      ...(o.there ? { there: o.there } : {}), // (32.4c: an instance on another machine's reads, made there)
    };
    this.agents = o.agents;
    this.now = o.now;
  }

  /** Its answers registered with the gate, its routes with connections/http/. */
  register(gate: Calls, routes: Routes): void {
    gate.answer(PART, answers(this.needs, this.agents, this.now));
    addRoutes(routes, this.needs);
  }
}

export { HeadlessFilesPanel } from "./headless_panel.ts";
