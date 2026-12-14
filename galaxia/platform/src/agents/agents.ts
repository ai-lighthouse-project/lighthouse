// AGENTS (DESIGN.md, step 15, section 2): what apps ask of agents -- an agent's pane (the `chat` capability: its
// views, a message sent, Esc, a question answered, its terminal, a file pasted, its history), the public contract's
// agents.* (list, state, send, start, ...), starts (an actor, a coordinator), settings (`config`), the harnesses and
// models offered. It writes no table: every answer is the agent layer's (AgentAPI, through connections/services/), the
// home's (overview/'s shared read, the hub a pane's stream waits on), relationships/' (who is attached, a coordinator
// started) or apps/' (an app's messages and agents of its own) -- handed in by main.ts (interfaces/agents.ts). What it
// keeps: the files pasted into a message, `<home>/uploads`.
//
//     pane.ts      the system tier's `chat` calls (apps/pane.py, agent_pane.py: agent_pane.ts)
//     calls.ts     the public contract's agents.* (apps/calls.py's rows of them)
//     starts.ts    agents.create, agents.coordinator; POST /api/sessions, /api/discard (apps/organize.py's start and
//                  coordinator, api/sessions.py)
//     config.ts    the system tier's `config` calls (apps/config.py)
//     executors.ts agents.executor: an agent's own executor moved to another machine and folder (step 25.3)
//     agent_files.ts agents.paths, agents.image_file: what is at paths on an agent's machine, a picture file there
//                  (what its Chat shows of a message's paths and pictures)
import type { AgentsParts } from "../interfaces/agents.ts";
import type { Calls as Dispatch } from "../interfaces/dispatch.ts";
import type { Routes } from "../interfaces/http.ts";
import { AgentFiles } from "./agent_files.ts";
import { Calls } from "./calls.ts";
import { answers as configAnswers } from "./config.ts";
import { answers as executorAnswers } from "./executors.ts";
export { executorParts } from "./executors.ts";
import { Pane } from "./pane/pane.ts";
import { Rest } from "./put_away.ts";
import { addRoutes, answers as startAnswers } from "./starts.ts";

export const PART = "agents";

export class Agents {
  readonly parts: AgentsParts;
  readonly pane: Pane;
  readonly calls: Calls;
  /** agents' processes put away when left unused: a saved actor's after 2 min, any other's after 30 (put_away.ts) */
  readonly putAway: Rest;

  constructor(parts: AgentsParts) {
    this.parts = parts;
    this.pane = new Pane(parts);
    this.calls = new Calls(parts, this.pane);
    this.putAway = new Rest(
      parts.agents,
      () => parts.saved(),
      () => parts.now(),
    );
  }

  /** Its answers registered with the gate, its routes with connections/http/. */
  register(gate: Dispatch, routes: Routes): void {
    gate.answer(PART, {
      ...this.calls.answers(),
      ...this.pane.answers(),
      ...startAnswers(this.parts),
      ...configAnswers(this.parts.agents),
      ...executorAnswers(this.parts),
      ...new AgentFiles(this.parts).answers(),
    });
    addRoutes(this.parts, routes, PART);
  }
}
