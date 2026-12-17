// An app's process, as the platform starts one: marked LIGHTHOUSE_APP, its stdin and stdout the protocol's -- what it
// prints, and what a child it starts prints, in its log (stderr), never on the protocol; its children not marked; its
// clock held behind; ended with status 0 once its stdin closes. And the generated calls are the definition's.
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { FakePlatform, manifestOf } from "./testing.ts";

const INDEX = path.join(import.meta.dirname, "index.ts");
const APP = `
console.log("printed before the SDK");
import { execFileSync } from "node:child_process";
import { connect, ToolResult } from ${JSON.stringify(INDEX)};
console.log("printed after it");
execFileSync(process.execPath, ["-e", "console.log('a child: ' + (process.env.LIGHTHOUSE_APP || 'not marked'))"], { stdio: "inherit" });
const lighthouse = await connect();
if ((await connect()) !== lighthouse) throw new Error("connect() again: another object");
lighthouse.tools.handle("now", () => ToolResult.json({ now: Date.now() }));
await lighthouse.run();
console.error("cleaned up");
`;

// Its stdin, stdout and stderr pipes, as the platform gives them (application_layer/server/apps/process.py: Python's
// subprocess, the system's pipes) -- not Node's spawn's "pipe", a socket pair, which on Linux no /dev/fd opens again
// (ENXIO), so the SDK could neither move the protocol off descriptor 1 nor make descriptor 1 the log: the app run in a
// shell's pipeline, a `cat` on each of its three ends (descriptor 3 the protocol's way out past the log's `cat`), its
// exit code said on its log (`exit:N`).
const PIPED = `{ cat 3>&- | { "$@"; echo "exit:$?" >&2; } 2>&1 >&3 3>&- | cat >&2 3>&-; } 3>&1 | cat`;

describe("an app's process", () => {
  it("speaks the protocol on its stdin and stdout, prints to its log, and ends with its input", async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-node-app-"));
    fs.writeFileSync(path.join(dir, "app.ts"), APP);
    const proc = spawn(
      "/bin/sh",
      ["-c", PIPED, "sh", process.execPath, "--experimental-strip-types", "--no-warnings", "app.ts"],
      {
        cwd: dir,
        env: { ...process.env, LIGHTHOUSE_APP: "probe", LIGHTHOUSE_CLOCK_BEHIND: "3600" },
        stdio: ["pipe", "pipe", "pipe"],
      },
    );
    let log = "";
    proc.stderr.on("data", (c: Buffer) => (log += c));
    const ended = new Promise<number | null>((resolve) => proc.on("close", resolve)); // (its log read to the end)
    const dash = new FakePlatform("probe", manifestOf({ name: "probe", tools: [{ name: "now" }] }));
    const theirs = await dash.connect(proc.stdout, proc.stdin);
    assert.equal(theirs.app, "probe");
    assert.match(String(theirs.library), /^@lighthouse\/app /);
    const inst = await dash.open();
    const got = (await dash.ask("tool", { instance: { ...inst }, tool: "now", args: {}, caller: {} })) as {
      content: { text: string }[];
    };
    const now = JSON.parse(got.content[0].text).now as number;
    assert.ok(Math.abs(Date.now() - 3600_000 - now) < 60_000, `its clock held an hour behind: ${now}`);
    dash.close();
    assert.equal(await ended, 0, log);
    assert.match(log, /exit:0\n/); // (the app's own, ended with its input)
    assert.match(log, /printed before the SDK\n/); // (an import is hoisted: the SDK takes the pipes first)
    assert.match(log, /printed after it\n/);
    assert.match(log, /a child: not marked\n/);
    assert.match(log, /cleaned up\n/);
  });

  it("another app's program run from an app (the Terminal's shell): connects as itself (step 28)", () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-no-platform-"));
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      LIGHTHOUSE_APP: "",
      LIGHTHOUSE_HOME: home,
      LIGHTHOUSE_APP_PARENT: "terminal",
    };
    for (const k of ["LIGHTHOUSE_URL", "LIGHTHOUSE_MANIFEST"]) delete env[k];
    const script = `import { connect } from ${JSON.stringify(INDEX)};
      const g = await connect({ manifest: { name: "plain", label: "Plain" } });
      g.close();
      await g.run();
      console.log(g.label, process.env.LIGHTHOUSE_APP_PARENT);`;
    const out = execFileSync(
      process.execPath,
      ["--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
      { env, encoding: "utf8", timeout: 20_000, stdio: ["ignore", "pipe", "pipe"] },
    );
    assert.equal(out.trim(), "Plain plain"); // (and its own children: its)
  });

  it("a child of an app's: connect() refuses (step 28)", () => {
    const out = execFileSync(
      process.execPath,
      [
        "--experimental-strip-types",
        "--no-warnings",
        "--input-type=module",
        "-e",
        `import { connect } from ${JSON.stringify(INDEX)}; connect().catch((e) => console.log(e.kind));`,
      ],
      { env: { ...process.env, LIGHTHOUSE_APP: "", LIGHTHOUSE_APP_PARENT: "plain" }, encoding: "utf8" },
    );
    assert.equal(out.trim(), "not_started");
  });

  it("not started by Lighthouse, none found: it runs without one, its calls Gone, until it closes (step 28)", () => {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-no-platform-"));
    const env: NodeJS.ProcessEnv = { ...process.env, LIGHTHOUSE_APP: "", LIGHTHOUSE_HOME: home };
    for (const k of ["LIGHTHOUSE_URL", "LIGHTHOUSE_APP_PARENT", "LIGHTHOUSE_MANIFEST"]) delete env[k];
    const script = `import { connect } from ${JSON.stringify(INDEX)};
      const g = await connect({ manifest: { name: "plain", label: "Plain" } });
      let kind = null;
      try { await g.instances.list(); } catch (e) { kind = e.kind; }
      setTimeout(() => g.close(), 100);
      await g.run();
      console.log(JSON.stringify({ connected: g.connected, kind, label: g.label }));`;
    const out = execFileSync(
      process.execPath,
      ["--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
      { env, encoding: "utf8", timeout: 20_000, stdio: ["ignore", "pipe", "pipe"] },
    );
    assert.deepEqual(JSON.parse(out.trim()), { connected: false, kind: "gone", label: "Plain" });
  });
});

describe("the generated calls", () => {
  it("are what the interface's definition makes (pnpm gen:app)", () => {
    execFileSync(process.execPath, [path.join(import.meta.dirname, "../scripts/gen-app.mjs"), "--check"], {
      stdio: "pipe",
    });
  });
});
