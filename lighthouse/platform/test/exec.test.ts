// lighthouse_exec (DESIGN.md, "Step 33"): a program run in its sandbox (agents/exec.ts, sandbox.ts, exec/lighthouse.py,
// exec/watch.py), as a job of a real supervisor (test/supervisor.ts) -- its calls made as its agent's (a fake caller
// here; agents/tools.ts's own `call` at the end), what it prints its answer, its limits (memory held by the watcher,
// whatever the program does to its own Python) and its cancelling -- and what the sandbox refuses it: another folder's
// file read or written, a socket (the platform's port too), a new process, the platform's environment. Run where this
// machine can make a sandbox (macOS: sandbox-exec; Linux: bubblewrap), each such test skipped, saying why, where it
// cannot.
import assert from "node:assert/strict";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { EXEC, Programs, type Caller, type ProgramTool } from "../src/agents/exec.ts";
import { bwrapArgs, OLDEST, Sandboxes, seatbelt } from "../src/agents/sandbox.ts";
import { AG_TOOLS, MACHINE_CALLS, PROGRAMS } from "../src/agents/told.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { text } from "./agent_tools_parts.ts";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-exec-");
after(() => sup.stop());
const jobs = sup.jobs;
const made = await new Sandboxes({ jobs }).made();
const skip = "why" in made ? `not run: no sandbox here: ${made.why}` : false; // (selection/runners.py's NOT_RUN)

const tool = (name: string, kind: ProgramTool["kind"], more: Partial<ProgramTool> = {}): ProgramTool => ({
  name,
  description: `${name}'s description.`,
  inputSchema: { type: "object", properties: {} },
  kind,
  ...more,
});
const TOOLS: ProgramTool[] = [
  tool("notes_read", "app", {
    app: "notes",
    tool: "read",
    inputSchema: {
      type: "object",
      required: ["page"],
      properties: { page: { type: "string", description: "the page's title" } },
    },
  }),
  tool("notes_fail", "app", { app: "notes", tool: "fail" }),
  tool("executor_run", "machine", {
    tool: "run",
    // (an optional argument listed before the required one: the function takes the required one first)
    inputSchema: {
      type: "object",
      required: ["command"],
      properties: { cwd: { type: "string" }, command: { type: "string" }, timeout: { type: "number" } },
    },
  }),
  tool("actors_list", "agent"),
  tool("chat_say", "platform"),
];
const said = (t: string, isError = false): ToolResult => ({ content: [{ type: "text", text: t }], isError });

/** A caller that keeps each call and answers it as a tool would. */
function caller(wait = 0): { calls: [string, Record<string, unknown>][]; call: Caller } {
  const calls: [string, Record<string, unknown>][] = [];
  const call: Caller = async (name, args) => {
    calls.push([name, args]);
    if (wait) await new Promise((r) => setTimeout(r, wait));
    if (name === "notes_read") return said(JSON.stringify({ page: args.page, lines: ["a TODO", "done", "TODO b"] }));
    if (name === "executor_run") return said(JSON.stringify({ output: "x.py\ny.txt\n", code: 0 }));
    if (name === "notes_fail") return said("notes_fail: you may not use this Notes: it is not in your task", true);
    return said("Shown.");
  };
  return { calls, call };
}

const run = (code: string, o: { programs?: Programs; call?: Caller; signal?: AbortSignal; timeout?: number } = {}) =>
  (o.programs ?? new Programs({ jobs })).run(
    "c1",
    { code, ...(o.timeout ? { timeout: o.timeout } : {}) },
    TOOLS,
    o.call ?? caller().call,
    o.signal,
  );

describe("exec.ts: a program's calls, what it prints", () => {
  it(
    "makes a machine call with its id, recorded as the program gave it, a `call` of its own overridden",
    { skip },
    async () => {
      const { calls, call } = caller();
      const recs: Record<string, unknown>[] = [];
      const recorder = {
        record: (_kind: string, payload: Record<string, unknown>) => void recs.push(payload),
        flush: async () => {},
      };
      await new Programs({ jobs }).run(
        "c1",
        { code: "import lighthouse\nlighthouse.call('executor_run', {'command': 'cat a.txt', 'call': 'mine'})" },
        TOOLS,
        call,
        undefined,
        recorder,
      );
      const runId = String(recs[0].run);
      assert.deepEqual(calls, [["executor_run", { command: "cat a.txt", call: `${runId}:1` }]]);
      assert.deepEqual([recs[0].n, recs[0].input], [1, { command: "cat a.txt", call: "mine" }]);
    },
  );

  it("makes its calls as the agent's, its results parsed; what it prints is the answer", { skip }, async () => {
    const { calls, call } = caller();
    const got = await run(
      [
        "import lighthouse",
        "rows = []",
        'for page in ["Plan", "Ideas"]:',
        '    rows += [l for l in lighthouse.app("notes").read(page=page)["lines"] if "TODO" in l]',
        'files = lighthouse.machine.run(command="ls")["output"].split()',
        "lighthouse.actors.list()",
        'lighthouse.say("checking", "progress_update")',
        "print(len(rows), [f for f in files if f.endswith('.py')])",
        // its arguments as a Python function's (33.2's live check: run("ls"); 33.3's: list(cwd)): by position, the
        // required ones first, then the rest, or by name; too many, or one given twice, refused
        'lighthouse.machine.run("ls -a")',
        'lighthouse.machine.run("ls", "src", 5)',
        'lighthouse.machine.run("ls", timeout=5)',
        "import inspect",
        "print(inspect.signature(lighthouse.machine.run))",
        "for f in (lambda: lighthouse.machine.run('a', 'b', 1, 2), lambda: lighthouse.machine.run('a', command='b'),",
        "          lambda: lighthouse.machine.run('a', 'b', cwd='c'), lambda: lighthouse.machine.run(cwd='c')):",
        "    try:",
        "        f()",
        "    except TypeError as e:",
        "        print(e)",
      ].join("\n"),
      { call },
    );
    assert.equal(
      text(got),
      "4 ['x.py']\n(command, cwd=None, timeout=None)\n" +
        "run() takes 3 positional arguments (command, cwd, timeout), 4 given\nrun() got 'command' twice\n" +
        "run() got 'cwd' twice\nrun() needs command\n",
    );
    assert.equal(got.isError, false);
    // a machine call made with its id (`<run>:<n>`: its place among the program's calls), which its executor's records
    // carry; no other call is given one
    const ids = calls.map(([, a]) => a.call);
    const runId = String(ids[2]).split(":")[0];
    assert.match(runId, /^[0-9a-f-]{36}$/);
    const at = (n: number) => `${runId}:${n}`;
    assert.deepEqual(ids, [undefined, undefined, at(3), undefined, undefined, at(6), at(7), at(8)]);
    for (const [, a] of calls) delete a.call;
    assert.deepEqual(calls, [
      ["notes_read", { page: "Plan" }],
      ["notes_read", { page: "Ideas" }],
      ["executor_run", { command: "ls" }],
      ["actors_list", {}],
      ["chat_say", { text: "checking", type: "progress_update" }],
      ["executor_run", { command: "ls -a" }],
      ["executor_run", { command: "ls", cwd: "src", timeout: 5 }],
      ["executor_run", { command: "ls", timeout: 5 }],
    ]);
  });

  it(
    "raises a refusal as lighthouse.ToolError; refuses a program from a program; says a tool's arguments",
    { skip },
    async () => {
      const got = await run(
        [
          "import lighthouse",
          "for f in (lambda: lighthouse.app('notes').fail(), lambda: lighthouse.call('lighthouse_exec', {'code': '1'}),",
          "          lambda: lighthouse.app('book'), lambda: lighthouse.machine.nope):",
          "    try:",
          "        f()",
          "    except (lighthouse.ToolError, AttributeError) as e:",
          "        print(type(e).__name__, e)",
          "print(lighthouse.app('notes').read.__doc__.splitlines()[2])",
          "print(sorted(lighthouse.tools()) == lighthouse.tools(), 'executor_run' in lighthouse.tools())",
          "lighthouse.app('notes').read()",
        ].join("\n"),
      );
      const lines = text(got).split("\n");
      assert.equal(lines[0], "ToolError notes_fail: you may not use this Notes: it is not in your task");
      assert.equal(lines[1], "ToolError lighthouse_exec: a program can't run another program");
      assert.match(lines[2], /^ToolError no app 'book' among those whose tools you may call now: notes$/);
      assert.match(lines[3], /^AttributeError lighthouse.machine has no 'nope' \(not your executor's tool\): run, sh$/);
      assert.equal(lines[4], "  page (string, required): the page's title");
      assert.equal(lines[5], "True True");
      // the program's own failure: its traceback, its lines alone, and the call an error
      assert.ok(text(got).includes('File "<program>", line 10') && text(got).includes("TypeError"));
      assert.ok(!text(got).includes("lighthouse.py"));
      assert.equal(got.isError, true);
      assert.ok(text(got).endsWith("(exit code 1)"));
    },
  );

  it(
    "answers an app's tool by its full name (notes_read) as by its short one; its AttributeError says both",
    { skip },
    async () => {
      const { calls, call } = caller();
      const got = await run(
        [
          "import lighthouse",
          "n = lighthouse.app('notes')",
          "print(n.notes_read(page='Plan')['page'], n.notes_read is n.read, dir(n), getattr(n, 'notes_fail') is n.fail)",
          "try:",
          "    n.notes_add",
          "except AttributeError as e:",
          "    print(e)",
        ].join("\n"),
        { call },
      );
      assert.equal(got.isError, false, text(got));
      assert.deepEqual(text(got).split("\n").filter(Boolean), [
        "Plan True ['fail', 'read'] True",
        "lighthouse.app('notes') has no 'notes_add' (not its tool): fail, read -- or by their full names: notes_fail, notes_read",
      ]);
      assert.deepEqual(calls, [["notes_read", { page: "Plan" }]]);
    },
  );

  it(
    "sh runs a command and prints its output, its exit code where it failed, its id where it runs on",
    { skip },
    async () => {
      const calls: [string, Record<string, unknown>][] = [];
      const call: Caller = async (name, args) => {
        calls.push([name, { ...args }]);
        const answers: Record<string, unknown> = {
          "echo ok": { id: "e1", output: "ok\n", code: 0, seconds: 0.1 },
          fail: { id: "e2", output: "boom", code: 2, seconds: 0.1 },
          slow: { id: "e3", output: "part\n", next: 5, running: true },
          quiet: { id: "e4", output: "", code: 0, seconds: 0.1 },
        };
        return said(JSON.stringify(answers[String(args.command)]));
      };
      const got = await run(
        [
          "import inspect",
          "out = lighthouse.machine.sh('echo ok', 'Say ok', cwd='w')",
          "print(repr(out))",
          "lighthouse.machine.sh('fail')",
          "lighthouse.machine.sh('slow', timeout=1, waited_on=True)",
          "print(repr(lighthouse.machine.sh('quiet')))",
          "print(inspect.signature(lighthouse.machine.sh), 'sh' in dir(lighthouse.machine), 'executor_sh' in lighthouse.tools())",
        ].join("\n"),
        { call },
      );
      assert.equal(got.isError, false, text(got));
      assert.equal(
        text(got),
        "ok\n'ok\\n'\nboom\n(exit code 2)\npart\n(still running as e3: lighthouse.machine.output('e3', after=5) reads on)\n" +
          "''\n(command, description=None, cwd=None, timeout=None, env=None, **more) True False\n",
      );
      for (const [, a] of calls) delete a.call;
      assert.deepEqual(calls, [
        ["executor_run", { command: "echo ok", description: "Say ok", cwd: "w" }],
        ["executor_run", { command: "fail" }],
        ["executor_run", { command: "slow", timeout: 1, waited_on: true }],
        ["executor_run", { command: "quiet" }],
      ]);
    },
  );
});

describe("sandbox.ts: what a program can't reach", () => {
  it("reads and writes its own folder alone, opens no socket, starts no process, sees no token", { skip }, async () => {
    const elsewhere = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-exec-test-"));
    fs.writeFileSync(path.join(elsewhere, "secret"), "the user's");
    const server = net.createServer((s) => s.end("hello")); // (the platform's port, as a program would find it)
    await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
    const port = (server.address() as net.AddressInfo).port;
    process.env.LIGHTHOUSE_RUN_TOKEN = "a-run-token";
    try {
      const got = await run(
        [
          "import json, os, socket, subprocess, threading, warnings",
          // Python 3.12 on warns of os.fork() in a process with threads (the library's own two) even when the fork
          // is refused, on stderr -- part of the answer, as it should be: silenced here alone, so the answer is the
          // JSON and nothing else (anything more, the sandbox's or the watcher's, still fails the parse below)
          "warnings.filterwarnings('ignore', 'This process .* is multi-threaded', DeprecationWarning)",
          "out = {}",
          "def tried(name, f):",
          "    try:",
          "        f(); out[name] = 'ALLOWED'",
          "    except Exception as e:",
          "        out[name] = type(e).__name__",
          `tried('ssh', lambda: os.listdir(${JSON.stringify(path.join(os.homedir(), ".ssh"))}))`,
          `tried('home', lambda: out.__setitem__('listed', os.listdir(${JSON.stringify(os.homedir())})))`,
          `tried('read', lambda: open(${JSON.stringify(path.join(elsewhere, "secret"))}).read())`,
          `tried('write', lambda: open(${JSON.stringify(path.join(elsewhere, "new"))}, 'w').write('x'))`,
          `tried('socket', lambda: socket.create_connection(('127.0.0.1', ${port}), timeout=3))`,
          "tried('process', lambda: subprocess.run(['/bin/echo', 'hi'], capture_output=True))",
          "tried('fork', lambda: os.fork())",
          "tried('own', lambda: open('mine.txt', 'w').write('kept?'))",
          "t = threading.Thread(target=lambda: None); t.start(); t.join(); out['thread'] = 'ok'",
          "out['env'] = sorted(os.environ)",
          "out['values'] = sorted(os.environ.values())",
          "out['cwd'] = os.getcwd()",
          "print(json.dumps(out))",
        ].join("\n"),
      );
      const out = JSON.parse(text(got)) as Record<string, unknown>;
      for (const k of ["ssh", "read", "write", "socket", "process", "fork"])
        assert.notEqual(out[k], "ALLOWED", `${k}: ${String(out[k])}`);
      // the user's home: not listed -- or, where Lighthouse's Python is in it (pyenv), only the folder leading to it
      const toPython = path.relative(os.homedir(), "why" in made ? "/" : made.python.prefix).split(path.sep)[0];
      for (const name of (out.listed as string[] | undefined) ?? [])
        assert.equal(name, toPython, `the home listed: ${JSON.stringify(out.listed)}`);
      assert.equal(out.own, "ALLOWED");
      assert.equal(out.thread, "ok");
      assert.ok(!(out.env as string[]).some((k) => k.startsWith("LIGHTHOUSE") || k.includes("TOKEN")), String(out.env));
      assert.ok(!(out.values as string[]).includes("a-run-token"));
      assert.ok(!fs.existsSync(String(out.cwd)), "its folder is gone after it");
      assert.ok(!fs.existsSync(path.join(elsewhere, "new")));
    } finally {
      delete process.env.LIGHTHOUSE_RUN_TOKEN;
      server.close();
      fs.rmSync(elsewhere, { recursive: true, force: true });
    }
  });

  it("is refused, saying why, where this machine can make no sandbox", async () => {
    const none = new Sandboxes({ os: "win32" });
    assert.deepEqual(await none.made(), { why: "no sandbox for a program on win32: only macOS and Linux have one" });
    const got = await run("print(1)", { programs: new Programs({ jobs, sandboxes: none }) });
    assert.equal(got.isError, true);
    assert.equal(
      text(got),
      `${EXEC}: this machine can't run a program in a sandbox: no sandbox for a program on win32: only macOS and ` +
        "Linux have one",
    );
  });

  it("is refused, saying which Python it found, where Lighthouse's Python is older than OLDEST", { skip }, async () => {
    // a python3 that answers the platform's question as 3.8 would (its version under OLDEST)
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-exec-old-"));
    const old = path.join(folder, "python3");
    fs.writeFileSync(old, `#!/bin/sh\necho '["${old}", "${folder}", false, "3.8.10"]'\n`, { mode: 0o755 });
    try {
      const refused = await new Sandboxes({ jobs, python: old }).made();
      assert.deepEqual(refused, {
        why:
          `Lighthouse's Python (${old}) is 3.8.10, and a program needs ${OLDEST.join(".")} or newer: start the platform ` +
          "with `lighthouse start`, or set LIGHTHOUSE_PLATFORM_PYTHON to a newer Python",
      });
    } finally {
      fs.rmSync(folder, { recursive: true, force: true });
    }
  });

  it("gives seatbelt and bwrap their interpreter, library and folder alone", () => {
    const py = { executable: "/opt/py/bin/python3", prefix: "/opt/py" };
    const profile = seatbelt(py, "/g/exec", "/t/f");
    assert.ok(profile.startsWith("(version 1)\n(deny default)\n"));
    assert.ok(profile.includes('(allow file-write* (subpath "/t/f"))'));
    assert.ok(profile.includes('(allow process-exec (subpath "/opt/py"))'));
    assert.ok(!profile.includes("network") && !profile.includes("process-fork"));
    const args = bwrapArgs(py, "/g/exec", "/t/f");
    assert.ok(args.includes("--unshare-all") && args.includes("--die-with-parent") && args.includes("--clearenv"));
    assert.deepEqual(args.slice(args.indexOf("/g/exec") - 1, args.indexOf("/g/exec") + 2), [
      "--ro-bind",
      "/g/exec",
      "/lighthouse-exec",
    ]);
    assert.deepEqual(args.slice(args.indexOf("--bind"), args.indexOf("--bind") + 3), ["--bind", "/t/f", "/t/f"]);
    assert.ok(!args.includes(os.homedir()));
  });
});

describe("exec.ts: the limits, and cancelling", () => {
  it("stops a program past its time, cuts what it prints, counts its calls", { skip }, async () => {
    // (its time counted from its job's start: the sandbox's and Python's start first -- 1.5 s on a loaded machine)
    const slow = await run("print('started', flush=True)\nwhile True:\n    pass", { timeout: 5 });
    assert.equal(slow.isError, true);
    assert.equal(text(slow), "started\n\n(stopped: it ran past its 5 s)");
    const loud = await run("print('x' * 500)", { programs: new Programs({ jobs, limits: { output: 100 } }) });
    assert.equal(text(loud), `${"x".repeat(50)}\n... [401 characters cut] ...\n${"x".repeat(49)}\n`);
    const many = await run(
      "import lighthouse\nfor i in range(4):\n    try:\n        lighthouse.actors.list()\n    except lighthouse.ToolError as e:\n" +
        "        print(e)",
      { programs: new Programs({ jobs, limits: { calls: 3 } }) },
    );
    assert.equal(text(many), "actors_list: a program may make 3 calls at most\n");
    const bad = await run("print(1)", { timeout: 601 });
    assert.equal(text(bad), `${EXEC}: \`timeout\` is seconds, more than 0 and 600 at most`);
  });

  it(
    "holds its memory from outside: stopping its threads and patching the library change nothing",
    { skip },
    async () => {
      const got = await run(
        [
          "import ctypes, lighthouse, resource, sys, threading",
          "for t in threading.enumerate():                  # its own threads, the library's, told to do nothing",
          "    if t is not threading.main_thread():",
          "        t.run = lambda: None",
          "lighthouse._no_processes = lighthouse._limits = lambda *a: None",
          "for which in (resource.RLIMIT_AS, resource.RLIMIT_DATA, resource.RLIMIT_RSS):",
          "    try:",
          "        resource.setrlimit(which, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))",
          "    except (ValueError, OSError) as e:",
          "        print('its limit held:', type(e).__name__)",
          "import time",
          "chunks = []",
          "for i in range(128):                              # 16 MB a step, touched: 2 GB at most, over 6 s",
          "    chunks.append(bytearray(16 * 1024 * 1024))",
          "    ctypes.memset(ctypes.addressof((ctypes.c_char * len(chunks[-1])).from_buffer(chunks[-1])), 1, len(chunks[-1]))",
          "    time.sleep(0.05)",
          "print('never: it used', len(chunks) * 16, 'MB')",
        ].join("\n"),
        { programs: new Programs({ jobs, limits: { memory: 300 * 1024 * 1024 } }) },
      );
      assert.equal(got.isError, true);
      assert.ok(!text(got).includes("never"), text(got));
      // macOS: killed by the watcher past it; Linux: refused it by the kernel (RLIMIT_AS), its MemoryError its own
      assert.ok(
        text(got).endsWith("(stopped: it used more than 300 MB of memory)") || text(got).includes("MemoryError"),
        text(got),
      );
    },
  );

  it("is refused, saying so, on a platform with no supervisor", async () => {
    const got = await run("print(1)", { programs: new Programs({ jobs: null, sandboxes: new Sandboxes({ jobs }) }) });
    assert.equal(
      text(got),
      `${EXEC}: no supervisor: this platform runs no processes (lighthouse start runs it under one)`,
    );
  });

  it(
    "runs as many of an agent's programs at once as it starts: no limit on them (the user's, 2026-12-08)",
    { skip },
    async () => {
      const programs = new Programs({ jobs });
      const got = await Promise.all(
        [1, 2, 3, 4].map((i) => run(`import time\ntime.sleep(0.5)\nprint(${i})`, { programs })),
      );
      assert.deepEqual(got.map(text), ["1\n", "2\n", "3\n", "4\n"]);
    },
  );

  it("is killed when its call is cancelled (Esc), a call it waits on cancelled with it", { skip }, async () => {
    const esc = new AbortController();
    let cancelled = false;
    let pressed = 0;
    // Esc pressed once the program waits on its call -- what it printed before it in, the call made -- not at a fixed
    // time: a sandbox slow to start (a loaded machine) had not reached it by then. And so what it printed before its call
    // is in the answer: sent before the call (lighthouse.py's `_printed`), not after it, where Esc dropped it (2026-12-09)
    const call: Caller = (_name, _args, signal) =>
      new Promise((resolve) => {
        signal.addEventListener("abort", () => {
          cancelled = true;
          resolve(said("cancelled"));
        });
        setImmediate(() => {
          pressed = Date.now();
          esc.abort();
        });
      });
    const got = await run("import lighthouse\nprint('waiting', flush=True)\nlighthouse.actors.list()\nprint('never')", {
      call,
      signal: esc.signal,
    });
    assert.ok(pressed > 0 && Date.now() - pressed < 5000); // (ended within 5 s of the Esc)
    assert.equal(text(got), "waiting\n\n(stopped: its call was cancelled)");
    assert.equal(got.isError, true);
    assert.ok(cancelled);
  });
});

describe("told.ts: lighthouse_exec's description", () => {
  it("names only the executor's own tools and arguments, and lighthouse.say as shown when the program ends", () => {
    const manifest = fs.readFileSync(new URL("../../../apps/executor/app.toml", import.meta.url), "utf8");
    const schemaOf = (tool: string): string => {
      const at = manifest.indexOf(`\nname = "${tool}"\n`);
      assert.ok(at >= 0, `the executor has no tool ${tool}`);
      return (
        manifest
          .slice(at)
          .split("\n")
          .find((l) => l.startsWith("input_schema = ")) ?? ""
      );
    };
    const named = [...MACHINE_CALLS.matchAll(/(\w+)\(([^)]*)\)/g)];
    assert.ok(named.length >= 6);
    for (const [, tool, args] of named) {
      const schema = schemaOf(tool);
      const required = (/required = \[([^\]]*)\]/.exec(schema)?.[1] ?? "").split(",").map((r) => r.trim());
      const given = args.split(",").map((a) => a.trim());
      for (const one of given) {
        const arg = one.replace(/=$/, "");
        assert.ok(new RegExp(`[{ ]${arg} = \\{`).test(schema), `${tool}'s ${arg} is not in the executor's schema`);
        // (an optional one, "arg=", is not required there; one with no "=" is)
        assert.equal(required.includes(`"${arg}"`), !one.endsWith("="), `${tool}'s ${arg}: required or not`);
      }
      // ... and they are its function's first arguments, in its order (lighthouse.py's `_function`: the required ones,
      // then the rest, each in the schema's order; the executor's `at` and `call` not among them), so a program that
      // gives them by position as written gives each its own
      const props = [...schema.slice(schema.indexOf("properties = {")).matchAll(/[{,] (\w+) = \{/g)]
        .map((m) => m[1])
        .filter((p) => p !== "properties" && p !== "at" && p !== "call");
      const order = [
        ...props.filter((p) => required.includes(`"${p}"`)),
        ...props.filter((p) => !required.includes(`"${p}"`)),
      ];
      assert.deepEqual(
        given.map((a) => a.replace(/=$/, "")),
        order.slice(0, given.length),
        `${tool}: its arguments as its function takes them`,
      );
    }
    const description = AG_TOOLS.find((t) => t.name === EXEC)?.description ?? "";
    assert.ok(description.includes(MACHINE_CALLS) && description.includes("already loaded"));
    assert.ok(description.includes("lighthouse.say(text, type) is chat_say") && description.includes("program ends"));
    assert.ok(!description.includes("help(lighthouse) lists") && !PROGRAMS.includes("help(lighthouse)`"));
  });
});
