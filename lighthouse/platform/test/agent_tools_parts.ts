// The fake parts of the tools agents are given (agents/tools.ts), shared by agent_tools.test.ts (the apps' tools,
// connections/mcp/agent_routes.ts) and actor_tools.test.ts (what agents ask of one another): apps, their instances,
// the sessions, relationships/' serving.ts on fakes, an app's tool called and an agent call asked, each kept.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseManifest, type Manifest } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import { executorsOf, forAgents, isExecutorTool } from "../src/apps/for_agents.ts";
import { AGENT_CALLS } from "../src/connections/services/agent_service.ts";
import { Serving, type ServingParts } from "../src/relationships/access/serving.ts";
import type { Caller, Instance, ToolResult } from "../src/interfaces/apps.ts";
import type { AgentCallsDefined, AgentToolsParts, Row, RunCheck } from "../src/interfaces/agents.ts";
import type { Req } from "../src/interfaces/http.ts";

export const json = (v: unknown) => Buffer.from(JSON.stringify(v));

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
/** (1.13) Chat's manifest as Lighthouse ships it: an app for every agent, its words how Chat shows an agent's replies, and
 * chat_say, a tool with no response. */
export const LIGHTHOUSE_APP = parseManifest(
  parseToml(fs.readFileSync(path.join(ROOT, "apps", "lighthouse", "app.toml"), "utf8")) as Record<string, unknown>,
);
export const CHAT_APP = parseManifest(
  parseToml(fs.readFileSync(path.join(ROOT, "apps", "chat", "app.toml"), "utf8")) as Record<string, unknown>,
);

export const app = (name: string, more: Record<string, unknown> = {}) =>
  ({
    name,
    label: name[0].toUpperCase() + name.slice(1),
    description: `${name}'s`,
    instructions: `Use ${name}.`,
    access: "task",
    slot: "panel",
    tools: [
      {
        name: "add",
        description: "Add.",
        input_schema: { type: "object", properties: {} },
        handled_by: "backend",
        respond: true,
        reply: "Done.",
      },
    ],
    agent: { offered: false, name: "" },
    capabilities: { edit_guard: false },
    links: [],
    ...more,
  }) as unknown as Manifest;

export const inst = (id: string, appName: string, more: Partial<Instance> = {}): Instance => ({
  id,
  app: appName,
  gatherer: "g",
  folder: "/w",
  title: "",
  data: {},
  name: "",
  ...more,
});

export function parts(
  o: {
    apps?: Manifest[];
    rows?: Row[];
    /** what each session may use, by its id -- or, a function, by its row as the tools decide by it (its role, its
     * `lead`: relationships/' access.ts's `why`) */
    usable?: Record<string, [Instance, string][]> | ((row: Row) => [Instance, string][]);
    reusable?: Record<string, Instance>;
    executorWindows?: Instance[];
    agentCalls?: AgentCallsDefined;
    /** what the agent service answers a call (op, its arguments, its signal): a value, or an error thrown */
    answers?: (op: string, args: Record<string, unknown>, signal?: AbortSignal) => unknown;
    /** (step 26) the leads, by session id: their rows marked `lead`, as relationships/ marks them */
    leads?: string[];
    /** (1.14) what a test does while an app's call is being answered (its caller, its app): the call's id still held */
    during?: (caller: Caller, app: string) => Promise<void>;
    /** (2026-12-15) apps only another Lighthouse instance hosts (`only`), where they run (`hosts`), whose each instance
     * is (`owners`, by id), and the instances open besides b1 and b2 (`open`): as serving.ts reads them of its host */
    there?: {
      only: string[];
      hosts?: { name: string; machine: string }[];
      owners?: Record<string, { name: string; machine: string }>;
      open?: Instance[];
    };
  } = {},
) {
  const calls: [string, string, string, Record<string, unknown>, Caller, boolean][] = [];
  const asked: [string, Record<string, unknown>][] = [];
  const opened: string[] = [];
  const apps = new Map((o.apps ?? [app("book"), app("notes", { access: "group" })]).map((m) => [m.name, m]));
  const executorWindows = o.executorWindows;
  const sp: ServingParts = {
    usable: async (row, which = null) =>
      (typeof o.usable === "function" ? o.usable(row) : (o.usable?.[String(row.session_id)] ?? [])).filter(
        ([i]) => i.gatherer === row.gatherer && (which === null || i.app === which),
      ),
    shown: (i) => `${apps.get(i.app)?.label} (id ${i.id})`,
    instancesOf: async (g, a) =>
      [inst("b1", "book"), inst("b2", "book"), ...(o.there?.open ?? [])].filter(
        (i) => i.gatherer === g && (a === null || i.app === a),
      ),
    reusable: async (_g, a, folder) => o.reusable?.[`${a} ${folder}`] ?? null,
    open: async (a, _g, folder, _args, by) => {
      opened.push(`${a} ${folder} ${by}`);
      return inst("n9", a, { folder });
    },
    onTask: (m) => (m.name === "book" ? "join" : "no"),
    host: () =>
      executorWindows === undefined && !o.there
        ? null
        : ({
            app: (name: string) => apps.get(name) ?? null,
            held: (id: string) => (executorWindows ?? []).find((window) => window.id === id),
            heldOf: (group: string) =>
              (executorWindows ?? []).filter((window) => window.gatherer === group).map((window) => [window, []]),
            // (2026-12-15) where an instance, or an app only another Lighthouse instance hosts, runs
            elsewhere: (id: string) => o.there?.owners?.[id] ?? null,
            hostedBy: (name: string) => (o.there?.only.includes(name) ? (o.there?.hosts ?? []) : []),
          } as unknown as ReturnType<ServingParts["host"]>),
    tasksOf: () => ({ tasks: [], tasked: {} }),
    link: async () => true,
  };
  const serving = new Serving(sp);
  const firstParty = (m: Manifest) => ["settings", "chat", "lighthouse"].includes(m.name);
  const p: AgentToolsParts & { sessions(): Promise<Row[]> } = {
    ...sp, // (usable, shown: the tools' too)
    sessions: async () => o.rows ?? [], // (agent_routes.ts's)
    forAgents: () => forAgents(apps, firstParty),
    executors: () => executorsOf(apps),
    isExecutorTool: (name) => isExecutorTool(name, executorsOf(apps)),
    call: async (a, i, tool, args, caller, all): Promise<ToolResult> => {
      calls.push([a, i.id, tool, args, caller, all]);
      if (o.during) await o.during(caller, a);
      return { content: [{ type: "text", text: `${a}_${tool} on ${i.id}` }], isError: false };
    },
    tasks: () => ({ tasks: [{ id: 1, name: "" }], tasked: { c1: 1, c2: 1, "app:b1": 1, c3: 2 } }),
    treeText: async (actor, where) => {
      if (where === "nope") throw Object.assign(new Error(`no folder "nope"`), { name: "ValueError" });
      return `${actor} at ${where || "here"}`;
    },
    offered: (on, gatherer, channels, head) => serving.offered(on, gatherer, channels, head),
    resolve: (on, row, name, given) => serving.resolve(on, row, name, given),
    executorApp: (executors, row) => serving.executorApp(executors, row),
    machine: (executors, row, name, given, assignedOnly) => serving.machine(executors, row, name, given, assignedOnly),
    agentCalls: () => o.agentCalls ?? AGENT_CALLS,
    marked: (row) => ((o.leads ?? []).includes(String(row.session_id)) ? { ...row, lead: true } : row),
    ask: async (op, args, signal) => {
      asked.push([op, args]);
      return o.answers ? o.answers(op, args, signal) : { asked: op };
    },
  };
  return { p, calls, opened, asked };
}

export const ROWS: Row[] = [
  { session_id: "c1", gatherer: "g", cwd: "/w", harness: "claude" },
  { session_id: "c2", started_as: "tmp-2", gatherer: "g", cwd: "/w", harness: "codex" },
  { session_id: "lead", gatherer: "g", cwd: "/w", harness: "claude", role: "coordinator" },
];
export const text = (r: ToolResult) => (r.content[0] as { text: string }).text;

/** A run check that lets every call through, as for agents whose runs were given no token (from before step 32.2b):
 * the routes' tests that are not about tokens (run_tokens.test.ts is). */
export const OPEN_RUNS: RunCheck = { check: async () => undefined, forget: () => undefined };

export const req = (path: string, body: unknown, actor = "", query: Record<string, string> = {}): Req => ({
  method: "POST",
  path,
  query,
  headers: {},
  params: { actor },
  body: Buffer.isBuffer(body) ? body : json(body),
  port: 0,
  client: "127.0.0.1",
});
