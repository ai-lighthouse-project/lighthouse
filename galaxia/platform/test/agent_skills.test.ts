import assert from "node:assert/strict";
import { it } from "node:test";
import { Programs } from "../src/agents/exec.ts";
import { appSkill } from "../src/agents/skills.ts";
import { CHAT_SAY_IN_PROGRAM } from "../src/agents/told.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import { app, CHAT_APP, inst, OPEN_RUNS, parts, req, ROWS } from "./agent_tools_parts.ts";

it("lists only the program tools for a launch with skills, without hiding capabilities from programs", async () => {
  const { p } = parts({
    apps: [
      app("notes", { access: "group", instructions: "Read the notebook with notes_read." }),
      app("paper_news", {
        access: "group",
        label: "Manifest label marker",
        description: "Manifest description marker",
        instructions: "Read the feed. " + "!" + String.fromCharCode(96) + "command" + String.fromCharCode(96),
      }),
      app("files", { access: "group" }),
      app("book"),
    ],
    usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] },
  });
  const programs = new Programs();
  programs.available = async () => true;
  const g = new AgentTools(p, programs);
  g.origin = "http://127.0.0.1:4999";
  const kit = await g.launchKit(ROWS[0]);
  const names = Object.keys(kit.skills ?? {});
  // (a launch kit is a launch of now's: its skills by their names since the rename to Lighthouse, shared/names_now.ts)
  assert.deepEqual(names.sort(), [
    "lighthouse-app-book",
    "lighthouse-app-files",
    "lighthouse-app-paper-news",
    "lighthouse-cli",
    "lighthouse-coordination",
    "lighthouse-notes",
  ]);
  assert.match(kit.skills?.["lighthouse-notes"] ?? "", /^---\nname: lighthouse-notes\n/);
  assert.match(kit.skills?.["lighthouse-notes"] ?? "", /apps_help.*notes/);
  assert.doesNotMatch(kit.skills?.["lighthouse-notes"] ?? "", /Read the notebook/);
  assert.match(kit.skills?.["lighthouse-app-paper-news"] ?? "", /apps_help.*paper_news/);
  assert.doesNotMatch(kit.skills?.["lighthouse-app-paper-news"] ?? "", /Read the feed|Manifest.*marker|command/);
  assert.match(
    kit.skills?.["lighthouse-cli"] ?? "",
    /Use lighthouse_exec with a short description.*lighthouse\.tools\(\)/,
  );
  for (const text of Object.values(kit.skills ?? {}))
    assert.doesNotMatch(text, /galaxia_exec|galaxia\.(?!py)|galaxia-/);
  const coordination = kit.skills?.["lighthouse-coordination"] ?? "";
  assert.match(coordination, /lighthouse\.agents\.send\(ref="coordinator".*with_agents=/);
  assert.match(coordination, /authorized delegation.*lighthouse\.agents\.new/);
  assert.match(coordination, /lighthouse\.agents\.when.*lighthouse\.agents\.wait.*stay=True/);
  assert.match(coordination, /Close a subagent.*unless the user interacted with it/);
  assert.equal(kit.instructions, "Use book.");
  assert.equal(kit.skill_instructions, "");
  const routes = new AgentRoutes({ tools: g, sessions: async () => ROWS, now: Date.now, runs: OPEN_RUNS });
  const init = req(
    "/mcp/c1",
    { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-03-26" } },
    "c1",
  );
  const skillsQuery = { app_skills: names.map((name) => name.slice("lighthouse-".length)).join(",") };
  const plain = await routes.mcp(init);
  const native = await routes.mcp({ ...init, query: skillsQuery });
  assert.match(plain.body.toString(), /Read the notebook with notes_read/);
  assert.match(native.body.toString(), /Use the galaxia-notes skill/);
  assert.match(native.body.toString(), /Use the galaxia-coordination skill/);
  assert.match(native.body.toString(), /apps_help.*galaxia.agents.send/);
  assert.doesNotMatch(native.body.toString(), /Read the notebook with notes_read/);
  const list = req("/mcp/c1", { jsonrpc: "2.0", id: 2, method: "tools/list" }, "c1");
  const tools = JSON.parse((await routes.mcp({ ...list, query: skillsQuery })).body.toString()).result.tools;
  assert.deepEqual(
    tools.map((tool: { name: string }) => tool.name),
    ["galaxia_exec", "galaxia_running", "galaxia_output", "galaxia_kill"],
  );
  assert.match(tools[0].description, /apps_help.*galaxia.agents.send/);
  // a launch of now (tool_names=lighthouse): the same, by their names since the rename to Lighthouse -- each tool's
  // words, and what it is told; either name called is the same tool
  const nowQuery = { ...skillsQuery, tool_names: "lighthouse" };
  const nowTools = JSON.parse((await routes.mcp({ ...list, query: nowQuery })).body.toString()).result.tools;
  assert.deepEqual(
    nowTools.map((tool: { name: string }) => tool.name),
    ["lighthouse_exec", "lighthouse_running", "lighthouse_output", "lighthouse_kill"],
  );
  assert.match(nowTools[0].description, /apps_help.*lighthouse.agents.send/);
  assert.doesNotMatch(JSON.stringify(nowTools), /galaxia_exec|galaxia\.(?!py)/);
  const nowTold = (await routes.mcp({ ...init, query: nowQuery })).body.toString();
  assert.match(nowTold, /Use the lighthouse-notes skill/);
  assert.match(nowTold, /Use the lighthouse-coordination skill/);
  assert.doesNotMatch(nowTold, /galaxia_exec|galaxia-notes|galaxia-coordination/);
  const running = async (name: string, query: Record<string, string>) =>
    JSON.parse(
      (
        await routes.mcp({
          ...req("/mcp/c1", { jsonrpc: "2.0", id: 3, method: "tools/call", params: { name, arguments: {} } }, "c1"),
          query,
        })
      ).body.toString(),
    ).result;
  const runningNow = await running("lighthouse_running", nowQuery);
  assert.equal(runningNow.isError, false);
  assert.deepEqual(await running("galaxia_running", skillsQuery), runningNow);
  assert.ok((await g.tools("g")).some((tool) => tool.name === "notes_add"));
  const available = (await g.programTools(ROWS[0])).map((tool) => tool.name);
  assert.ok(available.includes("notes_add") && available.includes("agents_send"));
  programs.available = async () => false;
  const fallback = await g.launchKit(ROWS[0]);
  assert.equal(fallback.skills, undefined);
  assert.equal(fallback.instructions, "Use book.");
});

/** What Claude Code keeps of an MCP server's instructions: their first 4,096 characters (2.1.346 cuts the rest, marked
 * "… [truncated]"), whatever else the platform says after them. */
const KEPT = 4096;

it("tells Chat's reply contract before the list of apps, within what Claude Code keeps, in each mode", () => {
  const many = Array.from({ length: 40 }, (_, i) =>
    app(`app${i}`, { access: i % 2 ? "group" : "task", description: "an app with a long description ".repeat(4) + i }),
  );
  const helper = app("helper", { access: "all", instructions: "Helper's own words." });
  const { p } = parts({ apps: [...many.slice(0, 20), helper, CHAT_APP, ...many.slice(20)] });
  const g = new AgentTools(p);
  const skills = ["cli", "coordination", "app-chat", "app-helper", ...many.map((m) => appSkill(m.name))];
  const modes: [string, string][] = [
    ["skills", g.instructions(false, false, skills)],
    ["no skills", g.instructions()],
    ["a coordinator agent", g.instructions(false, true)],
    ["Codex's direct mode", g.instructions(false, false, [], true)],
  ];
  for (const [mode, said] of modes) {
    const start = said.indexOf("## Chat (chat)\n"),
      end = said.indexOf("\n\nInstalled:\n");
    assert.ok(start > 0 && end > start && end <= KEPT, `${mode}: Chat's words at ${start}-${end}`);
    const words = said.slice(start, end);
    for (const must of [
      "```mermaid block",
      "![what it shows](/absolute/path.png)",
      "A ```html block",
      "```html source",
      "call chat_say with your words and their type",
      "persistent_message",
      "progress_update",
    ])
      assert.ok(words.includes(must), `${mode}: ${must}`);
    assert.equal(said.split("## Chat (chat)").length, 2, `${mode}: Chat's words once`);
    assert.ok(said.includes("- Chat (chat): every agent's pane"), `${mode}: Chat still listed`);
    // where skills are made, no tool is listed by name: chat_say as a program calls it, and Chat's skill
    assert.equal(words.includes(CHAT_SAY_IN_PROGRAM), mode === "skills", mode);
    assert.equal(words.includes("Use the galaxia-app-chat skill when you work with Chat."), mode === "skills", mode);
  }
  const [, skilled] = modes[0];
  assert.match(skilled, /## Helper \(helper\)\nUse the galaxia-app-helper skill when you work with Helper\./);
  assert.doesNotMatch(skilled, /Helper's own words/); // (another app for every agent: its skill alone)
  assert.match(skilled, /## App1 \(app1\)\nUse the galaxia-app-app1 skill/);
  assert.doesNotMatch(modes[3][1], /galaxia_exec program/);
});

it("offers app tools directly to Codex and keeps the Python program out of that MCP session", async () => {
  const notes = app("notes", { access: "group", instructions: "Read the notebook with notes_add." });
  const executor = app("executor", {
    executor: true,
    tools: ["run", "read", "edit", "stop_agent"].map((name) => ({
      ...notes.tools[0],
      name,
    })),
  });
  const rows = [{ ...ROWS[0], harness: "codex", cwd: "/workspace" }];
  const remoteRunner = { ...executor, name: "remote_runner" };
  const executorWindows = [
    inst("remote", "executor", { agent: "c1", machine: "vm", folder: "/remote" }),
    inst("local", "executor", { folder: "/workspace" }),
  ];
  const { p, calls, opened } = parts({ apps: [notes, CHAT_APP, executor, remoteRunner], executorWindows });
  const backendCall = p.call;
  let offline = false;
  p.call = (...args) =>
    offline && args[1].machine === "vm"
      ? Promise.resolve({ isError: true, content: [{ type: "text", text: "vm is offline" }] })
      : backendCall(...args);
  const g = new AgentTools(p);
  g.origin = "http://127.0.0.1:4999";
  assert.deepEqual((await g.launchKit(rows[0])).executor, { server: "ag-apps", prefix: "executor_" });
  const routes = new AgentRoutes({ tools: g, sessions: async () => rows, now: Date.now, runs: OPEN_RUNS });
  const request = (method: string, params: Record<string, unknown> = {}, mode = "machine") => {
    const base = req("/mcp/c1", { jsonrpc: "2.0", id: 1, method, params }, "c1");
    const query: Record<string, string> = mode
      ? { app_tools: mode, app_skills: "cli,notes", tool_names: "agents" } // (a launch since "Agent, not actor")
      : {};
    return routes.mcp({ ...base, query });
  };
  const listed = JSON.parse((await request("tools/list")).body.toString()).result.tools.map(
    (t: { name: string }) => t.name,
  );
  for (const tool of ["notes_add", "chat_say", "agents_send", "executor_run", "executor_read", "executor_edit"])
    assert.ok(listed.includes(tool), tool);
  for (const tool of ["galaxia_exec", "galaxia_running", "galaxia_output", "galaxia_kill", "executor_stop_agent"]) {
    assert.ok(!listed.includes(tool), tool);
  }
  const init = (await request("initialize")).body.toString();
  assert.match(init, /read its instructions with apps_help/); // each app's words on demand, not in every call's
  assert.doesNotMatch(init, /Read the notebook with notes_add/);
  assert.doesNotMatch(init, /galaxia_exec|galaxia-notes/);
  const added = await request("tools/call", { name: "notes_add", arguments: {} });
  assert.match(added.body.toString(), /notes_add on n9/);
  const refused = (
    await request("tools/call", { name: "galaxia_exec", arguments: { code: "print(1)" } })
  ).body.toString();
  assert.match(refused, /no such tool/);
  assert.match((await request("tools/list", {}, "")).body.toString(), /galaxia_exec/);
  assert.doesNotMatch((await request("tools/list", {}, "direct")).body.toString(), /executor_run/);
  const isAppTool = g.isAppTool.bind(g);
  g.isAppTool = (name) => name === "executor_stop_agent" || isAppTool(name);
  const stopped = await request("tools/call", { name: "executor_stop_agent", arguments: {} });
  assert.match(stopped.body.toString(), /no such tool/);
  for (const name of ["executor_stop_agent", "remote_runner_run"]) {
    const denied = await g.call(rows, "c1", name, {}, undefined, { directMachine: true });
    assert.equal(denied.isError, true);
    assert.match(JSON.stringify(denied.content), /no such tool/);
  }
  const ran = await request("tools/call", {
    name: "executor_run",
    arguments: { command: "pwd", instance: "elsewhere" },
  });
  assert.match(ran.body.toString(), /executor_run on remote/);
  assert.deepEqual(calls.at(-1)?.[3], { command: "pwd" });
  offline = true;
  const disconnected = await request("tools/call", { name: "executor_read", arguments: { path: "file.txt" } });
  assert.match(disconnected.body.toString(), /vm is offline/);
  executorWindows.shift();
  assert.equal((await g.launchKit(rows[0])).executor, undefined);
  assert.doesNotMatch((await request("tools/list")).body.toString(), /executor_run/);
  const removed = await g.call(rows, "c1", "executor_run", {}, undefined, { directMachine: true });
  assert.equal(removed.isError, true);
  assert.match(JSON.stringify(removed.content), /no such tool of your assigned executor/);
  assert.deepEqual(
    calls.map((call) => call[1]),
    ["n9", "remote"],
  );
  assert.deepEqual(opened, ["notes /workspace c1"]);
});

it("names the status timer as the launch does: lighthouse_timer to a launch of now, galaxia_timer to one of before", async () => {
  const notes = app("notes", { access: "group", instructions: "Read the notebook with notes_add." });
  const rows = [{ ...ROWS[0], harness: "codex", cwd: "/workspace" }];
  const { p } = parts({ apps: [notes, CHAT_APP] });
  const g = new AgentTools(p);
  const routes = new AgentRoutes({ tools: g, sessions: async () => rows, now: Date.now, runs: OPEN_RUNS });
  const ask = async (method: string, params: Record<string, unknown>, names?: string) => {
    const query: Record<string, string> = { app_tools: "direct", ...(names ? { tool_names: names } : {}) };
    return JSON.parse(
      (await routes.mcp({ ...req("/mcp/c1", { jsonrpc: "2.0", id: 1, method, params }, "c1"), query })).body.toString(),
    );
  };
  const listed = async (names?: string) =>
    (await ask("tools/list", {}, names)).result.tools as { name: string; description: string }[];
  const now = await listed("lighthouse"); // (Codex's direct mode, launched since the rename)
  assert.ok(now.some((t) => t.name === "lighthouse_timer"));
  assert.doesNotMatch(JSON.stringify(now), /galaxia_timer/);
  for (const names of ["agents", undefined]) {
    const before = await listed(names); // (launched before it: the names it was given, till its run ends)
    assert.ok(
      before.some((t) => t.name === "galaxia_timer"),
      String(names),
    );
    assert.ok(!before.some((t) => t.name === "lighthouse_timer"), String(names));
  }
  const called = async (name: string, names: string) =>
    (await ask("tools/call", { name, arguments: {} }, names)).result;
  const byNow = await called("lighthouse_timer", "lighthouse");
  assert.equal(byNow.isError, false, JSON.stringify(byNow));
  assert.deepEqual(await called("galaxia_timer", "agents"), byNow); // either name is the one tool
  assert.deepEqual(await called("galaxia_timer", "lighthouse"), byNow);
});
