import assert from "node:assert/strict";
import { it } from "node:test";
import { Programs } from "../src/agents/exec.ts";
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
  assert.deepEqual(names.sort(), [
    "galaxia-app-book",
    "galaxia-app-files",
    "galaxia-app-paper-news",
    "galaxia-cli",
    "galaxia-coordination",
    "galaxia-notes",
  ]);
  assert.match(kit.skills?.["galaxia-notes"] ?? "", /apps_help.*notes/);
  assert.doesNotMatch(kit.skills?.["galaxia-notes"] ?? "", /Read the notebook/);
  assert.match(kit.skills?.["galaxia-app-paper-news"] ?? "", /apps_help.*paper_news/);
  assert.doesNotMatch(kit.skills?.["galaxia-app-paper-news"] ?? "", /Read the feed|Manifest.*marker|command/);
  assert.equal(kit.instructions, "Use book.");
  assert.equal(kit.skill_instructions, "");
  const routes = new AgentRoutes({ tools: g, sessions: async () => ROWS, now: Date.now, runs: OPEN_RUNS });
  const init = req(
    "/mcp/c1",
    { jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-03-26" } },
    "c1",
  );
  const skillsQuery = { app_skills: names.map((name) => name.slice("galaxia-".length)).join(",") };
  const plain = await routes.mcp(init);
  const native = await routes.mcp({ ...init, query: skillsQuery });
  assert.match(plain.body.toString(), /Read the notebook with notes_read/);
  assert.match(native.body.toString(), /Use the galaxia-notes skill/);
  assert.match(native.body.toString(), /Use the galaxia-coordination skill/);
  assert.match(native.body.toString(), /apps_help.*galaxia.actors.send/);
  assert.doesNotMatch(native.body.toString(), /Read the notebook with notes_read/);
  const list = req("/mcp/c1", { jsonrpc: "2.0", id: 2, method: "tools/list" }, "c1");
  const tools = JSON.parse((await routes.mcp({ ...list, query: skillsQuery })).body.toString()).result.tools;
  assert.deepEqual(
    tools.map((tool: { name: string }) => tool.name),
    ["galaxia_exec", "galaxia_running", "galaxia_output", "galaxia_kill"],
  );
  assert.match(tools[0].description, /apps_help.*galaxia.actors.send/);
  assert.ok((await g.tools("g")).some((tool) => tool.name === "notes_add"));
  const available = (await g.programTools(ROWS[0])).map((tool) => tool.name);
  assert.ok(available.includes("notes_add") && available.includes("actors_send"));
  programs.available = async () => false;
  const fallback = await g.launchKit(ROWS[0]);
  assert.equal(fallback.skills, undefined);
  assert.equal(fallback.instructions, "Use book.");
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
    const query: Record<string, string> = mode ? { app_tools: mode, app_skills: "cli,notes" } : {};
    return routes.mcp({ ...base, query });
  };
  const listed = JSON.parse((await request("tools/list")).body.toString()).result.tools.map(
    (t: { name: string }) => t.name,
  );
  for (const tool of ["notes_add", "chat_say", "actors_send", "executor_run", "executor_read", "executor_edit"])
    assert.ok(listed.includes(tool), tool);
  for (const tool of ["galaxia_exec", "galaxia_running", "galaxia_output", "galaxia_kill", "executor_stop_agent"]) {
    assert.ok(!listed.includes(tool), tool);
  }
  const init = (await request("initialize")).body.toString();
  assert.match(init, /Read the notebook with notes_add/);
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
