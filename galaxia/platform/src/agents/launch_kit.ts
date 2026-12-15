import { told } from "@galaxia/protocol";
import { actorOf, APPS_SERVER, channelsOf, coordinatesGroup, type LaunchKit, type Row } from "../interfaces/agents.ts";
import { nowWorded, SKILL_PREFIX } from "../shared/names_now.ts";
import { textOf } from "../shared/text.ts";
import { EXEC } from "./exec.ts";
import { toolSkills, appSkill } from "./skills.ts";
import { ABOUT, AG_TOOLS, CLI, TASK } from "./told.ts";
import type { AgentTools } from "./tools.ts";

/** a Hook's `when`: before each of the harness's own file edits (galaxia/agents/model/ports.py's EDIT) */
export const EDIT = "edit";

const NONE = (): LaunchKit => ({ tools: [], hooks: [], instructions: "", pollers: [] });

/** urllib.parse.urlencode's form of a query: quote_plus of each key and value (letters, digits and `_.-~` kept, a
 * space a "+", every other byte of its UTF-8 %XX). */
export function urlencode(pairs: Record<string, string>): string {
  const q = (s: string) =>
    [...Buffer.from(s, "utf8")]
      .map((b) =>
        /[A-Za-z0-9_.\-~]/.test(String.fromCharCode(b))
          ? String.fromCharCode(b)
          : b === 0x20
            ? "+"
            : `%${b.toString(16).toUpperCase().padStart(2, "0")}`,
      )
      .join("");
  return Object.entries(pairs)
    .map(([k, v]) => `${q(k)}=${q(v)}`)
    .join("&");
}

/** What the session `s` (a row of sessions' table) is given for the apps at launch -- by the names an agent launched
 * since the rename to Lighthouse has (shared/names_now.ts: only a launch of now asks for its kit) -- which the agent
 * layer makes its
 * harness's options of: the apps' MCP server, at /mcp/<actor> -- what it is told instead, where its harness takes
 * none: how to reach them through `lighthouse apps`; as its instructions, the "task" apps' it may use one of now (a
 * gatherer agent, which has instructions of its own, is not given them as its own); for one asking `edit_guard`, the
 * guard on its harness's own edit tools: an EDIT hook whose url is /api/apps/guard, which the agent layer runs as its
 * harness takes one. Nothing when no app is installed. (What a harness takes of it -- none of it, for one the agent
 * layer has no rules for -- is the agent layer's to say.) */
export async function launchKit(
  host: Pick<AgentTools, "origin" | "executor" | "on" | "agentCalls" | "offered" | "programs" | "instructions">,
  s: Row,
): Promise<LaunchKit> {
  const gatherer = textOf(s.gatherer);
  if (!host.origin || !gatherer) return NONE();
  const executor = await host.executor(s);
  if (!host.on().length && executor === null && !host.agentCalls().length) return NONE();
  const channels = channelsOf(s);
  const head = coordinatesGroup(s);
  const offered = await host.offered(gatherer, channels, head);
  const mine = head ? [] : offered.filter((m) => m.access === TASK);
  const skills = (await host.programs.available())
    ? Object.fromEntries(
        Object.entries(
          toolSkills(
            offered,
            host.agentCalls().length > 0,
            [ABOUT, CLI, AG_TOOLS.find((t) => t.name === EXEC)?.description].filter(Boolean).join("\n\n"),
          ),
        ).map(([name, text]) => [nowWorded(name), nowWorded(text)]),
      )
    : null;
  const server = {
    name: APPS_SERVER,
    url: `${host.origin}/mcp/${actorOf(s)}`,
    instead: nowWorded(host.instructions(true, head)),
  };
  const hooks: LaunchKit["hooks"] = [];
  if (host.on().some((m) => m.capabilities.edit_guard)) {
    // (2026-12-10) every agent: an editor of its group, open now or later, holds its edits (apps/' `guard`)
    const q = urlencode({ gatherer, channel: channels[0] });
    hooks.push({ when: EDIT, url: `${host.origin}/api/apps/guard?${q}`, command: "" });
  }
  return {
    tools: [server],
    hooks,
    instructions: nowWorded(
      mine
        .map((m) => told(m).trim())
        .filter((t) => t)
        .join("\n\n"),
    ),
    pollers: [],
    ...(skills
      ? {
          skills,
          skill_instructions: nowWorded(
            mine
              .filter((m) => !Object.hasOwn(skills, SKILL_PREFIX + appSkill(m.name)))
              .map((m) => told(m).trim())
              .filter(Boolean)
              .join("\n\n"),
          ),
        }
      : {}),
    ...(executor !== null ? { executor } : {}),
  };
}
