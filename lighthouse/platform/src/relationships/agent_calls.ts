// The agent service's calls relationships/ makes (AgentAPI, through connections/services/'s AgentCalls), each by its
// name and arguments as agent_api.json has them: who the groups are, their sessions, moves, merges and splits of
// groups, coordinator agents' scopes, `lighthouse actors`' reach. (The Python server called its AgentAPI's methods by the
// same names.)
import type { AgentCalls } from "../interfaces/services.ts";
import type { Scope } from "./tree/walk.ts";

export type Row = Record<string, unknown>;

/** StartSpec as the agent layer's dataclass has it, its defaults filled in (the wire carries every field). */
export type StartSpec = {
  group: string;
  cwd: string;
  harness?: string;
  model?: string | null;
  name?: string | null;
  permission_mode?: string;
  driver?: string;
  message?: string | null;
  role?: string | null;
  alone?: boolean;
  reserved_id?: string;
  contributions?: unknown;
};

export class Agents {
  readonly calls: AgentCalls;
  /** (step 26) a session row as relationships/ marks it (relationships.ts's `marked`: a lead's `lead`), so whatever
   * here decides by its role takes a lead for the actor it was; none set, as it is */
  marked: (row: Row) => Row = (row) => row;

  constructor(calls: AgentCalls) {
    this.calls = calls;
  }

  private call<T>(op: string, args: Record<string, unknown> = {}): Promise<T> {
    return this.calls.call(op, args) as Promise<T>;
  }

  /** Every session started from the platform (AgentAPI's `sessions`), each `marked`. */
  async sessions(): Promise<Row[]> {
    return ((await this.call<Row[]>("sessions")) ?? []).map((r) => this.marked(r));
  }

  /** The agent's session (AgentAPI's `session`), `marked`. */
  async session(agent: string): Promise<Row> {
    const row = await this.call<Row>("session", { agent });
    return row && typeof row === "object" ? this.marked(row) : row;
  }

  groupNames(): Promise<string[]> {
    return this.call("group_names");
  }

  homeAgents(): Promise<Row> {
    return this.call("home_agents");
  }

  scopes(): Promise<Record<string, Scope>> {
    return this.call("scopes");
  }

  setScope(coordinator: string, scope: Scope): Promise<unknown> {
    return this.call("set_scope", { coordinator, scope });
  }

  /** The agent closed (AgentAPI's `stop`, as the list's x closes one: a lead's subagents, a coordinator agent over
   * nothing) -- its commands stopped by the agent layer's call back (callbacks.ts's `agent_closed`). */
  stop(agent: string): Promise<unknown> {
    return this.call("stop", { agent });
  }

  /** (step 26) The running agent made a coordinator agent (`role` "coordinator": a lead, its scope this platform's to
   * set) or an ordinary one again (null): AgentAPI's `set_role`. */
  setRole(agent: string, role: string | null): Promise<unknown> {
    return this.call("set_role", { agent, role });
  }

  /** What the agent is now, as the home lists it (AgentAPI's `agent_now`): its `status` among it ("closed": closed). */
  agentNow(agent: string, group: string): Promise<Row> {
    return this.call("agent_now", { agent, group });
  }

  discard(agent: string): Promise<unknown> {
    return this.call("discard", { agent });
  }

  /** A new agent (AgentAPI's `start`) -> its id, and whether its harness has a machine part (Started's `machine`). Its
   * harness "" where none is named: the home's default (step 25). */
  start(spec: StartSpec): Promise<{ agent: string; machine?: boolean }> {
    return this.call("start", {
      spec: {
        harness: "",
        model: null,
        name: null,
        permission_mode: "auto",
        driver: "terminal",
        message: null,
        role: null,
        alone: false,
        contributions: null,
        ...spec,
      },
    });
  }

  movePlan(agents: string[], group: string, source: string | null): Promise<Row> {
    return this.call("move_plan", { agents, group, source });
  }

  move(agents: string[], group: string, source: string | null): Promise<Row> {
    return this.call("move", { agents, group, source });
  }

  splitGroup(group: string, agents: string[], into: string | null, settings = false): Promise<Row> {
    return this.call("split_group", { group, agents, into, settings });
  }

  makeGroup(name: string, asTitle: boolean): Promise<Row> {
    return this.call("make_group", { name, as_title: asTitle });
  }

  mergePlan(source: string, into: string): Promise<Row> {
    return this.call("merge_plan", { source, into });
  }

  mergeGroups(source: string, into: string): Promise<Row> {
    return this.call("merge_groups", { source, into });
  }

  actorsReach(actor: string | null): Promise<Row> {
    return this.call("actors_reach", { actor });
  }

  actorsFind(ref: string, ownable: boolean, actor: string | null): Promise<Row> {
    return this.call("actors_find", { ref, ownable, actor });
  }

  hasCalls(agent: string, group: string): Promise<boolean> {
    return this.call("has_calls", { agent, group });
  }
}
