// A program's files (DESIGN.md, "Step 33", 33.3's 4th task, found 2): none of the agent's files is in its sandbox,
// and a path the sandbox does not hold raises, saying where they are -- open() and os.listdir their own OSError,
// os.scandir (os.walk, pathlib's glob and rglob, glob.glob) lighthouse.NotHere, which those don't take for an empty
// folder (a Codex program walked the agent's folder, found nothing, and its agent wrote every count as 0). What the
// sandbox holds works as before. And lighthouse_exec's program given as `program` in place of `code` (tools.ts's
// `programArgs`). Each sandbox test is skipped, saying why, where this machine can make no sandbox.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { Programs, type Caller } from "../src/agents/exec.ts";
import { Sandboxes } from "../src/agents/sandbox.ts";
import { programArgs } from "../src/agents/tools.ts";
import { text } from "./agent_tools_parts.ts";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-files-");
after(() => sup.stop());
const jobs = sup.jobs;
const made = await new Sandboxes({ jobs }).made();
const skip = "why" in made ? `no sandbox here: ${made.why}` : false;
const none: Caller = async () => ({ content: [{ type: "text", text: "" }], isError: false });
const run = (code: string) => new Programs({ jobs }).run("c1", { code }, [], none);

describe("exec: a program's files", () => {
  it(
    "raises where it reaches for a folder or a file its sandbox does not hold, saying how to reach it",
    { skip },
    async () => {
      const elsewhere = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-exec-files-"));
      after(() => fs.rmSync(elsewhere, { recursive: true, force: true }));
      fs.mkdirSync(path.join(elsewhere, "api"));
      fs.writeFileSync(path.join(elsewhere, "api", "a.py"), "# TODO: one\n");
      const there = JSON.stringify(elsewhere);
      const got = await run(
        [
          "import glob, os, pathlib",
          "def tried(name, f):",
          "    try:",
          "        print(name, 'found', len(list(f())))",
          "    except lighthouse.NotHere as e:",
          "        print(name, 'NotHere', 'lighthouse.machine' in str(e))",
          "    except OSError as e:",
          "        print(name, type(e).__name__, 'lighthouse.machine' in str(e))",
          `tried('walk', lambda: os.walk(${there}))`,
          "tried('walk-relative', lambda: os.walk('corpus'))",
          `tried('rglob', lambda: pathlib.Path(${there}).rglob('*.py'))`,
          `tried('glob', lambda: glob.glob(${there} + '/**', recursive=True))`,
          `tried('listdir', lambda: os.listdir(${there}))`,
          `tried('open', lambda: open(${JSON.stringify(path.join(elsewhere, "api", "a.py"))}))`,
        ].join("\n"),
      );
      assert.equal(got.isError, false, text(got));
      const lines = text(got).trim().split("\n");
      // a walk or a glob: NotHere (never "found 0"); a listing or an open: the OSError the sandbox gives (macOS's
      // PermissionError, Linux's FileNotFoundError), in the same words
      assert.deepEqual(
        lines.slice(0, 4),
        ["walk", "walk-relative", "rglob", "glob"].map((n) => `${n} NotHere True`),
      );
      assert.match(lines[4], /^listdir (PermissionError|FileNotFoundError) True$/);
      assert.match(lines[5], /^open (PermissionError|FileNotFoundError) True$/);
      assert.equal(lines.length, 6, text(got));
    },
  );

  it(
    "leaves what its sandbox holds as it was: its own folder, Python's library, a missing file caught, a file walked",
    { skip },
    async () => {
      const got = await run(
        [
          "import csv, json, mimetypes, os, pathlib",
          "open('mine.txt', 'w').write('kept')",
          "print(open('mine.txt').read())",
          "print(sorted(f for _, _, fs in os.walk('.') for f in fs))",
          "print([p.name for p in pathlib.Path('.').glob('*.txt')])",
          "print(mimetypes.guess_type('a.png')[0], csv.__name__, json.dumps({'a': 1}))",
          "print(list(os.walk('mine.txt')))", // a file walked as a folder: nothing, as ever -- it is there
          "try:",
          "    open('not-yet.json')",
          "except FileNotFoundError:",
          "    print('caught')",
        ].join("\n"),
      );
      assert.equal(got.isError, false, text(got));
      assert.equal(text(got), "kept\n['mine.txt']\n['mine.txt']\nimage/png csv {\"a\": 1}\n[]\ncaught\n");
    },
  );
});

describe("tools.ts: lighthouse_exec's arguments", () => {
  it("takes the program given as `program` where no `code` is", () => {
    assert.deepEqual(programArgs({ program: "print(1)", description: "d" }), { description: "d", code: "print(1)" });
    assert.deepEqual(programArgs({ code: "print(2)", program: "print(1)" }), { code: "print(2)", program: "print(1)" });
    assert.deepEqual(programArgs({ description: "d" }), { description: "d" });
  });
});
