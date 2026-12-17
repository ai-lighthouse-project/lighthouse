import type { Manifest } from "@lighthouse/protocol";

export const COORDINATION_SKILL = "coordination";
export const CLI_SKILL = "cli";
/** A skill's name: the platform's skills' prefix. */
export const SKILL_PREFIX = "lighthouse-";

export function appSkill(app: string): string {
  if (app === "notes") return app;
  const slug = app.replaceAll("_", "-");
  return /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug) ? "app-" + slug : "appx-" + Buffer.from(app).toString("hex");
}

function skill(key: string, description: string, body: string): [string, string] {
  const name = SKILL_PREFIX + key;
  return [
    name,
    ["---", "name: " + name, "description: " + JSON.stringify(description), "---", "", body, ""].join("\n"),
  ];
}

export const APP_DISCOVERY =
  "Use lighthouse_exec to run Lighthouse tools. In a program, use lighthouse.tools() to list operations and " +
  'print(lighthouse.call("apps_list", {})) to find apps. Use print(lighthouse.call("apps_help", {"app": "APP_NAME"})) ' +
  'to get an app’s instructions and tools, then call them with lighthouse.app("APP_NAME").';

export const COORDINATION_DISCOVERY =
  "In lighthouse_exec, help(lighthouse.agents) shows the agent tools. Use lighthouse.agents.list() to find an agent and " +
  'lighthouse.agents.send(ref="agent id", text="message") to message it.';

export function toolSkills(
  apps: readonly Manifest[],
  coordination: boolean,
  platformGuide: string,
): Record<string, string> {
  const entries = [
    skill(
      CLI_SKILL,
      "Discover Lighthouse apps and instances, navigate folders, or run a Python program that calls Lighthouse tools and the machine executor.",
      [
        platformGuide,
        'Use lighthouse_exec with a short description. The program can discover available tools with lighthouse.tools(). Use help(lighthouse.app("lighthouse")) for app discovery and folder operations, help(lighthouse.machine) for its executor, or help(lighthouse.agents) for agents.',
        "Use lighthouse.call(name, arguments) to call a tool by its full name. Use print to return results. For progress in Chat, use lighthouse.say(text, type).",
        "For agent commands in a shell, use lighthouse agents --help.",
      ].join("\n\n"),
    ),
  ];
  if (coordination) {
    entries.push(
      skill(
        COORDINATION_SKILL,
        "Find and message Lighthouse agents, coordinate overlapping work, delegate authorized tasks, and wait for or watch another agent.",
        [
          "Use lighthouse_exec. In the program, help(lighthouse.agents) lists agent operations and their arguments. Use lighthouse.agents.list, .show, or .who to identify an agent or check its work.",
          'Send an identified agent a message with lighthouse.agents.send(ref="agent id", text="message"). Where a shell is available, the equivalent is lighthouse agents send <agent> "<message>". Return the action result when the user needs confirmation.',
          'If work conflicts, stop touching the overlap and call lighthouse.agents.send(ref="coordinator", text="the conflict and how you found it", with_agents=["other agent id"]). If there is no shared coordinator, tell the user what overlaps and give the other agent ID.',
          "For authorized delegation, use lighthouse.agents.new. Give a subagent its task and context because it does not see this conversation. Use lighthouse.agents.when for completion notifications, or lighthouse.agents.wait when a reply is needed before proceeding. Use stay=True for ongoing follow-ups. When delegated work makes you a coordinator, follow through until the subagents are done. Close a subagent you kept open or stopped early when it is done, unless the user interacted with it. Use the returned agent link when naming it to the user.",
          'For agent folders and saved agents, discover the operations with help(lighthouse.app("lighthouse")).',
        ].join("\n\n"),
      ),
    );
  }
  for (const app of apps) {
    if (!app.tools.length) continue;
    const name = JSON.stringify(app.name);
    // App labels, descriptions, and instructions stay in apps_help. A native skill
    // can interpret content before showing it to the model.
    const about = "Use the Lighthouse " + app.name.replace(/[^a-z0-9]+/gi, " ") + " app and discover its tools.";
    const body =
      'Use lighthouse_exec. Start by reading the app’s guidance with print(lighthouse.call("apps_help", {"app": ' +
      name +
      "})). Call its tools with lighthouse.app(" +
      name +
      "), and use help() on that app for arguments.";
    entries.push(skill(appSkill(app.name), about, body));
  }
  return Object.fromEntries(entries);
}
