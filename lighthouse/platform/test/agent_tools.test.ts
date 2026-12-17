// The apps' tools for an agent (step 15.8's tool gateway; since step 15b's step 4 agents/tools.ts and told.ts, and
// connections/mcp/agent_routes.ts), what the conformance suite does not reach, on fake parts (agent_tools_parts.ts,
// with relationships/' serving.ts): a coordinator's every app, an edit guard given at launch, `instance` refused or
// taken, a group's app opened, `lighthouse apps`' lists, listings told, the calls back. (What agents ask of one another,
// as tools: actor_tools.test.ts; MCP's answers: mcp.test.ts.)
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { endpoint, AgentRoutes } from "../src/connections/mcp/agent_routes.ts";
import { urlencode } from "../src/agents/launch_kit.ts";
import { AgentTools } from "../src/agents/tools.ts";
import { AG_TOOL_NAMES, LEAD } from "../src/agents/told.ts";
import { AGENT_CALLS } from "../src/connections/services/agent_service.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import { AppError } from "../src/interfaces/dispatch.ts";
import { APPS_SERVER, type Row } from "../src/interfaces/agents.ts";
import type { Req } from "../src/interfaces/http.ts";
import { GROUP_WHY, LEAD_WHY } from "../src/relationships/access/access.ts";

/** A fake router keyed by path alone: a path's first route, or its POST (the MCP server's 405 to a GET is not it). */
function posted(m: string | readonly string[], path: string, routes: Map<string, unknown>): boolean {
  return !routes.has(path) || (typeof m === "string" ? [m] : m).includes("POST");
}
import { app, CHAT_APP, inst, OPEN_RUNS, parts, req, ROWS, text } from "./agent_tools_parts.ts";

describe("tools.ts: the apps' tools for an agent", () => {
  it("lists every app but the page's own and Lighthouse's that give agents nothing; a coordinator agent every one", async () => {
    const { p } = parts({
      apps: [
        app("book"),
        app("notes", { access: "group" }),
        app("chat", { slot: "agent" }),
        app("settings", { tools: [], instructions: " \n" }),
      ],
      usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] },
    });
    const g = new AgentTools(p);
    assert.deepEqual(
      g.on().map((m) => m.name),
      ["book", "notes"],
    );
    // (2026-12-10) each group app, and each app with an instance open in the group -- whoever asks
    assert.deepEqual(
      (await g.offered("g", [])).map((m) => m.name),
      ["book", "notes"],
    );
    assert.deepEqual(
      (await g.offered("h", ["c1"])).map((m) => m.name),
      ["notes"],
    ); // (no Book open in group h)
    assert.deepEqual(
      (await g.tools("g", [], true)).map((t) => t.name),
      [
        ...AG_TOOL_NAMES,
        ...AGENT_CALLS.calls.map((c) => c.name.replace(/^actors_/, "agents_")),
        "book_add",
        "notes_add",
      ],
    );
    assert.equal((await g.tools("g")).find((t) => t.name === "notes_add")?.description, "Notes: Add.");
    const said = g.instructions(true, true);
    assert.ok(
      said.includes(LEAD) && said.includes("## Book (book)\nUse book.") && said.includes("lighthouse apps call"),
    );
    assert.ok(!g.instructions().includes("## Book (book)")); // a task's app: told at launch where one is open
    // no app on yet (a new home's apps still connecting): how they are used, no apps listed
    const bare = new AgentTools(parts({ apps: [] }).p).instructions();
    assert.ok(!bare.includes("Installed:") && !bare.includes("chat_say"));
  });

  it("(1.13) tells and gives every agent an app for every agent -- Chat's words and chat_say -- though the page draws it", async () => {
    const { p } = parts({ apps: [app("book"), CHAT_APP] });
    const g = new AgentTools(p);
    assert.deepEqual(
      g.on().map((m) => m.name),
      ["book", "chat"],
    );
    assert.deepEqual(
      (await g.offered("h", [])).map((m) => m.name),
      ["chat"],
    ); // (no Book open in group h)
    const said = g.instructions();
    assert.ok(said.includes("- Chat (chat): every agent's pane") && said.includes("-- used by every agent"));
    const words = said.slice(said.indexOf("## Chat (chat)\n"));
    assert.ok(words.includes("```mermaid block") && words.includes("```html source")); // how its replies are shown
    assert.match(words, /call chat_say with your words and their type/);
    assert.doesNotMatch(words, /\[type=/, "no marker asked any more");
  });

  it("tells a harness given no MCP server of agapps even where it has an executor: its commands run in its own shell", async () => {
    // (it has no machine part: launch.py's machine_of; agapps is on its own shell's PYTHONPATH, launching.py's
    // with_pylib) -- and says agapps is not in a command an executor runs, for `lighthouse apps help` read from one
    const { p } = parts({ apps: [app("book")] });
    p.executorApp = async () => "executor";
    const g = new AgentTools(p);
    g.origin = "http://127.0.0.1:4999";
    const instead = (await g.launchKit(ROWS[0])).tools[0].instead;
    assert.ok(instead.includes("import agapps") && instead.includes("not in a command an executor runs"), instead);
    assert.ok(!g.instructions().includes("import agapps")); // an agent given the server: lighthouse_exec instead
  });

  it("gives at launch the apps' server, a task's app's words and its edit guard; nothing without an origin", async () => {
    const { p } = parts({
      apps: [app("book", { capabilities: { edit_guard: true } }), app("notes", { access: "group" })],
      usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] },
    });
    const g = new AgentTools(p);
    assert.deepEqual(await g.launchKit(ROWS[0]), { tools: [], hooks: [], instructions: "", pollers: [] });
    g.origin = "http://127.0.0.1:4999";
    const got = await g.launchKit({ ...ROWS[0], gatherer: "g h*~" });
    assert.equal(got.tools[0].url, "http://127.0.0.1:4999/mcp/c1");
    assert.equal(got.tools[0].name, APPS_SERVER);
    assert.ok(got.tools[0].instead.includes("lighthouse apps call"));
    assert.equal(got.instructions, ""); // (no instance of its group "g h*~")
    const mine = await g.launchKit(ROWS[0]);
    assert.deepEqual(mine.hooks, [
      { when: "edit", url: "http://127.0.0.1:4999/api/apps/guard?gatherer=g&channel=c1", command: "" },
    ]);
    assert.equal(mine.instructions, "Use book.");
    assert.equal((await g.launchKit(ROWS[1])).tools[0].url, "http://127.0.0.1:4999/mcp/tmp-2"); // as it started
    assert.deepEqual((await g.launchKit(ROWS[2])).hooks, [
      { when: "edit", url: "http://127.0.0.1:4999/api/apps/guard?gatherer=g&channel=lead", command: "" },
    ]); // a coordinator too: an editor of its group holds its edits (instructions of its own)
    assert.equal(urlencode({ gatherer: "g h*~", channel: "é/x" }), "gatherer=g+h%2A~&channel=%C3%A9%2Fx");
  });

  it("calls the one instance it may use; opens a group's app, and a task's app where it may use none", async () => {
    const { p, calls, opened } = parts({ usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] } });
    const g = new AgentTools(p);
    assert.equal(text(await g.call(ROWS, "c1", "book_add", { text: "x" })), "book_add on b1");
    const { call, ...caller } = calls[0][4] as unknown as Record<string, unknown>;
    assert.match(String(call), /^[0-9a-f-]{36}$/); // (1.14) the call's id, while it is answered
    assert.deepEqual(
      [calls[0][3], caller, calls[0][5]],
      [{ text: "x" }, { channel: "c1", gatherer: "g", harness: "claude", folder: "/w" }, false],
    );
    assert.equal(text(await g.call(ROWS, "tmp-2", "notes_add", {})), "notes_add on n9"); // by the id it started as
    assert.deepEqual(opened, ["notes /w c2"]);
    // (2026-12-10) none it may use: one opened for it at its folder, a task's app's as a group app's
    assert.equal(text(await g.call(ROWS, "c2", "book_add", {})), "book_add on n9");
    assert.deepEqual(opened, ["notes /w c2", "book /w c2"]);
    assert.equal(text(await g.call(ROWS, "zzz", "book_add", {})), "zzz: not an agent this platform runs");
    assert.equal(
      text(await g.call(ROWS, "c1", "book_nope", {})),
      "book_nope: no such tool of the apps installed (book, notes)",
    );
  });

  it("(2026-12-10) hands an app's call its agent's cancel: the MCP call's signal, as given", async () => {
    const { p } = parts({ usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] } });
    const given: (AbortSignal | undefined)[] = [];
    p.call = async (_a, _i, _tool, _args, _caller, _all, signal) => {
      given.push(signal);
      return { content: [{ type: "text", text: "ok" }], isError: false };
    };
    const g = new AgentTools(p);
    const esc = new AbortController();
    await g.call(ROWS, "c1", "book_add", { text: "x" }, esc.signal);
    await g.call(ROWS, "c1", "book_add", { text: "y" });
    assert.deepEqual(given, [esc.signal, undefined]);
  });

  it("a group's app with any number: its folder's one in no task, else the group's one if alone, else one opened", async () => {
    const shelf = app("shelf", { access: "group", instances: "many" });
    const notes = app("notes", { access: "group" }); // (its own `instances` finds the one for its folder)
    const [s1, s2, s3] = [inst("s1", "shelf"), inst("s2", "shelf", { folder: "/x" }), inst("s3", "shelf")];
    const group = (...is: Instance[]): [Instance, string][] => is.map((i) => [i, "your group"]);
    const on = async (usable: [Instance, string][], reusable: Record<string, Instance> = {}, tool = "shelf_add") => {
      const { p, calls, opened } = parts({ apps: [shelf, notes], usable: { c1: usable }, reusable });
      const said = text(await new AgentTools(p).call(ROWS, "c1", tool, {}));
      return [said, calls.length, opened];
    };
    assert.deepEqual(await on(group(s2, s1), { "shelf /w": s1 }), ["shelf_add on s1", 1, []]); // its folder's
    assert.deepEqual(await on(group(s2)), ["shelf_add on s2", 1, []]); // the group's one, alone
    assert.deepEqual(await on(group(s2, s3)), ["shelf_add on n9", 1, ["shelf /w c1"]]); // neither: opened for it
    assert.deepEqual(await on([]), ["shelf_add on n9", 1, ["shelf /w c1"]]); // none open
    assert.deepEqual(await on([[s3, "your task (task:1)"], ...group(s2)], { "shelf /w": s1 }), [
      "shelf_add on s3",
      1,
      [],
    ]); // its task's, first
    assert.deepEqual(await on(group(inst("n1", "notes", { folder: "/x" })), {}, "notes_add"), [
      "notes_add on n9",
      1,
      ["notes /w c1"],
    ]); // another kind: as its `instances` says
  });

  it("asks which of many naming five, those through its task first, the rest counted", async () => {
    const book = (n: number, why: string): [Instance, string] => [inst(`b${n}`, "book"), why];
    const all = [1, 2, 3, 4, 5, 6, 7].map((n) => book(n, LEAD_WHY));
    const mixed = [book(1, GROUP_WHY), book(2, GROUP_WHY), book(3, GROUP_WHY), book(4, GROUP_WHY), book(5, GROUP_WHY)];
    mixed.push(book(6, "your task (task:1)"));
    const tasked = [book(3, GROUP_WHY), book(4, GROUP_WHY), book(1, "your task (task:1)"), book(5, GROUP_WHY)];
    tasked.push(book(2, "your task (task:1)"), book(6, GROUP_WHY));
    const { p } = parts({ usable: { lead: all, c1: mixed, c2: tasked } });
    const g = new AgentTools(p);
    const named = (ns: number[]) => ns.map((n) => `Book (id b${n}) in /w`).join("; ");
    assert.equal(
      text(await g.call(ROWS, "lead", "book_add", {})),
      "7 of Book you may use, as you coordinate this group: say which with `instance` (" +
        named([1, 2, 3, 4, 5]) +
        "; and 2 more: apps_mine lists them all)",
    );
    assert.equal(text(await g.call(ROWS, "c1", "book_add", {})), "book_add on b6"); // the one in its task
    assert.equal(
      text(await g.call(ROWS, "c2", "book_add", {})),
      "6 of Book you may use: say which with `instance` (" +
        named([1, 2, 3, 4, 5]) +
        "; and 1 more: apps_mine lists them all)",
    ); // two in its task: those first
    assert.ok(
      text(await g.call(ROWS, "c1", "book_add", { instance: "b9" })).endsWith(
        "; and 1 more: apps_mine lists them all.",
      ),
    );
  });

  it("takes `instance`, refusing one not its, or not there; asks which of several; a coordinator reaches all", async () => {
    const two: [Instance, string][] = [
      [inst("b1", "book"), "your task (task:1)"],
      [inst("b2", "book", { folder: null }), "your task (task:1)"],
    ];
    const { p, calls } = parts({ usable: { c1: two, c2: [], lead: two } });
    const g = new AgentTools(p);
    assert.equal(
      text(await g.call(ROWS, "c1", "book_add", {})),
      "2 of Book you may use: say which with `instance` (Book (id b1) in /w; Book (id b2))",
    );
    assert.equal(text(await g.call(ROWS, "c1", "book_add", { instance: "b2", text: "y" })), "book_add on b2");
    assert.deepEqual(calls.at(-1)?.[3], { text: "y" });
    assert.equal(
      text(await g.call(ROWS, "c2", "book_add", { instance: "b2" })),
      "b2: you may not use Book (id b2). Yours: none.",
    ); // (of its group, but not its: as another agent's executor is)
    assert.equal(
      text(await g.call(ROWS, "c1", "book_add", { instance: "b7" })),
      "b7: no Book of your group has that id. Yours: Book (id b1) in /w: your task (task:1); Book (id b2): your " +
        "task (task:1).",
    );
    await g.call(ROWS, "lead", "book_add", { instance: "b1" });
    assert.equal(calls.at(-1)?.[5], true); // reaches all, attached to none
  });

  it("takes a lead for the agent it was, where a coordinator agent the user started reaches every app (step 26)", async () => {
    const p1 = { session_id: "p1", gatherer: "g", cwd: "/w", harness: "claude", role: "coordinator" };
    const rows = [...ROWS, p1];
    const { p, calls } = parts({
      apps: [app("book"), app("chart"), app("notes", { access: "group" })],
      rows,
      leads: ["p1"], // (its row marked as relationships/ marks a lead's)
      usable: {
        p1: [[inst("b1", "book"), "your task (task:1)"]],
        lead: [
          [inst("b1", "book"), "you coordinate this group"],
          [inst("b2", "book"), "you coordinate this group"],
        ], // (access.ts's, of the rows it is given: leads.test.ts)
      },
    });
    const g = new AgentTools(p);
    g.origin = "http://127.0.0.1:4999";
    assert.equal(
      text(await g.call(rows, "p1", "book_add", { instance: "b2" })),
      "b2: you may not use Book (id b2). Yours: Book (id b1) in /w: your task (task:1).",
    );
    assert.equal(text(await g.call(rows, "p1", "book_add", { instance: "b1" })), "book_add on b1");
    assert.equal(calls.at(-1)?.[5], false, "a lead reaches no instance outside its task");
    await g.call(rows, "lead", "book_add", { instance: "b2" });
    assert.equal(calls.at(-1)?.[5], true, "a coordinator agent the user started: every instance of its group");
    assert.equal((await g.usableOf(g.rowOf(rows, "p1"))).coordinator, false); // (apps_mine's: a lead as the actor it was)
    assert.equal((await g.launchKit(p1)).instructions, "Use book.", "its task's apps' words, as any agent's");
    const gw = new AgentRoutes({ tools: g, sessions: async () => rows, now: () => 77, runs: OPEN_RUNS });
    const routes = new Map<string, (r: Req) => Promise<{ body: Buffer }>>();
    gw.register(
      {
        add: (m, at, handler) =>
          void (posted(m, at, routes) && routes.set(at, handler as (r: Req) => Promise<{ body: Buffer }>)),
      },
      { answer: () => undefined },
      () => undefined,
    );
    const listed = async (actor: string) =>
      (
        JSON.parse(
          (
            await (routes.get("/mcp/{actor}") as (r: Req) => Promise<{ body: Buffer }>)(
              req(`/mcp/${actor}`, { jsonrpc: "2.0", id: 1, method: "tools/list" }, actor),
            )
          ).body.toString(),
        ).result.tools as Row[]
      ).map((t) => String(t.name));
    assert.ok(!(await listed("p1")).includes("chart_add"), "a lead is not offered every app");
    assert.ok((await listed("p1")).includes("book_add"));
    assert.ok((await listed("lead")).includes("chart_add"), "a coordinator agent the user started is");
  });

  it("answers chat_say, Chat's tool with no response, Shown. itself -- refusing one with no words or no type of two", async () => {
    const { p, calls, opened } = parts({ apps: [app("book"), CHAT_APP] });
    const g = new AgentTools(p);
    const said = { text: "Found it.", type: "persistent_message" };
    assert.deepEqual(await g.call(ROWS, "c1", "chat_say", said), {
      content: [{ type: "text", text: "Shown." }],
      isError: false,
    });
    assert.equal(text(await g.call(ROWS, "c1", "chat_say", { ...said, type: "progress_update" })), "Shown.");
    assert.equal(text(await g.call(ROWS, "c1", "chat_say", { ...said, instance: "x" })), "Shown."); // (no one's)
    for (const [given, why] of [
      [{ ...said, text: " " }, 'chat_say: text: " " is not of the form /\\S/ (empty)'],
      [{ text: "x" }, "chat_say: type: required"],
      [{ ...said, type: "final" }, 'chat_say: type: one of "persistent_message", "progress_update", not "final"'],
    ] as const) {
      const got = await g.call(ROWS, "c1", "chat_say", given);
      assert.deepEqual([got.isError, text(got)], [true, why]);
    }
    assert.deepEqual([calls.length, opened.length], [0, 0], "no app called, no instance opened");
    const tool = (await g.tools("g")).find((t) => t.name === "chat_say");
    assert.deepEqual(tool?.inputSchema.required, ["text", "type"]);
    assert.deepEqual(Object.keys((tool?.inputSchema as { properties: object }).properties), ["text", "type"]);
    assert.match(tool?.description ?? "", /^Chat: Tell the user something in Chat before your turn's last message/);
  });

  it("(1.13) answers a task's app's tool with no response for any agent of its group, refusing where none is open", async () => {
    const quiet = {
      name: "mark",
      description: "Mark.",
      input_schema: { type: "object", properties: {} },
      handled_by: "backend",
      respond: false,
      reply: "Marked.",
    };
    const { p, calls } = parts({
      apps: [app("book", { tools: [quiet] }), app("slate", { tools: [quiet] })],
      usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] },
    });
    const g = new AgentTools(p);
    assert.equal(text(await g.call(ROWS, "c1", "book_mark", {})), "Marked.");
    assert.equal(text(await g.call(ROWS, "tmp-2", "book_mark", {})), "Marked."); // (in no task: its group's Book)
    const none = await g.call(ROWS, "c1", "slate_mark", {});
    assert.deepEqual([none.isError, text(none)], [true, "slate_mark: Slate's, and none is open in your group"]);
    assert.equal(calls.length, 0);
  });

  it("lists for `lighthouse apps` what an agent is given and may use", async () => {
    const { p } = parts({ usable: { c1: [[inst("b1", "book", { title: "T" }), "your task (task:1)"]] } });
    const got = await new AgentTools(p).listed(ROWS, "c1");
    assert.deepEqual(Object.keys(got), ["gatherer", "instructions", "installed", "apps"]);
    assert.deepEqual(got.apps, [
      {
        name: "book",
        label: "Book",
        access: "task",
        tools: [
          {
            name: "book_add",
            inputSchema: {
              type: "object",
              properties: {
                instance: {
                  type: "string",
                  description: "Which one, if you are attached to more than one (its id); else leave out.",
                },
              },
            },
            description: "Add.",
          },
        ],
        usable: [{ id: "b1", name: "", title: "T", folder: "/w", why: "your task (task:1)" }],
      },
      {
        name: "notes",
        label: "Notes",
        access: "group",
        tools: [(got.apps as Row[])[1].tools as Row[]][0],
        usable: [],
      },
    ]);
    await assert.rejects(new AgentTools(p).listed(ROWS, "nobody"), (e: AppError) => e.status === 404);
  });
});

// ---- the part: its routes and its calls back

describe("agent_routes.ts: its routes and calls back", () => {
  function made() {
    const { p } = parts({ rows: ROWS, usable: { c1: [[inst("b1", "book"), "your task (task:1)"]] } });
    const gw = new AgentRoutes({
      tools: new AgentTools(p),
      sessions: () => p.sessions(),
      now: () => 77,
      runs: OPEN_RUNS,
    });
    const routes = new Map<string, (r: Req) => unknown>();
    const answers: Record<string, (a: Row) => unknown> = {};
    const told: [string, number][] = [];
    gw.register(
      { add: (m, path, handler) => void (posted(m, path, routes) && routes.set(path, handler)) },
      { answer: (_s, calls) => Object.assign(answers, calls) },
      (url, at) => told.push([url, at]),
    );
    return { gw, routes, answers, told };
  }
  const body = (r: { body: Buffer }) => JSON.parse(r.body.toString());

  it("answers a GET or a DELETE of an agent's MCP server 405, POST alone allowed (MCP's streamable HTTP: no stream)", async () => {
    const { p } = parts({ rows: ROWS });
    const gw = new AgentRoutes({
      tools: new AgentTools(p),
      sessions: () => p.sessions(),
      now: () => 77,
      runs: OPEN_RUNS,
    });
    const added: [string | readonly string[], string, (r: Req) => unknown][] = [];
    gw.register(
      { add: (m, path, handler) => void added.push([m, path, handler]) },
      { answer: () => undefined },
      () => undefined,
    );
    const other = added.find(([m, path]) => path === "/mcp/{actor}" && m !== "POST")!;
    assert.deepEqual(other[0], ["GET", "DELETE"]);
    const got = (await other[2](req("/mcp/c1", null, "c1"))) as { status: number; headers: Record<string, string> };
    assert.equal(got.status, 405);
    assert.equal(got.headers["Allow"], "POST");
  });

  it("serves an agent's MCP server, refusing an agent it does not run", async () => {
    const { routes, told, gw } = made();
    const mcp = routes.get("/mcp/{actor}") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    let got = await mcp(req("/mcp/zzz", { jsonrpc: "2.0", id: 1, method: "ping" }, "zzz"));
    assert.equal(got.status, 404);
    assert.deepEqual(body(got), {
      jsonrpc: "2.0",
      id: null,
      error: { code: -32001, message: "zzz: not an agent this platform runs" },
    });
    got = await mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1"));
    assert.ok(body(got).result.tools.some((t: Row) => t.name === "book_add"));
    assert.deepEqual(told, []); // no origin yet: the agent service told nothing
    gw.origin = "http://127.0.0.1:4999";
    await mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1"));
    assert.deepEqual(told, [["http://127.0.0.1:4999/mcp/c1", 77]]);
    got = await mcp(req("/mcp/c1", { jsonrpc: "2.0", method: "notifications/initialized" }, "c1"));
    assert.deepEqual([got.status, got.body.length], [202, 0]);
  });

  it("(2026-12-10) calls a tool of an app none of whose instances is open: one opened for it, not refused as gone", async () => {
    const { p, opened } = parts({ rows: ROWS, apps: [app("book"), app("slate")] });
    const gw = new AgentRoutes({
      tools: new AgentTools(p),
      sessions: () => p.sessions(),
      now: () => 77,
      runs: OPEN_RUNS,
    });
    const routes = new Map<string, (r: Req) => unknown>();
    gw.register(
      { add: (m, path, handler) => void (posted(m, path, routes) && routes.set(path, handler)) },
      { answer: () => undefined },
      () => undefined,
    );
    const mcp = routes.get("/mcp/{actor}") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    const listed = body(await mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1")));
    const names = listed.result.tools.map((t: Row) => t.name);
    assert.ok(names.includes("book_add") && !names.includes("slate_add"), "no Slate open in its group: not listed");
    const call = async (name: string) =>
      body(
        await mcp(
          req("/mcp/c1", { jsonrpc: "2.0", id: 2, method: "tools/call", params: { name, arguments: {} } }, "c1"),
        ),
      );
    assert.equal((await call("slate_add")).result.content[0].text, "slate_add on n9");
    assert.deepEqual(opened, ["slate /w c1"]);
    assert.match(JSON.stringify(await call("nope_add")), /nope_add: no such tool now/); // (no app's: gone)
  });

  it("answers `lighthouse apps`'s routes and refuses as the page reads a refusal", async () => {
    const { routes } = made();
    const agent = routes.get("/api/apps/agent") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    const call = routes.get("/api/apps/agent/call") as (r: Req) => Promise<{ status: number; body: Buffer }>;
    assert.equal(body(await agent(req("/api/apps/agent", { actor: "c1" }))).gatherer, "g");
    const nobody = await agent(req("/api/apps/agent", { actor: "nobody" }));
    assert.deepEqual([nobody.status, body(nobody)], [404, { error: "nobody: not an agent this platform runs" }]);
    const none = await agent(req("/api/apps/agent", {}));
    assert.deepEqual([none.status, body(none)], [400, { error: "actor: required" }]);
    const got = await call(req("/api/apps/agent/call", { actor: "c1", tool: "book_add", args: [1] }));
    assert.deepEqual(body(got), { content: [{ type: "text", text: "book_add on b1" }], isError: false });
  });

  it("answers the agent service's calls back: what an agent is given at launch, when its server listed", async () => {
    const { answers, routes, gw } = made();
    gw.origin = "http://127.0.0.1:4999";
    const given = (await answers.launch({ session: ROWS[0] })) as Row;
    assert.deepEqual(
      (given.tools as Row[]).map((t) => t.url),
      ["http://127.0.0.1:4999/mcp/c1"],
    );
    const server = { name: APPS_SERVER, url: "http://127.0.0.1:4999/mcp/c1", instead: "" };
    assert.equal(answers.listed({ session: ROWS[0], server }), null);
    const mcp = routes.get("/mcp/{actor}") as (r: Req) => Promise<unknown>;
    await mcp(req("/mcp/c1", { jsonrpc: "2.0", id: 1, method: "tools/list" }, "c1"));
    assert.equal(answers.listed({ session: ROWS[0], server }), 77);
    assert.equal(answers.listed({ session: ROWS[0], server: { ...server, name: "other" } }), null);
    assert.equal(endpoint("c1"), "apps/c1");
  });
});
