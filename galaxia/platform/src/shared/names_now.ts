// (RENAME.md, stage C1) What an agent launched since the rename to Lighthouse is given by the names it has now: the
// platform's tools for programs as lighthouse_exec, lighthouse_running, lighthouse_kill and lighthouse_output, a
// program's object as `lighthouse`, the platform's skills as lighthouse-<key>. Its launch says so -- its apps' MCP URL
// with `tool_names=lighthouse` (the agent layer's launch.py NAMES_QUERY) -- and so does its launch kit, which only a
// launch of now asks for. Inside, the platform keeps their names of before (agents/exec_names.ts: galaxia_exec ...): what it
// records and what an agent started before is listed, word for word, till its run ends. So the new names are given at
// the edge alone -- the tools listed and the words told (agent_routes.ts, launch_kit.ts) -- and a call by either name
// is taken as the one inside (`asBefore`).
/** The launch's word (`tool_names`) that its agent has the names of now. */
export const NAMES_NOW = "lighthouse";

/** The platform's tools for programs, by their names inside (agents/exec_names.ts's) -> their names now. */
export const NOW: Readonly<Record<string, string>> = {
  galaxia_exec: "lighthouse_exec",
  galaxia_running: "lighthouse_running",
  galaxia_kill: "lighthouse_kill",
  galaxia_output: "lighthouse_output",
  galaxia_timer: "lighthouse_timer", // (listed as a tool to a launch with no skills, and to Codex's direct mode)
};
const BEFORE: Readonly<Record<string, string>> = Object.fromEntries(Object.entries(NOW).map(([b, n]) => [n, b]));

/** A skill's name: the platform's skills' prefix now, and before. */
export const SKILL_PREFIX = "lighthouse-";
export const SKILL_PREFIX_BEFORE = "galaxia-";

/** A tool's name as the platform has it inside: one of the program tools' names now -> its name inside (any other as
 * it is). */
export const asBefore = (name: string): string => BEFORE[name] ?? name;

/** `text` (words an agent is told: a tool's description, instructions, a skill) as an agent of now reads them: the
 * program tools by their names now, a program's object `lighthouse` (`galaxia.say` -> `lighthouse.say`, `galaxia`,
 * import galaxia; not a file, galaxia.py, nor a module's path, galaxia.agents.context.jobs), and the platform's skills
 * lighthouse-<key> (not inside another name). */
export function nowWorded(text: string): string {
  return text
    .replace(/(?:(?<![\w-])|(?<=__))galaxia_(exec|running|kill|output|timer)\b/g, "lighthouse_$1") // (mcp__ag-apps__ too)
    .replace(
      /(?<![\w./-])galaxia\.(?!py\b)(?!(?:agents\.(?:context|execution|model|knowledge|service|organization|protocols|settings)|cli|core|platform|utils|sdk|testing)\.)(?=[A-Za-z_])/g,
      "lighthouse.",
    )
    .replace(/`galaxia`/g, "`lighthouse`")
    .replace(/(?<![\w.])import galaxia\b/g, "import lighthouse")
    .replace(/(?<![\w./:-])galaxia-(cli|coordination|notes|app-[a-z0-9-]+|appx-[0-9a-f]+)\b/g, "lighthouse-$1");
}

type Described = { name: string; description?: string; inputSchema?: unknown };

/** The schema `schema` with every `description` in it as `nowWorded` words it. */
function schemaNow(schema: unknown): unknown {
  if (Array.isArray(schema)) return schema.map(schemaNow);
  if (!schema || typeof schema !== "object") return schema;
  return Object.fromEntries(
    Object.entries(schema as Record<string, unknown>).map(([k, v]) => [
      k,
      k === "description" && typeof v === "string" ? nowWorded(v) : schemaNow(v),
    ]),
  );
}

/** A tool as an agent of now is listed it: by its name now, its words as `nowWorded` has them. */
export function nowNamed<T extends Described>(t: T): T {
  return {
    ...t,
    name: NOW[t.name] ?? t.name,
    ...(t.description === undefined ? {} : { description: nowWorded(t.description) }),
    ...(t.inputSchema === undefined ? {} : { inputSchema: schemaNow(t.inputSchema) as T["inputSchema"] }),
  };
}
