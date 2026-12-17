// What an agent is told of the apps (moved from the tool gateway's tools.ts, DESIGN.md "Step 15b", step 4): the
// apps' MCP server's instructions (Claude Code adds them to its system prompt), `lighthouse apps`'s words for a harness
// given no MCP server, and the platform's own tools (AG_TOOLS: galaxia_exec, a program that calls the agent's tools:
// exec.ts; galaxia_running, galaxia_output and galaxia_kill, the agent's own programs and commands still running, what
// one printed, and one stopped). The tools for the apps themselves -- apps_list, apps_help, apps_mine, apps_call, platform_ls -- are the
// galaxia app's (apps/galaxia, step 37.2), which asks the platform what they show (for_apps.ts). How Chat shows an agent's replies, and chat_say for a message to the user before a
// turn's last one, are Chat's own (apps/chat/app.toml: its instructions, and its tool with no response, 1.13). Each a function of the apps an agent may be told of (apps/'
// forAgents); agents/tools.ts gives them to agents. And what an agent is told of a call of the agent layer's cut short
// (`waitedMost`: agents/actor_tools.ts's long calls) -- the rest of those tools' words are the agent layer's own
// (agent_api.json's `for_agents`).
import { ALL, paneHref, told, type Manifest } from "@galaxia/protocol";
import type { ListedTool } from "../interfaces/agents.ts";
import { EXEC, KILL, OUTPUT, RUNNING } from "./exec.ts";
import { TIMER_TOOL } from "./timers.ts";
import { APP_DISCOVERY, appSkill, CLI_SKILL, COORDINATION_DISCOVERY, COORDINATION_SKILL } from "./skills.ts";

export const TASK = "task";
export const GROUP = "group";
/** The executor's tools a galaxia_exec program uses most, with their arguments (its own tool list has none of them by
 * name): each tool's first arguments in the order its function takes them (required, then optional, each in
 * apps/executor/app.toml's order: exec.test.ts checks), an optional one after "=". */
export const MACHINE_CALLS =
  "run(command, cwd=, env=, timeout=, background=) -> {output, code}, read(path, offset=, length=, line=, count=) -> " +
  "{content, sha256, ...}, write(path, content, encoding=, if_sha256=), edit(path, edits) -> {replaced}, " +
  "list(path=) -> {entries}, grep(pattern, path=, glob=, ignore_case=, files=) -> {matches: [{path, line, text}]}, " +
  "glob(pattern, path=) -> {files}";

export const ABOUT =
  "The apps of this platform: each a panel the user may have open beside your conversation. What you do in one, " +
  "the user sees there; what the user does there, you are told as a message from its stream. You may use every " +
  "app instance open in your group, and each call is checked when you make it. When an open app does what you " +
  "are asked -- a page in a Browser, a message in Slack, an email, a note -- do it through that app, where the " +
  "user sees it, not around it: apps_mine lists what is open. Your own tools stay for what no open app does, and " +
  "for files, which you edit as before. An app's tools are named <app>_<tool>. A call goes to your own app's " +
  "instance if an app made you, else to the one open in your group; give `instance` when several are open, and " +
  "one is opened for you where none is. For the apps themselves: apps_list (every app installed, and who may use " +
  "it), apps_help (an app's instructions and tools), apps_mine (the instances you may use now, and why), " +
  "apps_open (open a separate app instance when its instance policy allows it), " +
  "apps_call (a tool of an app you were not given by name: one opened after you started) " +
  "and platform_ls (the platform's folders, agents and apps, walked like a directory). Your harness " +
  "may show these tools, and the apps', with a prefix for this server (mcp__ag-apps__apps_list). To point the user " +
  'to an app -- "sign in in this Browser" -- link it in your reply, `[its name](ag://<app>?instance=<its id>)`, ' +
  "the link apps_mine and platform_ls give each instance: a click shows it. Every link you write to an app, or to " +
  "something in one, names its instance so (`?instance=<its id>`, before any #), or asks for a new one on a machine " +
  "(`?new=1&machine=<machine>`: `local`, where you run, or a Lighthouse or machine by its name): a click on a link " +
  "that names neither opens nothing. A folder of the list likewise, " +
  "`[its name](ag://platform/folder/<its path>)`, the link agents_folders and platform_ls give each folder.";
export const CLI =
  "Run them in your shell, where they reach the platform on this machine: `lighthouse apps list`, `lighthouse apps help <app>`, " +
  "`lighthouse apps mine`, `lighthouse apps call <app>_<tool> '<JSON arguments>' [--instance ID]` and `lighthouse ls [path]`.";
/** How a harness given no MCP server reaches the apps from its own Python (galaxia/cli/pylib/agapps.py). On PYTHONPATH
 * in the harness's own shell alone (launching.py's `with_pylib`): such a harness has no machine part, so its commands
 * run there even where it is given an executor. A command an executor runs (galaxia.machine.run, Claude Code's or
 * Codex's own commands sent there) has no agapps -- where `lighthouse apps help` shows this to one of those, it says so. */
export const PYTHON =
  "From Python -- to loop over an app's tools, or keep what they return out of your context -- `import agapps` " +
  "(on PYTHONPATH in your harness's own shell, not in a command an executor runs: there, use galaxia_exec): " +
  '`agapps.app("<app>").<tool>(...)` calls <app>_<tool>, checked as any call is, and returns its text, or its JSON ' +
  "parsed; `help(agapps)` says the rest.";
/** (step 33) What an agent given the apps' MCP server is told of galaxia_exec, in PYTHON's place. */
export const PROGRAMS =
  "To call several tools in one step -- a loop, a filter, results combined -- write a Python program for " +
  `${EXEC}. It runs in a sandbox that exists only for that run and reaches nothing but your tools: in it, ` +
  '`galaxia.app("<app>").<tool>(...)` calls an app\'s tool, `galaxia.machine.<tool>(...)` acts on your machine ' +
  "(run, read, write, ...) through your executor, and `galaxia.agents` reaches the other agents; " +
  "`galaxia.tools()` lists them, and `help()` of one says what it takes. Nothing is kept between runs: to keep " +
  "something, write it to your machine with `galaxia.machine.write`. Only what the program prints comes back to " +
  "you; the user sees its calls in Chat once it ends.";
/** Chat's name: its words are told before the list of apps (`instructions`). */
export const CHAT = "chat";
/** Where an agent is given skills, not the apps' tools by name: how its program calls chat_say, which Chat's words name. */
export const CHAT_SAY_IN_PROGRAM =
  "Here chat_say is galaxia.say(text, type) in a galaxia_exec program, which the user sees when the program ends.";
export const LEAD = "Install, uninstall or update an app only when the user asks you to.";
export const WHO: Readonly<Record<string, string>> = {
  [TASK]: "every agent of the group",
  [GROUP]: "every agent of the group",
  [ALL]: "every agent",
};

/** galaxia_exec's description. `machine`: its programs reach the agent's machine through its executor (galaxia.machine);
 * false for an agent that keeps its harness's own tools for commands and files (`[agents] machine_tools = "native"`, its
 * executor on its own machine: DESIGN.md, "Step 33", 33.6), whose programs have none. */
export function execDescription(machine = true): string {
  return (
    "Run a Python program that calls your tools: loops, conditions, filtering and combining results, with no " +
    "round trip to you between calls -- only what it prints comes back. Give it a description, a few words for " +
    "the user in the active voice ('Read the test files'): Chat shows it as the program's line. It runs in a " +
    "sandbox that exists only for that run: it can't reach files, the network or commands itself, and nothing is " +
    "kept between runs. Your files are not in it: open, os and pathlib see only the program's own empty folder, " +
    "and raise for anything else (galaxia.NotHere where a walk or a glob would find nothing)" +
    (machine ? " -- read, list and search your files with galaxia.machine. " : ": use your own tools for them. ") +
    '`galaxia` is already loaded (import galaxia works too). In it, galaxia.app("<app>").<tool>(...) calls an ' +
    "app's tool -- your tool <app>_<tool>, its arguments as a Python function's: by position (required ones " +
    "first, then the rest, as help() lists them) or by name -- " +
    'galaxia.agents.<call>(...) one of your agents_<call> tools, galaxia.call("<tool name>", {...}) any tool by ' +
    (machine
      ? "its name, and " +
        `galaxia.machine.<tool>(...) acts on your machine through your executor: ${MACHINE_CALLS}. ` +
        "read with line= and count= gives those lines numbered (N<tab>text) and the file's total. edit makes several " +
        "replacements in a file in one call: its edits [(old, new), ...] in order, each old where it is once (or {old, " +
        "new, all}), all of them or none; where old is not there as written, a loose match leaving aside line endings, " +
        "spaces at a line's end and typographic quotes or dashes (never indentation) takes it, and says so. grep takes " +
        "type= (py, ts, md, ...), context= (or before=, after=), count=, multiline=, hidden= and skip=. run takes " +
        "tty=True for a program that wants a terminal (input types its keys). galaxia.machine.sh(command, " +
        "description=) runs a command and prints what it printed, with its exit code where it failed, for you to read. "
      : "its name. ") +
    "galaxia.tools() lists every tool's name, help(galaxia.app(\"<app>\")) an app's, and help() of one what it " +
    "takes. Each call is checked as your own; a refused or failed one raises galaxia.ToolError. A result is the " +
    "tool's text, parsed where it is JSON. " +
    (machine
      ? "To keep something for a later run, write it to your machine with " +
        "galaxia.machine.write. Give each galaxia.machine.run a description= for the user, a few words in the active " +
        "voice ('Run the tests'): Chat shows it as the command's line. A command run with background=True, or one " +
        "still running when its timeout passes, runs on and answers its id: give it waited_on=True if you need its " +
        "result (tests, a build), even if you end your turn meanwhile, False only if it is meant to keep running " +
        "after your work is done (a server, a watcher). You are told in your conversation when it ends, so don't poll " +
        "for it; galaxia.machine.output(id) reads what it printed. Don't wait inside a program either (a loop that " +
        "sleeps and checks): start what you wait for with background=True, waited_on=True instead. "
      : "A program runs no command and touches no file of your machine: do that with your own tools. ") +
    "A program runs " +
    "until it ends or its timeout passes, even where your harness stops waiting for it (Claude Code moves a call " +
    `past 120 s to the background): ${RUNNING} lists your programs and commands still running, ${OUTPUT} reads ` +
    `what one printed, ${KILL} stops one. galaxia.answer_now() answers this call at once with what the program ` +
    "printed so far, and the program runs on as your background task: you are told when it ends, with what it " +
    "printed after -- for a long program whose first results you can use now; then galaxia.notify(text) tells you " +
    "something while it runs on, waking you if your turn is over (once a minute at most: notes within a minute " +
    "come together). " +
    (machine
      ? "galaxia.show(path) shows you an image (PNG, JPEG, GIF, WebP) on your machine: it " +
        "comes back with what the program printed. "
      : "") +
    "galaxia.say(text, type) is chat_say: the user sees its message in " +
    "Chat when the program ends, beside the program's calls -- don't repeat it yourself."
  );
}

/** The platform's own tool: galaxia_exec (the tools for the apps themselves -- apps_list, apps_help, apps_mine,
 * apps_call, platform_ls -- are the galaxia app's since step 37.2: apps/galaxia). */
export const AG_TOOLS: readonly ListedTool[] = [
  {
    name: EXEC,
    inputSchema: {
      type: "object",
      required: ["code"],
      properties: {
        code: { type: "string", description: "The Python program: the standard library, and `galaxia`." },
        description: {
          type: "string",
          description:
            "What the program does, in a few words for the user, in the active voice ('Read the test files'): " +
            "Chat shows it as the program's line. Never given to the program.",
        },
        timeout: {
          type: "number",
          description:
            "Seconds it may run: 120 by default, 600 at most. It runs that long even where you stop waiting.",
        },
      },
    },
    description: execDescription(),
  },
  {
    name: RUNNING,
    inputSchema: { type: "object", properties: {} },
    description:
      `Your programs (${EXEC}) and the commands you started on your machine (through your executor) that are still ` +
      "running, as JSON: each program's id, description, seconds it has run, its timeout, the calls it made, its " +
      "latest and whether it is waiting on one now; each command's id, command line, folder, seconds it has run, " +
      `whether it runs in the background, and the call that started it. Only yours. ${OUTPUT} reads what one ` +
      `printed, ${KILL} stops one by its id.`,
  },
  {
    name: OUTPUT,
    inputSchema: {
      type: "object",
      required: ["id"],
      properties: {
        id: { type: "string", description: `A program's or a command's id, as ${RUNNING} lists it.` },
        after: { type: "number", description: "Where to read from: 0, or the `next` it answered before." },
        wait: { type: "number", description: "Seconds to wait for something new while it runs, 60 at most." },
      },
    },
    description:
      `What one of your programs or commands printed, from \`after\` on, 30,000 characters at most: {output, next, ` +
      "running} -- read on from `next`. A program's " +
      "for a while after it ended too. Only yours. You are told when one you left running ends, so don't poll.",
  },
  {
    name: KILL,
    inputSchema: {
      type: "object",
      required: ["id"],
      properties: { id: { type: "string", description: `A program's or a command's id, as ${RUNNING} lists it.` } },
    },
    description:
      `Stop one of your programs or commands still running, by its id (${RUNNING} lists them). A program is stopped ` +
      `as Esc stops it -- its call answers with what it printed and '(stopped: ${KILL})', and a command it was ` +
      "running is stopped with it; a command, its whole process group. Only yours: any other id is refused.",
  },
  TIMER_TOOL,
];
export const AG_TOOL_NAMES: readonly string[] = AG_TOOLS.map((t) => t.name);

/** A call's tool as agents call it: an agent call's (actors_*) agents_* (actor_tools.ts's agentToolName). */
const asTool = (name: string): string => name.replace(/^actors_/, "agents_");

/** What an agent is told after a long call's answer (`name`: actors_wait, its tool agents_wait) where one tool call of
 * it waited the most one waits (`most` seconds) and an agent is not done yet. */
export function waitedMost(call: string, most: number): string {
  const name = asTool(call);
  return `(One call of ${name} waits ${most} s at most. To wait longer for those not done, call ${name} again.)`;
}

/** (37.3a) A long call ended before its time by Lighthouse stopping or restarting under it (tools.ts's `drain`; the agent
 * service's graceful stop), each actor where it was then: what to do -- the same call again in a few seconds, not at
 * once: Lighthouse is still restarting then, and refuses it as not done (`restarting`). */
export function cutShort(call: string): string {
  const name = asTool(call);
  return (
    `(Cut short: Lighthouse restarted while ${name} waited. Lighthouse takes a few seconds to come back: wait a few ` +
    `seconds, not calling at once, then call ${name} again to wait on those not done.)`
  );
}

/** (37.3b) A call of an app's tool whose app restarted before doing anything for it (flights.ts): never begun. */
export function appRestarted(name: string): string {
  return `${name}: not done -- its app restarted. Call it again in a few seconds.`;
}

/** (37.3b) A call of an app's tool whose app restarted once it had done something for it (flights.ts). */
export function appUnknown(name: string): string {
  return (
    `${name}: its app restarted while this call was under way, and whether it was done is not known. Check before ` +
    "doing it again (a watch: agents_watches lists yours)."
  );
}

/** The link to instance `i`'s pane (`ag://<app>?instance=<id>`), ready for an agent to point the user to it (ABOUT):
 * an app with a panel's, of `apps` (those agents are told of); else null. */
export function paneOf(apps: readonly Manifest[], i: { app: string; id: string }): string | null {
  return apps.some((m) => m.name === i.app && m.panel) ? paneHref(i.app, i.id) : null;
}

/** (37.3a) A call still under way when the platform's stop could wait no longer (drain.ts): it may have been done. */
export function unknown(call: string): string {
  const name = asTool(call);
  return (
    `${name}: Lighthouse restarted while this call was under way, and whether it was done is not known. Check before ` +
    "doing it again (a message: agents_show of whom you sent it to says what it was asked last)."
  );
}

/** (37.3a) A call refused while the platform stops (tools.ts's `drain`): never begun. */
export function restarting(name: string): string {
  return `${name}: not done -- Lighthouse is restarting. Call it again in a few seconds.`;
}

/** What an agent is told of a call of a tool it isn't given now: one it was given when its session started, its app
 * uninstalled (or updated without it) since -- the agent's list of tools is only read again then. `apps`: those an
 * agent is told of (apps/' forAgents). */
export function gone(name: string, apps: readonly Manifest[]): string {
  const names = apps.map((m) => m.name);
  return (
    `${name}: no such tool now. Its app was uninstalled, or changed, after your session started; the apps ` +
    `installed now: ${names.join(", ") || "none"}.`
  );
}

/** What an agent given an app's skill is told of the app in the app's place. */
const skillLine = (m: Manifest): string =>
  "Use the galaxia-" + appSkill(m.name) + " skill when you work with " + m.label + ".";

/** What every agent is told of the apps (`apps`: apps/' forAgents): how they are used, every app installed and who may
 * use it, and the own words of the "group" apps and of those for every agent ("all": Chat's, how it shows the agent's
 * replies and its chat_say: before the list of apps, beside its skill where one is made), each under its name -- for `head`, the gatherer's own agent, every app's. `cli`: with how
 * to reach them through `lighthouse apps`, for a harness given no MCP server. With no app on yet, how they are used alone. */
/** What a launch given the apps' tools by name (Codex's direct mode) is told in place of each app's own words. */
export const ON_DEMAND =
  "Before you first use an app, read its instructions with apps_help (its name as listed above): what it is for, " +
  "its tools and how to call them. They are not repeated here.";

export function instructions(
  apps: readonly Manifest[],
  cli = false,
  head = false,
  skillNames: readonly string[] = [],
  direct = false,
): string {
  const intro = direct
    ? ABOUT
    : skillNames.includes(CLI_SKILL)
      ? APP_DISCOVERY +
        " Use the galaxia-cli skill for platform workflows when available. Use galaxia.say in a program for progress in Chat."
      : ABOUT + (cli ? " " + CLI + " " + PYTHON : " " + PROGRAMS);
  const parts = [intro + (head ? " " + LEAD : "")];
  if (skillNames.includes(COORDINATION_SKILL))
    parts.push(COORDINATION_DISCOVERY + " Use the galaxia-coordination skill for more workflows when available.");
  if (skillNames.length)
    parts.push(
      "If your harness lists a skill's SKILL.md path, you can read it with galaxia.machine.read in galaxia_exec. You can discover and call tools in a program even when native skills are unavailable.",
    );
  if (!apps.length) return parts.join("\n\n");
  // Chat's words -- how the agent's replies are drawn, and chat_say -- before the list of apps, which grows with what
  // is installed: a harness that keeps only the start of a server's instructions (Claude Code: 4,096 characters) keeps
  // them. Where skills are made (no tool is listed by name then), chat_say named as a program calls it, and Chat's skill.
  const chat = apps.find((m) => m.name === CHAT);
  if (chat) {
    const skill = skillNames.includes(appSkill(chat.name)) ? skillLine(chat) : "";
    const words = [told(chat).trim(), skillNames.length ? CHAT_SAY_IN_PROGRAM : "", skill].filter((w) => w);
    parts.push(`## ${chat.label} (${chat.name})\n` + words.join("\n\n"));
  }
  parts.push(
    "Installed:\n" +
      apps.map((m) => `- ${m.label} (${m.name}): ${m.description || m.label} -- used by ${WHO[m.access]}`).join("\n"),
  );
  // (a launch given the apps' tools by name -- Codex's direct mode -- has no skills to hold each app's words: they are
  // apps_help's to give, as the agent first needs them, not every model call's -- all of them were ~13k tokens a call)
  if (direct) return [...parts, ON_DEMAND].join("\n\n");
  for (const m of apps)
    if (m !== chat && (skillNames.includes(appSkill(m.name)) || m.access === GROUP || m.access === ALL || head)) {
      const about = skillNames.includes(appSkill(m.name)) ? skillLine(m) : (told(m) || m.description).trim();
      parts.push(about ? `## ${m.label} (${m.name})\n${about}` : `## ${m.label} (${m.name})`);
    }
  return parts.join("\n\n");
}
