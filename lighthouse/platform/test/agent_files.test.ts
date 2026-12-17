// An agent's files as its Chat shows them (agents/agent_files.ts): agents.paths and agents.image_file, read through the
// agent's executor on its machine -- asked for no agent -- or, where none is open, on this machine.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { AgentFiles, MOST_IMAGE_BYTES } from "../src/agents/agent_files.ts";
import type { AgentsParts, Row } from "../src/interfaces/agents.ts";
import type { Instance, ToolResult } from "../src/interfaces/apps.ts";
import { AppError, type CallContext } from "../src/interfaces/dispatch.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());
const C = { instance: null } as unknown as CallContext;
const PNG = Buffer.from("89504e470d0a1a0a0000000d49484452", "hex");

const WINDOW = { id: "x1", app: "executor", gatherer: "g", folder: "/home/me/proj", machine: "vm1" } as Instance;

/** Fake parts: the agent's session (none: not the platform's), its executor window, and what that executor answers
 * (each call kept). */
function parts(o: {
  session?: Row | null;
  window?: Instance | null;
  answer?: (tool: string, args: Row) => unknown;
  refuse?: string;
}) {
  const asked: [string, Row][] = [];
  const p = {
    agents: {
      call: async (op: string) => {
        assert.equal(op, "session");
        if (o.session === null)
          throw Object.assign(new Error("no such agent"), { name: "RpcError", kind: "not_found" });
        return o.session ?? { gatherer: "g", session_id: "a1", cwd: "/Users/me/proj" };
      },
    },
    executorFor: async () => o.window ?? null,
    callTool: async (inst: Instance, tool: string, args: Row): Promise<ToolResult> => {
      assert.equal(inst.id, WINDOW.id);
      asked.push([tool, args]);
      if (o.refuse) return { content: [{ type: "text", text: o.refuse }], isError: true };
      return { content: [{ type: "text", text: JSON.stringify(o.answer?.(tool, args) ?? {}) }], isError: false };
    },
  } as unknown as Pick<AgentsParts, "agents" | "executorFor" | "callTool">;
  return { files: new AgentFiles(p), asked };
}

describe("agents.paths", () => {
  it("asks the agent's executor, on its machine, what is at each path", async () => {
    const { files, asked } = parts({
      window: WINDOW,
      answer: () => ({
        stats: [
          { path: "/home/me/proj/a.py", exists: true, type: "file" },
          { path: "/home/me/proj/src", exists: true, type: "folder" },
          { path: "/nope", exists: false },
          { path: "/etc/x", refused: "outside the folders this executor may use" },
          { path: "/home/me/proj/l", exists: true, type: "link", points_to: "file" },
        ],
      }),
    });
    const got = await files.paths(C, { channel: "a1", paths: ["a.py", "~/proj/src", "/nope", "/etc/x", "l"] });
    assert.deepEqual(got, {
      machine: "vm1",
      paths: [
        { path: "/home/me/proj/a.py", type: "file" },
        { path: "/home/me/proj/src", type: "folder" },
        { path: "/nope", type: null },
        { path: "/etc/x", type: null },
        { path: "/home/me/proj/l", type: "file" },
      ],
    });
    assert.deepEqual(asked, [["stat", { paths: ["a.py", "~/proj/src", "/nope", "/etc/x", "l"] }]]);
  });

  it("looks on this machine where the agent has no executor open, a relative path from its folder", async () => {
    const dir = fs.mkdtempSync(path.join(TMP, "agent-files-"));
    fs.writeFileSync(path.join(dir, "a.txt"), "hi");
    fs.mkdirSync(path.join(dir, "sub"));
    const { files, asked } = parts({ session: { gatherer: "g", session_id: "a1", cwd: dir } });
    const got = await files.paths(C, { channel: "a1", paths: ["a.txt", `${dir}/sub`, "gone.txt"] });
    assert.deepEqual(got, {
      machine: "local",
      paths: [
        { path: path.join(dir, "a.txt"), type: "file" },
        { path: path.join(dir, "sub"), type: "folder" },
        { path: path.join(dir, "gone.txt"), type: null },
      ],
    });
    assert.deepEqual(asked, []);
  });

  it("finds nothing relative for an agent not started here, whose folder isn't known", async () => {
    const { files } = parts({ session: null });
    const got = (await files.paths(C, { channel: "zz", paths: ["a.txt"] })) as { paths: unknown };
    assert.deepEqual(got.paths, [{ path: "a.txt", type: null }]);
  });

  it("refuses no list, and more than 64 paths", async () => {
    const { files } = parts({});
    await assert.rejects(files.paths(C, { channel: "a1", paths: "a.txt" }), (e: AppError) => e.status === 400);
    const many = Array.from({ length: 65 }, (_, i) => `/f${i}`);
    await assert.rejects(files.paths(C, { channel: "a1", paths: many }), /64 at most/);
    await assert.rejects(files.paths(C, { paths: ["/a"] }), /which agent/);
  });
});

describe("agents.image_file", () => {
  it("reads a picture through the agent's executor: its bytes and its type by its name", async () => {
    const { files, asked } = parts({
      window: WINDOW,
      answer: () => ({
        path: "/home/me/proj/shot.png",
        size: PNG.length,
        encoding: "base64",
        content: PNG.toString("base64"),
      }),
    });
    const got = (await files.imageFile(C, { channel: "a1", path: "shot.png" })) as Row;
    assert.equal(got.type, "image/png");
    assert.deepEqual(got.data, PNG);
    assert.equal(got.path, "/home/me/proj/shot.png");
    assert.deepEqual(asked, [["read", { path: "shot.png" }]]);
  });

  it("takes an SVG the executor read as text", async () => {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg"/>';
    const { files } = parts({ window: WINDOW, answer: () => ({ size: svg.length, encoding: "utf-8", content: svg }) });
    const got = (await files.imageFile(C, { channel: "a1", path: "/home/me/d.svg" })) as { type: string; data: Buffer };
    assert.equal(got.type, "image/svg+xml");
    assert.equal(got.data.toString("utf8"), svg);
  });

  it("refuses what isn't a picture, before asking anything", async () => {
    const { files, asked } = parts({ window: WINDOW });
    await assert.rejects(files.imageFile(C, { channel: "a1", path: "/home/me/notes.txt" }), (e: AppError) => {
      assert.equal(e.status, 400);
      assert.match(e.message, /not a picture/);
      return true;
    });
    assert.deepEqual(asked, []);
  });

  it("says the executor's refusal in its words, and refuses a picture cut short", async () => {
    const refused = parts({ window: WINDOW, refuse: "/etc/a.png: outside the folders this executor may use" });
    await assert.rejects(refused.files.imageFile(C, { channel: "a1", path: "/etc/a.png" }), /outside the folders/);
    const cut = parts({
      window: WINDOW,
      answer: () => ({ size: 9 << 20, cut: 1 << 20, encoding: "base64", content: "" }),
    });
    await assert.rejects(cut.files.imageFile(C, { channel: "a1", path: "/home/me/big.png" }), (e: AppError) => {
      assert.equal(e.status, 413);
      assert.match(e.message, /too big to show \(9\.0 MB; 8 MB at most\)/);
      return true;
    });
  });

  it("reads this machine's file where the agent has no executor open", async () => {
    const dir = fs.mkdtempSync(path.join(TMP, "agent-files-"));
    fs.writeFileSync(path.join(dir, "shot.png"), PNG);
    fs.writeFileSync(path.join(dir, "big.png"), Buffer.alloc(MOST_IMAGE_BYTES + 1));
    const { files } = parts({ session: { gatherer: "g", session_id: "a1", cwd: dir } });
    const got = (await files.imageFile(C, { channel: "a1", path: "shot.png" })) as Row;
    assert.deepEqual([got.type, got.data, got.path], ["image/png", PNG, path.join(dir, "shot.png")]);
    await assert.rejects(files.imageFile(C, { channel: "a1", path: "big.png" }), (e: AppError) => e.status === 413);
    await assert.rejects(files.imageFile(C, { channel: "a1", path: "none.png" }), (e: AppError) => e.status === 404);
  });
});
