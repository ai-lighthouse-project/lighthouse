// lighthouse.show (DESIGN.md, "Step 33", 33.5): an image a program shows itself, an image part of its answer after what
// it printed -- read through its executor where it is a path, so only where its executor may read -- and the limits
// the platform holds on them (exec.ts's Shown). Each test needs a sandbox, as exec.test.ts's do: skipped, saying why,
// where this machine can make none.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import zlib from "node:zlib";
import { Programs, type Caller, type ProgramTool } from "../src/agents/exec.ts";
import { Sandboxes } from "../src/agents/sandbox.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import { text } from "./agent_tools_parts.ts";
import { startSupervisor } from "./supervisor.ts";

const sup = await startSupervisor("gx-show-");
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
const said = (t: string, isError = false): ToolResult => ({ content: [{ type: "text", text: t }], isError });
const TOOLS: ProgramTool[] = [];

describe("exec.ts: lighthouse.show, an image in the answer", () => {
  // a 1x1 PNG: a real image, as small as one is
  const PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
  const READ = tool("executor_read", "machine", {
    tool: "read",
    inputSchema: {
      type: "object",
      required: ["path"],
      properties: { path: { type: "string" }, offset: { type: "integer" }, length: { type: "integer" } },
    },
  });
  /** The executor's `read` (apps/executor/executor/files.py): ok.png whole, big.png cut, notes.txt text, any other
   * path refused as outside its folders, in its words (places.py). */
  const reading: Caller = async (name, args) => {
    if (name !== "executor_read") return said("Shown.");
    const file = (more: Record<string, unknown>) => said(JSON.stringify({ path: args.path, ...more }));
    if (args.path === "ok.png") return file({ content: PNG, encoding: "base64" });
    if (args.path === "big.png") return file({ content: PNG, encoding: "base64", cut: 10 });
    if (args.path === "notes.txt") return file({ content: "hello", encoding: "utf-8" });
    return said(`read: ${String(args.path)}: outside this executor's folders`, true);
  };
  const show = (code: string, programs = new Programs({ jobs })) =>
    programs.run("c1", { code }, [...TOOLS, READ], reading);
  type Part = { type?: string; data?: string; mimeType?: string };
  const images = (r: ToolResult) => (r.content as Part[]).filter((x) => x.type === "image");

  it("puts an image shown, by its path or its bytes, in the answer after what was printed", { skip }, async () => {
    const got = await show(
      [
        "import base64",
        "lighthouse.show('ok.png')",
        `lighthouse.show(base64.b64decode('${PNG}'))`,
        "print('shown')",
      ].join("\n"),
    );
    assert.equal(got.isError, false);
    assert.equal(text(got), "shown\n");
    assert.deepEqual(
      images(got).map((x) => [x.mimeType, x.data]),
      [
        ["image/png", PNG],
        ["image/png", PNG],
      ],
    );
  });

  it(
    "refuses a path the executor may not read, a read that came back cut, and what is no image",
    { skip },
    async () => {
      const got = await show(
        [
          "for f in (lambda: lighthouse.show('/Users/someone/.ssh/id_rsa.png'), lambda: lighthouse.show('big.png'),",
          "          lambda: lighthouse.show('notes.txt'), lambda: lighthouse.show(b'not an image'), lambda: lighthouse.show(3)):",
          "    try:",
          "        f()",
          "    except Exception as e:",
          "        print(type(e).__name__, e)",
        ].join("\n"),
      );
      assert.deepEqual(text(got).trim().split("\n"), [
        "ToolError read: /Users/someone/.ssh/id_rsa.png: outside this executor's folders",
        "ValueError lighthouse.show: big.png is larger than one read shows (10 bytes past it), and your machine has no tool 'run'",
        "ValueError lighthouse.show: not a PNG, JPEG, GIF or WebP image",
        "ValueError lighthouse.show: not a PNG, JPEG, GIF or WebP image",
        "TypeError lighthouse.show: a path, bytes or a lighthouse.Image, not int",
      ]);
      assert.equal(images(got).length, 0);
    },
  );

  /** A PNG `width` x `height`, grey, made here: a real image a machine's tools can read. */
  const png = (width: number, height: number): Buffer => {
    const chunk = (kind: string, data: Buffer) => {
      const body = Buffer.concat([Buffer.from(kind, "ascii"), data]);
      const crc = Buffer.alloc(4);
      crc.writeUInt32BE(zlib.crc32(body) >>> 0);
      const length = Buffer.alloc(4);
      length.writeUInt32BE(data.length);
      return Buffer.concat([length, body, crc]);
    };
    const head = Buffer.alloc(13);
    head.writeUInt32BE(width, 0);
    head.writeUInt32BE(height, 4);
    head.writeUInt8(8, 8); // 8 bits, greyscale
    const rows = Buffer.alloc((width + 1) * height, 0x80);
    for (let r = 0; r < height; r++) rows[r * (width + 1)] = 0; // each row's filter: none
    return Buffer.concat([
      Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
      chunk("IHDR", head),
      chunk("IDAT", zlib.deflateSync(rows)),
      chunk("IEND", Buffer.alloc(0)),
    ]);
  };
  const machineTool = (short: string, props: Record<string, object>, required: string[]) =>
    tool(`executor_${short}`, "machine", { tool: short, inputSchema: { type: "object", required, properties: props } });
  const MACHINE = [
    machineTool("read", { path: { type: "string" } }, ["path"]),
    machineTool("run", { command: { type: "string" }, env: { type: "object" } }, ["command"]),
    machineTool("write", { path: { type: "string" }, content: { type: "string" } }, ["path", "content"]),
    machineTool("remove", { path: { type: "string" } }, ["path"]),
  ];
  /** An executor on this machine for real: its read, run (bash -c, with `env`), write and remove, in a folder of
   * the test's -- so the shrinking command itself runs, with this machine's sips or ImageMagick. */
  const onThisMachine =
    (calls: string[]): Caller =>
    async (name, args) => {
      calls.push(name);
      const p = String(args.path ?? "");
      if (name === "executor_read")
        return said(JSON.stringify({ path: p, content: fs.readFileSync(p).toString("base64"), encoding: "base64" }));
      if (name === "executor_write") {
        fs.writeFileSync(p, Buffer.from(String(args.content), "base64"));
        return said(JSON.stringify({ path: p }));
      }
      if (name === "executor_remove") {
        fs.rmSync(p, { recursive: true, force: true });
        return said(JSON.stringify({ path: p }));
      }
      if (name === "executor_run") {
        try {
          const output = execFileSync("bash", ["-c", String(args.command)], {
            env: { ...process.env, ...(args.env as Record<string, string>) },
          }).toString();
          return said(JSON.stringify({ output, code: 0 }));
        } catch (err) {
          const e = err as { status?: number; stdout?: Buffer };
          return said(JSON.stringify({ output: e.stdout?.toString() ?? "", code: e.status ?? 1 }));
        }
      }
      return said("Shown.");
    };
  const tools = (name: string) => {
    try {
      execFileSync("bash", ["-c", `command -v ${name}`]);
      return true;
    } catch {
      return false;
    }
  };
  const shrinks = tools("sips") || tools("magick") || tools("convert");

  it(
    "shrinks an image past its limits on the machine first, by its path or its bytes, and says so",
    { skip: skip || (!shrinks && "not run: no sips or ImageMagick here") },
    async () => {
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gx-shrink-"));
      after(() => fs.rmSync(dir, { recursive: true, force: true }));
      const wide = path.join(dir, "wide.png");
      fs.writeFileSync(wide, png(9000, 4));
      const calls: string[] = [];
      const got = await new Programs({ jobs }).run(
        "c1",
        {
          code: [
            `lighthouse.show(${JSON.stringify(wide)})`,
            "import base64",
            `lighthouse.show(base64.b64decode(${JSON.stringify(png(9000, 4).toString("base64"))}))`,
          ].join("\n"),
        },
        [...TOOLS, ...MACHINE],
        onThisMachine(calls),
      );
      assert.equal(got.isError, false, text(got));
      const shown = images(got);
      assert.equal(shown.length, 2);
      for (const s of shown) {
        const data = Buffer.from(s.data ?? "", "base64");
        assert.equal(s.mimeType, "image/png");
        assert.deepEqual([data.readUInt32BE(16), data.readUInt32BE(20)], [2000, 1]); // fit to 2000 px, its ratio kept
      }
      assert.deepEqual(text(got).trim().split("\n"), [
        `(lighthouse.show: shrunk to fit 2000 px, from 9000x4 px, ${png(9000, 4).length} bytes)`,
        `(lighthouse.show: shrunk to fit 2000 px, from 9000x4 px, ${png(9000, 4).length} bytes)`,
      ]);
      // its bytes: put in a folder of its own on the machine, shrunk there, and the folder removed
      assert.deepEqual(calls, [
        "executor_read",
        "executor_run",
        "executor_read",
        "executor_remove",
        "executor_run",
        "executor_write",
        "executor_run",
        "executor_read",
        "executor_remove",
        "executor_remove",
      ]);
      assert.deepEqual(fs.readdirSync(dir), ["wide.png"]);
    },
  );

  it("sends an image it could not shrink as it is: the platform's limits hold", { skip }, async () => {
    const calls: [string, Record<string, unknown>][] = [];
    const big = png(9000, 4).toString("base64");
    const got = await new Programs({ jobs }).run(
      "c1",
      { code: "lighthouse.show('wide.png')" },
      [...TOOLS, ...MACHINE],
      async (name, args) => {
        calls.push([name, args]);
        if (name === "executor_read")
          return said(JSON.stringify({ path: args.path, content: big, encoding: "base64" }));
        if (name === "executor_run")
          return said(JSON.stringify({ output: "it has neither sips nor ImageMagick", code: 3 }));
        return said("Shown.");
      },
    );
    assert.equal(got.isError, false, text(got));
    assert.equal(images(got)[0]?.data, big);
    assert.deepEqual(calls[1][1].env as Record<string, string>, {
      IMAGE_IN: "wide.png",
      IMAGE_SIDE: "2000",
      IMAGE_FORMAT: "png",
    });
  });

  it("holds its limits outside the program: how many, how big, of what type", { skip }, async () => {
    const got = await show(
      [
        "import base64",
        `png = base64.b64decode('${PNG}')`,
        "for _ in range(3):",
        "    lighthouse.show(png)",
        "lighthouse.show(png + b'0' * 200)",
        "# past the library's own check: the platform's holds",
        "lighthouse._send({'show': {'mime': 'text/html', 'data': base64.b64encode(png).decode()}})",
        "lighthouse._send({'show': {'mime': 'image/png', 'data': ''}})",
      ].join("\n"),
      new Programs({ jobs, limits: { images: 2, image: 200 } }),
    );
    assert.equal(images(got).length, 2);
    assert.deepEqual(text(got).trim().split("\n"), [
      "(lighthouse.show: an image not shown: a program shows 2 images at most)",
      "(lighthouse.show: an image not shown: 270 bytes, past the 200 bytes an image may be)",
      "(lighthouse.show: an image not shown: not one of image/png, image/jpeg, image/gif, image/webp)",
      "(lighthouse.show: an image not shown: no bytes)",
    ]);
  });
});
